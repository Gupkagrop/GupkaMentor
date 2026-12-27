"""Сервисный слой управления проектами, жизненным циклом, сводкой hub и пульсом."""

import copy
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal, cast
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.core.errors import AppError
from app.schemas.artifact import ArtifactModule, compute_artifact_status
from app.schemas.backlog import (
    compute_backlog_cycle_time,
    compute_backlog_overview_status,
)
from app.schemas.project import (
    ArtifactSnapshot,
    HubActionItemOut,
    HubActivityWeekOut,
    HubResumeTargetOut,
    OnboardingOut,
    OnboardingPayload,
    ProjectCreate,
    ProjectDuplicateRequest,
    ProjectOpenOut,
    ProjectOut,
    ProjectOverviewOut,
    ProjectPulseOut,
    ProjectRecapOut,
    ProjectRole,
    ProjectScope,
    ProjectsHubOut,
    ProjectUpdate,
    RecapActionItemOut,
    RecapDecisionOut,
    RecapFirstStepOut,
    build_project_overview,
    compute_needs_review_map,
)
from app.schemas.sprint import compute_sprint_overview_status
from app.seed import (
    DEMO_MATERIAL_CONTENT,
    DEMO_MATERIAL_TITLE,
    DEMO_ONBOARDING,
    DEMO_PROJECT_DESCRIPTION,
    DEMO_PROJECT_TITLE,
)
from app.services.artifact import clean_optional_text, extract_cited_source_ids
from app.services.demo_content import fill_demo
from app.services.membership import (
    get_accessible_project,
    require_active_project,
    require_project_owner,
)
from app.services.project_templates import get_project_template
from app.services.team_review import to_team_review_out
from app.services.timeline import record_project_event
from app.storage.database import begin_immediate
from app.storage.models import (
    AiDraft,
    Artifact,
    ArtifactVersion,
    BacklogItem,
    Dialog,
    Material,
    Message,
    Project,
    ProjectMember,
    ProjectWorkspace,
    Sprint,
    TeamReview,
    User,
    utc_now,
)


@dataclass(frozen=True, slots=True)
class _BacklogCycleSample:
    status: str
    started_at: datetime | None
    completed_at: datetime | None


_RECAP_PRIORITY_RANK: dict[str, int] = {
    "critical": 0,
    "high": 1,
    "medium": 2,
    "low": 3,
}
_HUB_ACTION_LIMIT = 20
_ACTIVITY_WEEKS = 8
_PDLC_TOTAL = 7
_MODULE_LABELS: dict[str, str] = {
    "ikr": "ИКР",
    "research_plan": "План исследования",
    "research_analysis": "Анализ исследований",
    "smarter": "SMARTER",
    "canvas": "Lean Canvas",
    "story_map": "User Story Map",
}


