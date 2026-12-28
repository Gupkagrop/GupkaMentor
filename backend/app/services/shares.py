"""Сервис публичной витрины проекта (/share/:token) с жёстким allowlist 0 PII."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import AppError
from app.core.pii import redact_pii
from app.schemas.backlog import compute_backlog_overview_status
from app.schemas.project import ArtifactSnapshot, build_project_overview
from app.schemas.sprint import compute_sprint_overview_status
from app.services.membership import require_active_project_owner, require_project_owner
from app.storage.database import begin_immediate
from app.storage.models import (
    Artifact,
    BacklogItem,
    Project,
    ProjectShare,
    Sprint,
    SprintItem,
    utc_now,
)

ShareSection = Literal["overview", "ikr", "smarter", "canvas", "backlog", "sprints"]

ALLOWED_SHARE_SECTIONS: Final[tuple[ShareSection, ...]] = (
    "overview",
    "ikr",
    "smarter",
    "canvas",
    "backlog",
    "sprints",
)
DEFAULT_SHARE_SECTIONS: Final[list[ShareSection]] = ["overview", "ikr", "smarter", "canvas"]
_SHARE_ARTIFACT_MODULES: Final[frozenset[str]] = frozenset({"ikr", "smarter", "canvas"})


class ProjectShareUpsertRequest(BaseModel):
    """Запрос включения, настройки секций, срока или ротации публичной витрины."""

    model_config = ConfigDict(extra="forbid")

    sections: list[ShareSection] = Field(
        default_factory=lambda: list(DEFAULT_SHARE_SECTIONS),
        min_length=1,
        max_length=6,
    )
    expires_in_days: int | None = Field(default=None, ge=1, le=365)
    rotate: bool = False

    @field_validator("sections")
    @classmethod
    def deduplicate_sections(cls, value: list[ShareSection]) -> list[ShareSection]:
        """Убирает дубликаты секций, сохраняя детерминированный порядок."""
        deduped = list(dict.fromkeys(value))
        if not deduped:
            raise ValueError("Нужно выбрать хотя бы одну секцию витрины")
        return deduped


class ProjectShareConfigOut(BaseModel):
    """Текущая конфигурация витрины для владельца (raw token только при выпуске/ротации)."""

    active: bool
    sections: list[ShareSection] = Field(default_factory=list)
    expires_at: datetime | None = None
    token: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class PublicShareModuleOut(BaseModel):
    """Безопасная проекция статуса модуля на публичной витрине."""

    key: str
    title: str
    status: str


class PublicSharePhaseOut(BaseModel):
    """Безопасная проекция фазы PDLC на публичной витрине."""

    key: str
    title: str
    done: int
    total: int
    modules: list[PublicShareModuleOut] = Field(default_factory=list)


class PublicShareOverviewOut(BaseModel):
    """Агрегированный обзор прогресса для публичной витрины (без ID людей)."""

    project_status: str
    phases: list[PublicSharePhaseOut] = Field(default_factory=list)


class PublicShareBacklogItemOut(BaseModel):
    """Allowlist задачи для витрины (0 PII, без assignee, result_url и имён)."""

    title: str
    item_type: str
    priority: str
    status: str
    epic: str
    executor: str
    acceptance_criteria: list[str] = Field(default_factory=list)


class PublicShareSprintOut(BaseModel):
    """Allowlist спринта для витрины с агрегированным прогрессом."""

    number: int
    title: str
    status: str
    goal: str
    start_date: str | None = None
    end_date: str | None = None
    items_total: int = Field(default=0, ge=0)
    items_done: int = Field(default=0, ge=0)


class PublicShareOut(BaseModel):
    """Публичный снимок витрины проекта только для чтения (строго 0 PII)."""

    title: str
    description: str
    sections: list[ShareSection] = Field(default_factory=list)
    overview: PublicShareOverviewOut | None = None
    artifacts: dict[str, dict[str, Any]] = Field(default_factory=dict)
    backlog: list[PublicShareBacklogItemOut] | None = None
    sprints: list[PublicShareSprintOut] | None = None
    expires_at: datetime | None = None


def _digest_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _redact_nested(value: Any) -> Any:
    """Рекурсивно маскирует email и телефоны во всех строках публичной проекции."""
    if isinstance(value, str):
        return redact_pii(value)
    if isinstance(value, list):
        return [_redact_nested(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _redact_nested(v) for k, v in value.items()}
    return value


def _is_share_active(share: ProjectShare | None, now: datetime) -> bool:
    if share is None or share.revoked_at is not None:
        return False
    return not (share.expires_at is not None and share.expires_at <= now)


def _sanitize_sections(raw: list[str] | None) -> list[ShareSection]:
    allowed = set(ALLOWED_SHARE_SECTIONS)
    return [sec for sec in (raw or []) if sec in allowed]


async def get_project_share_config(
    session: AsyncSession,
    project_id: str,
    user_id: str,
) -> ProjectShareConfigOut:
    """Возвращает настройки витрины владельцу проекта (без раскрытия токена)."""
    await require_project_owner(session, project_id, user_id)
    share = await session.scalar(select(ProjectShare).where(ProjectShare.project_id == project_id))
    now = utc_now()
    if share is None:
        return ProjectShareConfigOut(active=False, sections=list(DEFAULT_SHARE_SECTIONS))
    return ProjectShareConfigOut(
        active=_is_share_active(share, now),
        sections=_sanitize_sections(share.sections_json),
        expires_at=share.expires_at,
        token=None,
        created_at=share.created_at,
        updated_at=share.updated_at,
    )


async def upsert_project_share(
    session_factory: async_sessionmaker[AsyncSession],
    project_id: str,
    user_id: str,
    payload: ProjectShareUpsertRequest,
) -> ProjectShareConfigOut:
    """Создаёт, обновляет или ротирует публичную ссылку проекта (только владелец)."""
    async with begin_immediate(session_factory) as session:
        await require_active_project_owner(session, project_id, user_id)
        now = utc_now()
        expires_at = (
            now + timedelta(days=payload.expires_in_days)
            if payload.expires_in_days is not None
            else None
        )
        share = await session.scalar(
            select(ProjectShare).where(ProjectShare.project_id == project_id)
        )
        issued_token: str | None = None
        if share is None:
            issued_token = secrets.token_urlsafe(32)
            share = ProjectShare(
                project_id=project_id,
                created_by=user_id,
                token_digest=_digest_token(issued_token),
                sections_json=list(payload.sections),
                expires_at=expires_at,
                revoked_at=None,
                created_at=now,
                updated_at=now,
            )
            session.add(share)
        else:
            must_rotate = payload.rotate or not _is_share_active(share, now)
            if must_rotate:
                issued_token = secrets.token_urlsafe(32)
                share.token_digest = _digest_token(issued_token)
                share.revoked_at = None
            share.sections_json = list(payload.sections)
            if "expires_in_days" in payload.model_fields_set:
                share.expires_at = expires_at
            share.created_by = user_id
            share.updated_at = now
        await session.flush()
        return ProjectShareConfigOut(
            active=_is_share_active(share, now),
            sections=_sanitize_sections(share.sections_json),
            expires_at=share.expires_at,
            token=issued_token,
            created_at=share.created_at,
            updated_at=share.updated_at,
        )


async def revoke_project_share(
    session_factory: async_sessionmaker[AsyncSession],
    project_id: str,
    user_id: str,
) -> None:
    """Отзывает публичную ссылку (владелец, разрешено и для архивного проекта)."""
    async with begin_immediate(session_factory) as session:
        await require_project_owner(session, project_id, user_id)
        share = await session.scalar(
            select(ProjectShare).where(ProjectShare.project_id == project_id)
        )
        if share is not None and share.revoked_at is None:
            now = utc_now()
            share.revoked_at = now
            share.updated_at = now
            await session.flush()


async def get_public_share_snapshot(session: AsyncSession, token: str) -> PublicShareOut:
    """Возвращает 0 PII проекцию активной публичной ссылки или единообразный 404."""
    not_found_err = AppError(
        code="NOT_FOUND",
        message="Публичная ссылка недействительна или недоступна",
        status_code=404,
    )
    cleaned_token = token.strip()
    if not cleaned_token or len(cleaned_token) > 128:
        raise not_found_err

    digest = _digest_token(cleaned_token)
    row = (
        await session.execute(
            select(ProjectShare, Project)
            .join(Project, Project.id == ProjectShare.project_id)
            .where(ProjectShare.token_digest == digest)
        )
    ).first()
    if row is None:
        raise not_found_err

    share, project = row
    now = utc_now()
    if not _is_share_active(share, now) or project.archived_at is not None:
        raise not_found_err

    return await build_share_snapshot(session, project, share.sections_json, share.expires_at)


async def build_share_snapshot(
    session: AsyncSession, project: Project, raw_sections: list[str], expires_at: datetime | None
) -> PublicShareOut:
    """Формирует проекцию после проверки конкретного способа доступа."""
    sections = _sanitize_sections(raw_sections)
    section_set = set(sections)

    artifacts_rows = list(
        (await session.scalars(select(Artifact).where(Artifact.project_id == project.id))).all()
    )

    overview_out: PublicShareOverviewOut | None = None
    if "overview" in section_set:
        snapshots = [
            ArtifactSnapshot(
                module_type=art.module_type,
                status=art.status,
                version=art.current_version,
                updated_at=art.updated_at,
            )
            for art in artifacts_rows
        ]
        bl_est = [
            (est_h, sp)
            for est_h, sp in (
                await session.execute(
                    select(BacklogItem.estimate_hours, BacklogItem.story_points).where(
                        BacklogItem.project_id == project.id
                    )
                )
            ).all()
        ]
        sp_stats = list(
            (
                await session.scalars(select(Sprint.status).where(Sprint.project_id == project.id))
            ).all()
        )
        overview = build_project_overview(
            project_id=project.id,
            title=project.title,
            onboarding_completed=project.onboarding_completed,
            onboarding_json=project.onboarding_json or {},
            snapshots=snapshots,
            extra_statuses={
                "backlog": compute_backlog_overview_status(bl_est),
                "sprint": compute_sprint_overview_status(sp_stats),
            },
        )
        overview_out = PublicShareOverviewOut(
            project_status=overview.project_status,
            phases=[
                PublicSharePhaseOut(
                    key=phase.key,
                    title=phase.title,
                    done=phase.done,
                    total=phase.total,
                    modules=[
                        PublicShareModuleOut(
                            key=mod.key,
                            title=mod.title,
                            status=mod.status,
                        )
                        for mod in phase.modules
                    ],
                )
                for phase in overview.phases
            ],
        )

    artifacts_out: dict[str, dict[str, Any]] = {}
    for art in artifacts_rows:
        if (
            art.module_type in _SHARE_ARTIFACT_MODULES
            and art.module_type in section_set
            and art.current_version > 0
        ):
            artifacts_out[art.module_type] = _redact_nested(art.data_json or {})

    backlog_out: list[PublicShareBacklogItemOut] | None = None
    if "backlog" in section_set:
        bl_items = (
            await session.scalars(
                select(BacklogItem)
                .where(BacklogItem.project_id == project.id)
                .order_by(BacklogItem.position.asc(), BacklogItem.id.asc())
            )
        ).all()
        backlog_out = [
            PublicShareBacklogItemOut(
                title=redact_pii(item.title),
                item_type=item.item_type,
                priority=item.priority,
                status=item.status,
                epic=redact_pii(item.epic),
                executor=item.executor,
                acceptance_criteria=[
                    redact_pii(str(c)) for c in (item.acceptance_criteria_json or [])
                ],
            )
            for item in bl_items
        ]

    sprints_out: list[PublicShareSprintOut] | None = None
    if "sprints" in section_set:
        sprint_rows = list(
            (
                await session.scalars(
                    select(Sprint)
                    .where(Sprint.project_id == project.id)
                    .order_by(Sprint.number.desc(), Sprint.id.desc())
                )
            ).all()
        )
        sprint_ids = [s.id for s in sprint_rows]
        progress_map: dict[str, list[str]] = {}
        if sprint_ids:
            link_rows = (
                await session.execute(
                    select(SprintItem.sprint_id, BacklogItem.status)
                    .join(BacklogItem, BacklogItem.id == SprintItem.backlog_item_id)
                    .where(SprintItem.sprint_id.in_(sprint_ids))
                )
            ).all()
            for sid, st_val in link_rows:
                progress_map.setdefault(sid, []).append(st_val)

        sprints_out = []
        for s in sprint_rows:
            statuses = progress_map.get(s.id, [])
            sprints_out.append(
                PublicShareSprintOut(
                    number=s.number,
                    title=redact_pii(s.title),
                    status=s.status,
                    goal=redact_pii(s.goal),
                    start_date=s.start_date,
                    end_date=s.end_date,
                    items_total=len(statuses),
                    items_done=sum(1 for st in statuses if st == "done"),
                )
            )

    return PublicShareOut(
        title=redact_pii(project.title),
        description=redact_pii(project.description),
        sections=sections,
        overview=overview_out,
        artifacts=artifacts_out,
        backlog=backlog_out,
        sprints=sprints_out,
        expires_at=expires_at,
    )