def _normalize_utc(value: datetime | None) -> datetime | None:
    """Нормализует метку времени к UTC для безопасного сравнения."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _max_timestamp(values: Sequence[datetime | None]) -> datetime | None:
    """Возвращает максимальную метку времени в UTC из последовательности."""
    best: datetime | None = None
    for raw in values:
        ts = _normalize_utc(raw)
        if ts is not None and (best is None or ts > best):
            best = ts
    return best


def to_project_out(
    project: Project,
    *,
    role: ProjectRole = "owner",
    member_count: int = 1,
    pdlc_done: int = 0,
    pdlc_total: int = _PDLC_TOTAL,
    needs_review_count: int = 0,
    last_opened_at: datetime | None = None,
    last_activity_at: datetime | None = None,
) -> ProjectOut:
    """Преобразует ORM-модель Project в DTO ответа API."""
    return ProjectOut(
        id=project.id,
        title=project.title,
        description=project.description,
        onboarding_completed=project.onboarding_completed,
        onboarding=OnboardingOut.model_validate(project.onboarding_json or {}),
        backlog_version=project.backlog_version,
        role=role,
        member_count=max(1, member_count),
        pdlc_done=pdlc_done,
        pdlc_total=pdlc_total,
        needs_review_count=needs_review_count,
        archived_at=project.archived_at,
        last_opened_at=last_opened_at,
        last_activity_at=last_activity_at or project.updated_at,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


async def _enrich_projects(
    session: AsyncSession,
    rows: Sequence[tuple[Project, ProjectMember]],
) -> list[ProjectOut]:
    """Пакетно обогащает проекты ролью, командой, прогрессом и активностью без N+1."""
    if not rows:
        return []
    project_ids = [project.id for project, _member in rows]

    member_count_rows = (
        await session.execute(
            select(ProjectMember.project_id, func.count(ProjectMember.id))
            .where(ProjectMember.project_id.in_(project_ids))
            .group_by(ProjectMember.project_id)
        )
    ).all()
    member_counts: dict[str, int] = {str(pid): int(cnt) for pid, cnt in member_count_rows}

    artifact_rows = (
        await session.execute(
            select(
                Artifact.project_id,
                Artifact.module_type,
                Artifact.status,
                Artifact.current_version,
                Artifact.updated_at,
            ).where(Artifact.project_id.in_(project_ids))
        )
    ).all()
    artifacts_by_project: dict[str, list[ArtifactSnapshot]] = {}
    activity_candidates: dict[str, list[datetime | None]] = {
        project.id: [project.updated_at] for project, _member in rows
    }
    for pid, module_type, status_val, current_ver, upd_at in artifact_rows:
        artifacts_by_project.setdefault(pid, []).append(
            ArtifactSnapshot(
                module_type=module_type,
                status=status_val,
                version=current_ver,
                updated_at=upd_at,
            )
        )
        activity_candidates[pid].append(upd_at)

    backlog_rows = (
        await session.execute(
            select(
                BacklogItem.project_id,
                BacklogItem.estimate_hours,
                BacklogItem.story_points,
                BacklogItem.updated_at,
            ).where(BacklogItem.project_id.in_(project_ids))
        )
    ).all()
    backlog_estimates_by_project: dict[str, list[tuple[float | None, int | None]]] = {}
    for pid, est_h, sp, upd_at in backlog_rows:
        backlog_estimates_by_project.setdefault(pid, []).append((est_h, sp))
        activity_candidates[pid].append(upd_at)

    sprint_rows = (
        await session.execute(
            select(Sprint.project_id, Sprint.status, Sprint.updated_at).where(
                Sprint.project_id.in_(project_ids)
            )
        )
    ).all()
    sprint_statuses_by_project: dict[str, list[str]] = {}
    for pid, st_val, upd_at in sprint_rows:
        sprint_statuses_by_project.setdefault(pid, []).append(st_val)
        activity_candidates[pid].append(upd_at)

    dialog_rows = (
        await session.execute(
            select(Dialog.project_id, func.max(Dialog.last_activity_at))
            .where(Dialog.project_id.in_(project_ids))
            .group_by(Dialog.project_id)
        )
    ).all()
    for pid, max_act in dialog_rows:
        activity_candidates[pid].append(max_act)

    result: list[ProjectOut] = []
    for project, member in rows:
        snapshots = artifacts_by_project.get(project.id, [])
        backlog_status = compute_backlog_overview_status(
            backlog_estimates_by_project.get(project.id, [])
        )
        sprint_status = compute_sprint_overview_status(
            sprint_statuses_by_project.get(project.id, [])
        )
        overview = build_project_overview(
            project_id=project.id,
            title=project.title,
            onboarding_completed=project.onboarding_completed,
            onboarding_json=project.onboarding_json or {},
            snapshots=snapshots,
            extra_statuses={"backlog": backlog_status, "sprint": sprint_status},
        )
        pdlc_done = sum(phase.done for phase in overview.phases)
        pdlc_total = sum(phase.total for phase in overview.phases)
        needs_review_count = sum(
            1 for phase in overview.phases for mod in phase.modules if mod.needs_review
        )
        role: ProjectRole = "owner" if member.role == "owner" else "member"
        result.append(
            to_project_out(
                project,
                role=role,
                member_count=member_counts.get(project.id, 1),
                pdlc_done=pdlc_done,
                pdlc_total=pdlc_total,
                needs_review_count=needs_review_count,
                last_opened_at=member.last_opened_at,
                last_activity_at=_max_timestamp(activity_candidates[project.id]),
            )
        )
    return result


async def list_projects(
    session: AsyncSession,
    owner_id: str,
    *,
    scope: ProjectScope = "active",
) -> list[ProjectOut]:
    """Возвращает доступные пользователю проекты с фильтром active/archived/all."""
    stmt = (
        select(Project, ProjectMember)
        .join(ProjectMember, ProjectMember.project_id == Project.id)
        .where(ProjectMember.user_id == owner_id)
    )
    if scope == "active":
        stmt = stmt.where(Project.archived_at.is_(None))
    elif scope == "archived":
        stmt = stmt.where(Project.archived_at.is_not(None))
    stmt = stmt.order_by(Project.created_at, Project.id)
    rows = [
        cast(tuple[Project, ProjectMember], tuple(row))
        for row in (await session.execute(stmt)).all()
    ]
    return await _enrich_projects(session, rows)


async def _count_owned_projects(
    session: AsyncSession,
    owner_id: str,
    *,
    archived: bool,
) -> int:
    """Считает активные или архивные проекты владельца для раздельных квот."""
    clause = Project.archived_at.is_not(None) if archived else Project.archived_at.is_(None)
    return int(
        (
            await session.scalar(
                select(func.count(Project.id)).where(Project.owner_id == owner_id, clause)
            )
        )
        or 0
    )


async def create_project(
    session_factory: async_sessionmaker[AsyncSession],
    owner_id: str,
    payload: ProjectCreate,
    settings: Settings | None = None,
    *,
    demo: bool = False,
    filled_demo: bool = False,
) -> ProjectOut:
    """Создаёт проект (опционально из шаблона), запись owner и дефолтный общий чат."""
    template = (
        get_project_template(payload.template_id)
        if payload.template_id is not None and not demo
        else None
    )
    async with begin_immediate(session_factory) as session:
        demo_key = "filled-demo" if filled_demo else "demo"
        demo_id = str(uuid5(NAMESPACE_URL, f"gupkamentor:{demo_key}:{owner_id}")) if demo else None
        if demo_id:
            existing = await session.get(Project, demo_id)
            if existing is not None and existing.owner_id == owner_id:
                existing_member = await session.scalar(
                    select(ProjectMember).where(
                        ProjectMember.project_id == existing.id,
                        ProjectMember.user_id == owner_id,
                    )
                )
                if existing_member is not None:
                    enriched = await _enrich_projects(session, [(existing, existing_member)])
                    return enriched[0]
                return to_project_out(existing)
        if settings is not None:
            current_projects = await _count_owned_projects(session, owner_id, archived=False)
            if current_projects >= settings.max_projects_per_user:
                raise AppError(
                    code="QUOTA_EXCEEDED",
                    message="Превышен лимит количества проектов для одного аккаунта",
                    status_code=409,
                    details={"resource": "projects", "limit": settings.max_projects_per_user},
                )

        now = utc_now()
        project = Project(
            id=demo_id,
            owner_id=owner_id,
            title=payload.title,
            description=payload.description,
        )
        session.add(project)
        await session.flush()

        member = ProjectMember(
            project_id=project.id,
            user_id=owner_id,
            role="owner",
            joined_at=now,
        )
        session.add(member)
        default_dialog = Dialog(
            project_id=project.id,
            module_type=None,
            title="Общий чат",
            last_activity_at=now,
        )
        session.add(default_dialog)
        if demo:
            project.onboarding_json = dict(DEMO_ONBOARDING)
            project.onboarding_completed = True
            project.next_material_no = 2
            session.add(
                Material(
                    project_id=project.id,
                    code="M01",
                    title=DEMO_MATERIAL_TITLE,
                    content=DEMO_MATERIAL_CONTENT,
                    kind="note",
                    status="conducted",
                    created_by=owner_id,
                    conducted_at=now,
                )
            )
            if filled_demo:
                await fill_demo(session, project, owner_id)
        elif template is not None:
            project.onboarding_json = copy.deepcopy(template.onboarding)
            project.onboarding_completed = True
            if not project.description:
                project.description = template.description
            ikr_data = copy.deepcopy(template.ikr_data)
            ikr_artifact = Artifact(
                project_id=project.id,
                module_type="ikr",
                status=compute_artifact_status("ikr", ikr_data),
                current_version=1,
                data_json=ikr_data,
                updated_at=now,
            )
            session.add(ikr_artifact)
            await session.flush()
            session.add(
                ArtifactVersion(
                    artifact_id=ikr_artifact.id,
                    version_number=1,
                    data_json=copy.deepcopy(ikr_data),
                    source="manual",
                    rationale=f"Создано из шаблона {template.id}",
                    created_by=owner_id,
                    created_at=now,
                )
            )
            for idx, seed in enumerate(template.starter_backlog):
                session.add(
                    BacklogItem(
                        project_id=project.id,
                        title=seed.title,
                        item_type=seed.item_type,
                        priority=seed.priority,
                        status="todo",
                        epic=seed.epic,
                        executor=seed.executor,
                        acceptance_criteria_json=list(seed.acceptance_criteria),
                        position=idx,
                        version=1,
                        created_at=now,
                        updated_at=now,
                    )
                )
            if template.starter_backlog:
                project.backlog_version = 1
        await session.flush()
        enriched = await _enrich_projects(session, [(project, member)])

    return enriched[0]


async def open_demo_project(
    factory: async_sessionmaker[AsyncSession],
    owner_id: str,
    settings: Settings,
    *,
    filled: bool = False,
) -> ProjectOut:
    return await create_project(
        factory,
        owner_id,
        ProjectCreate(title=f"Демо · {DEMO_PROJECT_TITLE}", description=DEMO_PROJECT_DESCRIPTION),
        settings,
        demo=True,
        filled_demo=filled,
    )


async def get_project(session: AsyncSession, project_id: str, owner_id: str) -> ProjectOut:
    """Возвращает проект участника или 404 NOT_FOUND."""
    project, member = await get_accessible_project(session, project_id, owner_id)
    return (await _enrich_projects(session, [(project, member)]))[0]


async def update_project(
    session_factory: async_sessionmaker[AsyncSession],
    project_id: str,
    owner_id: str,
    payload: ProjectUpdate,
) -> ProjectOut:
    """Обновляет только явно переданные в PATCH поля активного проекта."""
    async with begin_immediate(session_factory) as session:
        project, member = await require_active_project(session, project_id, owner_id)
        if "title" in payload.model_fields_set and payload.title is not None:
            project.title = payload.title
        if "description" in payload.model_fields_set and payload.description is not None:
            project.description = payload.description
        project.updated_at = utc_now()
        await session.flush()
        return (await _enrich_projects(session, [(project, member)]))[0]


async def update_onboarding(
    session_factory: async_sessionmaker[AsyncSession],
    project_id: str,
    owner_id: str,
    payload: OnboardingPayload,
) -> ProjectOut:
    """Сохраняет ответы анкеты онбординга в новый dict и отмечает шаг завершённым."""
    async with begin_immediate(session_factory) as session:
        project, member = await require_active_project(session, project_id, owner_id)
        # Присваиваем новый dict, чтобы SQLAlchemy гарантированно зафиксировал изменение JSON.
        project.onboarding_json = payload.model_dump()
        project.onboarding_completed = True
        project.updated_at = utc_now()
        await session.flush()
        return (await _enrich_projects(session, [(project, member)]))[0]


async def mark_project_opened(
    session_factory: async_sessionmaker[AsyncSession],
    project_id: str,
    user_id: str,
) -> ProjectOpenOut:
    """Фиксирует персональную отметку последнего открытия активного проекта."""
    async with begin_immediate(session_factory) as session:
        project, member = await require_active_project(session, project_id, user_id)
        now = utc_now()
        member.last_opened_at = now
        await session.flush()
        return ProjectOpenOut(project_id=project.id, last_opened_at=now)


async def archive_project(
    session_factory: async_sessionmaker[AsyncSession],
    project_id: str,
    user_id: str,
    settings: Settings,
) -> ProjectOut:
    """Переводит проект в режим чтения (архив), только для владельца."""
    async with begin_immediate(session_factory) as session:
        project, member = await require_project_owner(session, project_id, user_id)
        if project.archived_at is None:
            archived_count = await _count_owned_projects(session, project.owner_id, archived=True)
            if archived_count >= settings.max_archived_projects_per_user:
                raise AppError(
                    code="QUOTA_EXCEEDED",
                    message="Превышен лимит количества архивных проектов для одного аккаунта",
                    status_code=409,
                    details={
                        "resource": "archived_projects",
                        "limit": settings.max_archived_projects_per_user,
                    },
                )
            now = utc_now()
            project.archived_at = now
            project.updated_at = now
            record_project_event(
                session,
                project_id=project_id,
                event_type="project_archived",
                actor_user_id=user_id,
                entity_type="project",
                entity_id=project_id,
                created_at=now,
            )
            await session.flush()
        return (await _enrich_projects(session, [(project, member)]))[0]


async def unarchive_project(
    session_factory: async_sessionmaker[AsyncSession],
    project_id: str,
    user_id: str,
    settings: Settings,
) -> ProjectOut:
    """Восстанавливает проект из архива с проверкой квоты активных проектов."""
    async with begin_immediate(session_factory) as session:
        project, member = await require_project_owner(session, project_id, user_id)
        if project.archived_at is not None:
            active_count = await _count_owned_projects(session, project.owner_id, archived=False)
            if active_count >= settings.max_projects_per_user:
                raise AppError(
                    code="QUOTA_EXCEEDED",
                    message="Превышен лимит количества активных проектов для одного аккаунта",
                    status_code=409,
                    details={"resource": "projects", "limit": settings.max_projects_per_user},
                )
            now = utc_now()
            project.archived_at = None
            project.updated_at = now
            record_project_event(
                session,
                project_id=project_id,
                event_type="project_unarchived",
                actor_user_id=user_id,
                entity_type="project",
                entity_id=project_id,
                created_at=now,
            )
            await session.flush()
        return (await _enrich_projects(session, [(project, member)]))[0]


async def duplicate_project(
    session_factory: async_sessionmaker[AsyncSession],
    project_id: str,
    user_id: str,
    payload: ProjectDuplicateRequest,
    settings: Settings,
) -> ProjectOut:
    """Создаёт активную копию проекта (онбординг, артефакты v1 и задачи todo без истории)."""
    async with begin_immediate(session_factory) as session:
        source, _member = await get_accessible_project(session, project_id, user_id)
        active_count = await _count_owned_projects(session, user_id, archived=False)
        if active_count >= settings.max_projects_per_user:
            raise AppError(
                code="QUOTA_EXCEEDED",
                message="Превышен лимит количества проектов для одного аккаунта",
                status_code=409,
                details={"resource": "projects", "limit": settings.max_projects_per_user},
            )

        now = utc_now()
        new_title = (payload.title or f"{source.title} (копия)").strip()[:200]
        copy_project = Project(
            owner_id=user_id,
            title=new_title,
            description=source.description,
            onboarding_json=copy.deepcopy(source.onboarding_json or {}),
            onboarding_completed=source.onboarding_completed,
            backlog_version=0,
            next_material_no=1,
            created_at=now,
            updated_at=now,
        )
        session.add(copy_project)
        await session.flush()

        new_member = ProjectMember(
            project_id=copy_project.id,
            user_id=user_id,
            role="owner",
            joined_at=now,
        )
        session.add(new_member)
        session.add(
            Dialog(
                project_id=copy_project.id,
                module_type=None,
                title="Общий чат",
                last_activity_at=now,
            )
        )

        source_artifacts = list(
            (
                await session.scalars(
                    select(Artifact).where(
                        Artifact.project_id == source.id,
                        Artifact.current_version > 0,
                    )
                )
            ).all()
        )
        for src_art in source_artifacts:
            copied_data = copy.deepcopy(src_art.data_json or {})
            new_art = Artifact(
                project_id=copy_project.id,
                module_type=src_art.module_type,
                status=compute_artifact_status(
                    cast(ArtifactModule, src_art.module_type), copied_data
                ),
                current_version=1,
                data_json=copied_data,
                updated_at=now,
            )
            session.add(new_art)
            await session.flush()
            session.add(
                ArtifactVersion(
                    artifact_id=new_art.id,
                    version_number=1,
                    data_json=copy.deepcopy(copied_data),
                    source="manual",
                    rationale="Копия проекта",
                    created_by=user_id,
                    created_at=now,
                )
            )

        source_backlog = list(
            (
                await session.scalars(
                    select(BacklogItem)
                    .where(BacklogItem.project_id == source.id)
                    .order_by(BacklogItem.position.asc(), BacklogItem.id.asc())
                )
            ).all()
        )
        for idx, src_item in enumerate(source_backlog):
            session.add(
                BacklogItem(
                    project_id=copy_project.id,
                    title=src_item.title,
                    item_type=src_item.item_type,
                    priority=src_item.priority,
                    status="todo",
                    epic=src_item.epic,
                    assignee_user_id=None,
                    executor=src_item.executor,
                    executor_reason=src_item.executor_reason,
                    estimate_hours=src_item.estimate_hours,
                    story_points=src_item.story_points,
                    result_url=None,
                    acceptance_criteria_json=list(src_item.acceptance_criteria_json or []),
                    position=idx,
                    version=1,
                    started_at=None,
                    completed_at=None,
                    created_at=now,
                    updated_at=now,
                )
            )
        if source_backlog:
            copy_project.backlog_version = 1
        await session.flush()
        return (await _enrich_projects(session, [(copy_project, new_member)]))[0]


async def delete_project(
    session_factory: async_sessionmaker[AsyncSession],
    project_id: str,
    user_id: str,
    confirm_title: str,
) -> None:
    """Безвозвратно удаляет проект (active или archived) после проверки названия и чистит FTS."""
    async with begin_immediate(session_factory) as session:
        project, _member = await require_project_owner(session, project_id, user_id)
        if confirm_title.strip() != project.title.strip():
            raise AppError(
                code="CONFIRMATION_MISMATCH",
                message="Название проекта не совпадает для подтверждения удаления",
                status_code=400,
            )
        # Каскадное удаление в SQLite не вызывает AFTER DELETE триггеры на materials.
        await session.execute(
            text("DELETE FROM materials_fts WHERE project_id = :project_id"),
            {"project_id": project.id},
        )
        await session.delete(project)


async def get_project_overview(
    session: AsyncSession,
    project_id: str,
    owner_id: str,
) -> ProjectOverviewOut:
    """Вычисляет прогресс 3 фаз PDLC, needs_review, current_stage и project_status."""
    project, _member = await get_accessible_project(session, project_id, owner_id)
    artifacts = (
        await session.scalars(select(Artifact).where(Artifact.project_id == project.id))
    ).all()
    snapshots = [
        ArtifactSnapshot(
            module_type=artifact.module_type,
            status=artifact.status,
            version=artifact.current_version,
            updated_at=artifact.updated_at,
        )
        for artifact in artifacts
    ]
    backlog_rows = (
        await session.execute(
            select(
                BacklogItem.estimate_hours,
                BacklogItem.story_points,
                BacklogItem.status,
                BacklogItem.started_at,
                BacklogItem.completed_at,
            ).where(BacklogItem.project_id == project.id)
        )
    ).all()
    backlog_estimates = [(est_h, sp) for est_h, sp, _st, _sa, _ca in backlog_rows]
    cycle_time = compute_backlog_cycle_time(
        [
            _BacklogCycleSample(status=st, started_at=started_at, completed_at=completed_at)
            for _eh, _sp, st, started_at, completed_at in backlog_rows
        ]
    )
    sprint_statuses = list(
        (await session.scalars(select(Sprint.status).where(Sprint.project_id == project.id))).all()
    )
    backlog_status = compute_backlog_overview_status(backlog_estimates)
    sprint_status = compute_sprint_overview_status(sprint_statuses)
    return build_project_overview(
        project_id=project.id,
        title=project.title,
        onboarding_completed=project.onboarding_completed,
        onboarding_json=project.onboarding_json or {},
        snapshots=snapshots,
        extra_statuses={"backlog": backlog_status, "sprint": sprint_status},
        cycle_time=cycle_time,
    )


async def get_project_recap(
    session: AsyncSession,
    project_id: str,
    user_id: str,
) -> ProjectRecapOut:
    """Собирает персональный read-only recap изменений коллег и открытых задач участника."""
    project, _member = await get_accessible_project(session, project_id, user_id)

    decisions_stmt = (
        select(
            Artifact.module_type,
            ArtifactVersion,
            User.name,
            AiDraft.summary,
            AiDraft.cited_source_ids_json,
            Message.meta_json,
        )
        .join(Artifact, Artifact.id == ArtifactVersion.artifact_id)
        .outerjoin(User, User.id == ArtifactVersion.created_by)
        .outerjoin(
            AiDraft,
            (AiDraft.id == ArtifactVersion.draft_id)
            & (AiDraft.project_id == project.id)
            & (AiDraft.status == "applied"),
        )
        .outerjoin(
            Message,
            (Message.id == AiDraft.message_id) & (Message.dialog_id == AiDraft.dialog_id),
        )
        .where(
            Artifact.project_id == project.id,
            ArtifactVersion.created_by.is_not(None),
            ArtifactVersion.created_by != user_id,
        )
        .order_by(
            ArtifactVersion.created_at.desc(),
            ArtifactVersion.version_number.desc(),
            ArtifactVersion.id.desc(),
        )
        .limit(3)
    )
    decision_rows = (await session.execute(decisions_stmt)).all()
    recent_team_decisions = [
        RecapDecisionOut(
            module=module_type,
            version=version_row.version_number,
            author_user_id=str(version_row.created_by),
            author_name=clean_optional_text(author_name),
            source=version_row.source,
            summary=clean_optional_text(draft_summary),
            rationale=clean_optional_text(version_row.rationale),
            cited_source_ids=extract_cited_source_ids(draft_cited, message_meta),
            created_at=version_row.created_at,
        )
        for (
            module_type,
            version_row,
            author_name,
            draft_summary,
            draft_cited,
            message_meta,
        ) in decision_rows
        if version_row.created_by is not None
    ]

    backlog_stmt = (
        select(BacklogItem)
        .where(
            BacklogItem.project_id == project.id,
            BacklogItem.assignee_user_id == user_id,
            BacklogItem.status != "done",
        )
        .order_by(BacklogItem.position, BacklogItem.created_at, BacklogItem.id)
    )
    backlog_rows = sorted(
        (await session.scalars(backlog_stmt)).all(),
        key=lambda item: (
            _RECAP_PRIORITY_RANK.get(item.priority, 4),
            item.position,
            item.created_at,
            item.id,
        ),
    )
    my_action_items: list[RecapActionItemOut] = [
        RecapActionItemOut(
            kind="backlog",
            id=item.id,
            title=item.title,
            target_tool="backlog",
            status=item.status,
            priority=item.priority,
        )
        for item in backlog_rows
    ]

    retro_stmt = (
        select(TeamReview)
        .where(TeamReview.project_id == project.id, TeamReview.kind == "retro")
        .order_by(TeamReview.review_date.desc(), TeamReview.created_at.desc(), TeamReview.id.desc())
    )
    for review in (await session.scalars(retro_stmt)).all():
        review_out = to_team_review_out(review)
        for idx, imp in enumerate(review_out.items.improvements):
            if imp.owner_user_id != user_id or imp.status == "done":
                continue
            action_title = clean_optional_text(imp.action)
            if action_title is None:
                continue
            my_action_items.append(
                RecapActionItemOut(
                    kind="retro_improvement",
                    id=f"{review.id}:{idx}",
                    title=action_title,
                    target_tool="team_reviews",
                    status="open",
                    due_date=clean_optional_text(imp.due_date),
                    review_id=review.id,
                )
            )

    has_personal_updates = bool(recent_team_decisions or my_action_items)
    first_step: RecapFirstStepOut | None = None
    if my_action_items:
        first_item = my_action_items[0]
        step_label = (
            "Открыть задачу в бэклоге"
            if first_item.target_tool == "backlog"
            else "Открыть обещание во встречах"
        )
        first_step = RecapFirstStepOut(
            target_tool=first_item.target_tool,
            item_kind=first_item.kind,
            item_id=first_item.id,
            item_title=first_item.title,
            label=step_label,
        )

    return ProjectRecapOut(
        project_id=project.id,
        has_personal_updates=has_personal_updates,
        recent_team_decisions=recent_team_decisions,
        my_action_items=my_action_items,
        first_step=first_step,
    )


def _extract_workspace_resume_fields(
    state_json: dict[str, object] | None,
) -> tuple[str | None, str | None, str | None, str | None]:
    """Извлекает (tab_kind, module_key, tab_id, active_dialog_id) из state_json."""
    if not isinstance(state_json, dict):
        return None, None, None, None
    raw_dialog_id = state_json.get("active_dialog_id")
    active_dialog_id = raw_dialog_id if isinstance(raw_dialog_id, str) else None
    panels = state_json.get("panels")
    if not isinstance(panels, list) or not panels:
        return None, None, None, active_dialog_id
    active_panel_id = state_json.get("active_panel_id")
    panel = next(
        (p for p in panels if isinstance(p, dict) and p.get("id") == active_panel_id),
        panels[0] if isinstance(panels[0], dict) else None,
    )
    if not isinstance(panel, dict):
        return None, None, None, active_dialog_id
    tabs = panel.get("tabs")
    if not isinstance(tabs, list) or not tabs:
        return None, None, None, active_dialog_id
    active_tab_id = panel.get("active_tab_id")
    tab = next(
        (t for t in tabs if isinstance(t, dict) and t.get("id") == active_tab_id),
        tabs[0] if isinstance(tabs[0], dict) else None,
    )
    if not isinstance(tab, dict):
        return None, None, None, active_dialog_id
    tab_kind = tab.get("kind") if isinstance(tab.get("kind"), str) else None
    module_key = tab.get("module_key") if isinstance(tab.get("module_key"), str) else None
    tab_id = tab.get("id") if isinstance(tab.get("id"), str) else None
    return tab_kind, module_key, tab_id, active_dialog_id


def _week_monday_iso(ts: datetime) -> str:
    """Возвращает ISO-дату понедельника недели UTC для заданного datetime."""
    utc_dt = _normalize_utc(ts) or datetime.now(UTC)
    monday = (utc_dt - timedelta(days=utc_dt.weekday())).date()
    return monday.isoformat()


async def _build_activity_weeks(
    session: AsyncSession,
    project_ids: Sequence[str],
) -> list[HubActivityWeekOut]:
    """Считает активность по активным проектам за последние 8 недель UTC пакетно."""
    today_utc = utc_now().date()
    current_monday = today_utc - timedelta(days=today_utc.weekday())
    week_starts = [
        (current_monday - timedelta(weeks=offset)).isoformat()
        for offset in range(_ACTIVITY_WEEKS - 1, -1, -1)
    ]
    if not project_ids:
        return [HubActivityWeekOut(week_start=ws, events_count=0) for ws in week_starts]

    window_start = datetime.combine(
        current_monday - timedelta(weeks=_ACTIVITY_WEEKS - 1),
        datetime.min.time(),
        tzinfo=UTC,
    )
    counts: Counter[str] = Counter()
    version_dates = (
        await session.scalars(
            select(ArtifactVersion.created_at)
            .join(Artifact, Artifact.id == ArtifactVersion.artifact_id)
            .where(Artifact.project_id.in_(project_ids), ArtifactVersion.created_at >= window_start)
        )
    ).all()
    for ts in version_dates:
        counts[_week_monday_iso(ts)] += 1

    backlog_dates = (
        await session.scalars(
            select(BacklogItem.updated_at).where(
                BacklogItem.project_id.in_(project_ids), BacklogItem.updated_at >= window_start
            )
        )
    ).all()
    for ts in backlog_dates:
        counts[_week_monday_iso(ts)] += 1

    message_dates = (
        await session.scalars(
            select(Message.created_at)
            .join(Dialog, Dialog.id == Message.dialog_id)
            .where(Dialog.project_id.in_(project_ids), Message.created_at >= window_start)
        )
    ).all()
    for ts in message_dates:
        counts[_week_monday_iso(ts)] += 1

    review_dates = (
        await session.scalars(
            select(TeamReview.created_at).where(
                TeamReview.project_id.in_(project_ids), TeamReview.created_at >= window_start
            )
        )
    ).all()
    for ts in review_dates:
        counts[_week_monday_iso(ts)] += 1

    return [HubActivityWeekOut(week_start=ws, events_count=counts.get(ws, 0)) for ws in week_starts]


async def get_projects_hub(session: AsyncSession, user_id: str) -> ProjectsHubOut:
    """Возвращает агрегированную сводку рабочего центра /dashboard без N+1."""
    stmt = (
        select(Project, ProjectMember)
        .join(ProjectMember, ProjectMember.project_id == Project.id)
        .where(ProjectMember.user_id == user_id, Project.archived_at.is_(None))
        .order_by(Project.created_at, Project.id)
    )
    rows = [
        cast(tuple[Project, ProjectMember], tuple(row))
        for row in (await session.execute(stmt)).all()
    ]
    projects_out = await _enrich_projects(session, rows)
    if not rows:
        return ProjectsHubOut(
            projects=[],
            resume_target=None,
            activity_weeks=await _build_activity_weeks(session, []),
            action_items=[],
        )

    project_ids = [project.id for project, _member in rows]
    project_titles = {project.id: project.title for project, _member in rows}

    # Персональная точка возврата: последний открытый или fallback на свежий активный.
    opened_rows = [
        (project, member, _normalize_utc(member.last_opened_at))
        for project, member in rows
        if member.last_opened_at is not None
    ]
    if opened_rows:
        target_project, _target_member, target_opened_at = max(
            opened_rows,
            key=lambda item: (item[2] or datetime.min.replace(tzinfo=UTC), item[0].id),
        )
        resume_source: Literal["last_opened", "recent_fallback"] = "last_opened"
        resume_last_opened: datetime | None = target_opened_at
    else:
        target_project, _target_member = max(
            rows,
            key=lambda pair: (
                _normalize_utc(pair[0].updated_at) or datetime.min.replace(tzinfo=UTC),
                pair[0].id,
            ),
        )
        resume_source = "recent_fallback"
        resume_last_opened = None

    ws_row = await session.scalar(
        select(ProjectWorkspace).where(
            ProjectWorkspace.project_id == target_project.id,
            ProjectWorkspace.user_id == user_id,
        )
    )
    tab_kind, module_key, tab_id, active_dialog_id = _extract_workspace_resume_fields(
        ws_row.state_json if ws_row is not None else None
    )
    if active_dialog_id is not None:
        dialog_exists = await session.scalar(
            select(Dialog.id).where(
                Dialog.id == active_dialog_id,
                Dialog.project_id == target_project.id,
            )
        )
        if dialog_exists is None:
            active_dialog_id = None
    resume_target = HubResumeTargetOut(
        project_id=target_project.id,
        project_title=target_project.title,
        source=resume_source,
        last_opened_at=resume_last_opened,
        active_tab_kind=tab_kind,
        active_module_key=module_key,
        active_tab_id=tab_id,
        active_dialog_id=active_dialog_id,
    )

    activity_weeks = await _build_activity_weeks(session, project_ids)

    action_items: list[HubActionItemOut] = []
    backlog_rows = sorted(
        (
            await session.scalars(
                select(BacklogItem).where(
                    BacklogItem.project_id.in_(project_ids),
                    BacklogItem.assignee_user_id == user_id,
                    BacklogItem.status != "done",
                )
            )
        ).all(),
        key=lambda item: (
            _RECAP_PRIORITY_RANK.get(item.priority, 4),
            item.updated_at.timestamp() * -1,
            item.id,
        ),
    )
    for item in backlog_rows:
        if len(action_items) >= _HUB_ACTION_LIMIT:
            break
        action_items.append(
            HubActionItemOut(
                kind="backlog",
                id=item.id,
                project_id=item.project_id,
                project_title=project_titles.get(item.project_id, ""),
                title=item.title,
                target_tool="backlog",
                status=item.status,
                priority=item.priority,
            )
        )

    if len(action_items) < _HUB_ACTION_LIMIT:
        retro_rows = (
            await session.scalars(
                select(TeamReview)
                .where(TeamReview.project_id.in_(project_ids), TeamReview.kind == "retro")
                .order_by(
                    TeamReview.review_date.desc(),
                    TeamReview.created_at.desc(),
                    TeamReview.id.desc(),
                )
            )
        ).all()
        latest_retro_by_project: dict[str, TeamReview] = {}
        for rev in retro_rows:
            latest_retro_by_project.setdefault(rev.project_id, rev)
        for pid, rev in latest_retro_by_project.items():
            if len(action_items) >= _HUB_ACTION_LIMIT:
                break
            review_out = to_team_review_out(rev)
            for idx, imp in enumerate(review_out.items.improvements):
                if len(action_items) >= _HUB_ACTION_LIMIT:
                    break
                if imp.owner_user_id != user_id or imp.status == "done":
                    continue
                action_title = clean_optional_text(imp.action)
                if action_title is None:
                    continue
                action_items.append(
                    HubActionItemOut(
                        kind="retro_improvement",
                        id=f"{rev.id}:{idx}",
                        project_id=pid,
                        project_title=project_titles.get(pid, ""),
                        title=action_title,
                        target_tool="team_reviews",
                        status="open",
                        review_id=rev.id,
                    )
                )

    if len(action_items) < _HUB_ACTION_LIMIT:
        artifact_rows = (
            await session.scalars(select(Artifact).where(Artifact.project_id.in_(project_ids)))
        ).all()
        snaps_by_project: dict[str, list[ArtifactSnapshot]] = {}
        for art in artifact_rows:
            snaps_by_project.setdefault(art.project_id, []).append(
                ArtifactSnapshot(
                    module_type=art.module_type,
                    status=art.status,
                    version=art.current_version,
                    updated_at=art.updated_at,
                )
            )
        for project, _member in rows:
            if len(action_items) >= _HUB_ACTION_LIMIT:
                break
            review_map = compute_needs_review_map(snaps_by_project.get(project.id, []))
            flagged_module = next((mod for mod, flagged in review_map.items() if flagged), None)
            if flagged_module is None:
                continue
            mod_label = _MODULE_LABELS.get(flagged_module, flagged_module)
            action_items.append(
                HubActionItemOut(
                    kind="needs_review",
                    id=f"review:{project.id}:{flagged_module}",
                    project_id=project.id,
                    project_title=project.title,
                    title=f"Пересмотреть модуль «{mod_label}»",
                    target_tool=flagged_module,
                    status="needs_review",
                    module_key=flagged_module,
                )
            )

    return ProjectsHubOut(
        projects=projects_out,
        resume_target=resume_target,
        activity_weeks=activity_weeks,
        action_items=action_items,
    )


async def get_project_pulse(
    session: AsyncSession,
    project_id: str,
    user_id: str,
) -> ProjectPulseOut:
    """Возвращает пульс качества доказательств, обещаний ретро и готовности задач."""
    project, _member = await get_accessible_project(session, project_id, user_id)

    member_count = int(
        (
            await session.scalar(
                select(func.count(ProjectMember.id)).where(ProjectMember.project_id == project.id)
            )
        )
        or 1
    )

    version_rows = (
        await session.execute(
            select(
                ArtifactVersion.id,
                AiDraft.cited_source_ids_json,
                Message.meta_json,
            )
            .join(Artifact, Artifact.id == ArtifactVersion.artifact_id)
            .outerjoin(
                AiDraft,
                (AiDraft.id == ArtifactVersion.draft_id)
                & (AiDraft.project_id == project.id)
                & (AiDraft.status == "applied"),
            )
            .outerjoin(
                Message,
                (Message.id == AiDraft.message_id) & (Message.dialog_id == AiDraft.dialog_id),
            )
            .where(Artifact.project_id == project.id)
        )
    ).all()
    total_versions = len(version_rows)
    cited_versions = sum(
        1
        for _vid, draft_cited, msg_meta in version_rows
        if extract_cited_source_ids(draft_cited, msg_meta)
    )
    evidence_ratio = round(cited_versions / total_versions, 4) if total_versions > 0 else None

    artifacts = (
        await session.scalars(select(Artifact).where(Artifact.project_id == project.id))
    ).all()
    snapshots = [
        ArtifactSnapshot(
            module_type=art.module_type,
            status=art.status,
            version=art.current_version,
            updated_at=art.updated_at,
        )
        for art in artifacts
    ]
    needs_review_modules = [
        mod for mod, flagged in compute_needs_review_map(snapshots).items() if flagged
    ]

    latest_retro = await session.scalar(
        select(TeamReview)
        .where(TeamReview.project_id == project.id, TeamReview.kind == "retro")
        .order_by(TeamReview.review_date.desc(), TeamReview.created_at.desc(), TeamReview.id.desc())
        .limit(1)
    )
    open_retro_commitments = 0
    if latest_retro is not None:
        review_out = to_team_review_out(latest_retro)
        open_retro_commitments = sum(
            1
            for imp in review_out.items.improvements
            if imp.status != "done" and clean_optional_text(imp.action) is not None
        )

    open_backlog_rows = (
        await session.execute(
            select(BacklogItem.executor, BacklogItem.acceptance_criteria_json).where(
                BacklogItem.project_id == project.id,
                BacklogItem.status != "done",
            )
        )
    ).all()
    total_open_tasks = len(open_backlog_rows)
    agent_ready_tasks = sum(
        1
        for executor, criteria in open_backlog_rows
        if executor == "agent"
        and isinstance(criteria, list)
        and any(str(c).strip() for c in criteria)
    )

    return ProjectPulseOut(
        project_id=project.id,
        evidence_backed_ratio=evidence_ratio,
        cited_versions_count=cited_versions,
        total_versions_count=total_versions,
        open_retro_commitments=open_retro_commitments,
        needs_review_modules=needs_review_modules,
        agent_ready_tasks_count=agent_ready_tasks,
        total_open_tasks_count=total_open_tasks,
        is_solo=member_count <= 1,
    )
