"""Сервис подтверждённых вех проекта (project_events) и Canvas-таймлайна (0 PII)."""

from __future__ import annotations

import base64
import binascii
import json
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, event, insert, or_, select
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapper

from app.core.errors import AppError
from app.core.pii import redact_pii
from app.storage.models import (
    DiscussionState,
    Project,
    ProjectEvent,
    ProjectMember,
    User,
    UserNotification,
    generate_uuid,
    utc_now,
)

ProjectEventType = Literal[
    "artifact_version_saved",
    "draft_applied",
    "backlog_item_created",
    "backlog_status_changed",
    "sprint_started",
    "sprint_completed",
    "team_review_created",
    "member_joined",
    "project_archived",
    "project_unarchived",
]


class RecentAction(BaseModel):
    id: str
    project_id: str
    title: str
    event_type: str
    created_at: datetime


async def recent_actions(session: AsyncSession, user_id: str) -> list[RecentAction]:
    stmt = (
        select(
            ProjectEvent.id,
            Project.id.label("project_id"),
            Project.title,
            ProjectEvent.event_type,
            ProjectEvent.created_at,
        )
        .select_from(ProjectEvent)
        .join(Project, Project.id == ProjectEvent.project_id)
        .join(ProjectMember, ProjectMember.project_id == Project.id)
        .where(
            ProjectMember.user_id == user_id,
            ProjectEvent.actor_user_id == user_id,
            Project.archived_at.is_(None),
        )
        .order_by(ProjectEvent.created_at.desc(), ProjectEvent.id.desc())
        .limit(15)
    )
    return [RecentAction.model_validate(row) for row in (await session.execute(stmt)).mappings()]


_MAX_META_STR_LEN = 160
_MAX_META_KEYS = 16


def _normalize_utc(value: datetime) -> datetime:
    """Гарантирует tzinfo=UTC при сериализации и кодировании курсора."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _sanitize_meta(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Очищает метаданные события от PII и ограничивает размер полей."""
    if not raw:
        return {}
    cleaned: dict[str, Any] = {}
    for key, value in list(raw.items())[:_MAX_META_KEYS]:
        safe_key = str(key).strip()[:48]
        if not safe_key:
            continue
        if value is None or isinstance(value, bool | int | float):
            cleaned[safe_key] = value
        elif isinstance(value, str):
            redacted = redact_pii(value.strip())
            cleaned[safe_key] = redacted[:_MAX_META_STR_LEN]
        else:
            cleaned[safe_key] = redact_pii(str(value).strip())[:_MAX_META_STR_LEN]
    return cleaned


def _encode_cursor(created_at: datetime, event_id: str) -> str:
    """Кодирует keyset-курсор (created_at, id) в компактную base64url-строку."""
    payload = {"ts": _normalize_utc(created_at).isoformat(), "id": event_id}
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_cursor(cursor: str) -> tuple[datetime, str]:
    """Декодирует keyset-курсор или возвращает 422 VALIDATION_ERROR."""
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        decoded = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        if not isinstance(decoded, dict):
            raise ValueError("Cursor payload must be object")
        ts_raw = decoded.get("ts")
        event_id = decoded.get("id")
        if not isinstance(ts_raw, str) or not isinstance(event_id, str) or not event_id.strip():
            raise ValueError("Missing ts or id")
        parsed_dt = _normalize_utc(datetime.fromisoformat(ts_raw))
        return parsed_dt, event_id.strip()
    except (ValueError, TypeError, binascii.Error, UnicodeDecodeError) as exc:
        raise AppError(
            code="VALIDATION_ERROR",
            message="Некорректный курсор пагинации таймлайна",
            status_code=422,
        ) from exc


class ProjectTimelineEventOut(BaseModel):
    """Публичная запись подтверждённого события истории проекта (0 PII)."""

    id: str
    project_id: str
    event_type: ProjectEventType
    actor_user_id: str | None = None
    actor_name: str | None = None
    entity_type: str | None = None
    entity_id: str | None = None
    meta: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def ensure_utc(cls, value: datetime) -> datetime:
        return _normalize_utc(value)


class ProjectTimelineOut(BaseModel):
    """Страница событий истории проекта с курсорной пагинацией."""

    items: list[ProjectTimelineEventOut] = Field(default_factory=list)
    next_cursor: str | None = None
    has_more: bool = False


def record_project_event(
    session: AsyncSession,
    *,
    project_id: str,
    event_type: ProjectEventType,
    actor_user_id: str | None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    meta: dict[str, Any] | None = None,
    created_at: datetime | None = None,
) -> ProjectEvent:
    """Добавляет подтверждённую веху проекта в текущую транзакцию (без PII)."""
    event = ProjectEvent(
        project_id=project_id,
        event_type=event_type,
        actor_user_id=actor_user_id,
        entity_type=entity_type[:32] if entity_type else None,
        entity_id=entity_id[:64] if entity_id else None,
        meta_json=_sanitize_meta(meta),
        created_at=_normalize_utc(created_at) if created_at is not None else utc_now(),
    )
    session.add(event)
    return event


_SECTION_TARGETS = {
    "ikr": "ikr",
    "research_plan": "research",
    "research_analysis": "research",
    "smarter": "smarter",
    "canvas": "canvas",
    "story_map": "story_map",
    "backlog": "backlog",
    "sprint": "sprints",
}


def event_targets(event_type: str, entity_id: str | None, meta: dict[str, Any]) -> set[str]:
    targets: set[str] = set()
    if event_type in {"artifact_version_saved", "draft_applied"}:
        module = meta.get("module_type") or meta.get("artifact_type")
        if isinstance(module, str) and module in _SECTION_TARGETS:
            targets.add(_SECTION_TARGETS[module])
    elif event_type.startswith("backlog_"):
        targets.add("backlog")
        if entity_id:
            targets.add("task:" + entity_id)
    elif event_type.startswith("sprint_") or event_type == "team_review_created":
        targets.add("sprints")
    return targets


@event.listens_for(ProjectEvent, "after_insert")
def notify_section_subscribers(
    mapper: Mapper[ProjectEvent], connection: Connection, value: ProjectEvent
) -> None:
    """Создаёт уведомления в одной транзакции только действующим участникам."""
    targets = event_targets(value.event_type, value.entity_id, value.meta_json)
    if not targets:
        return
    subscribers = (
        connection.execute(
            select(DiscussionState.user_id)
            .join(
                ProjectMember,
                and_(
                    ProjectMember.project_id == DiscussionState.project_id,
                    ProjectMember.user_id == DiscussionState.user_id,
                ),
            )
            .where(
                DiscussionState.project_id == value.project_id,
                DiscussionState.target.in_(targets),
                DiscussionState.subscribed.is_(True),
            )
        )
        .scalars()
        .all()
    )
    for uid in set(subscribers):
        if uid == value.actor_user_id:
            continue
        connection.execute(
            insert(UserNotification).values(
                id=generate_uuid(),
                user_id=uid,
                project_id=value.project_id,
                event_type="section_changed",
                title="Изменился раздел проекта",
                body="",
                target_path=f"/projects/{value.project_id}?tool=overview",
                actor_user_id=value.actor_user_id,
                dedup_key=None,
                read_at=None,
                created_at=value.created_at,
            )
        )


async def list_project_timeline(
    session: AsyncSession,
    project_id: str,
    user_id: str,
    *,
    limit: int = 50,
    cursor: str | None = None,
    event_type: ProjectEventType | None = None,
) -> ProjectTimelineOut:
    """Возвращает подтверждённые вехи проекта с keyset-пагинацией (read-only для архива)."""
    from app.services.membership import get_accessible_project

    await get_accessible_project(session, project_id, user_id)

    stmt = select(ProjectEvent).where(ProjectEvent.project_id == project_id)
    if event_type is not None:
        stmt = stmt.where(ProjectEvent.event_type == event_type)
    if cursor is not None:
        cursor_dt, cursor_id = _decode_cursor(cursor)
        stmt = stmt.where(
            or_(
                ProjectEvent.created_at < cursor_dt,
                and_(ProjectEvent.created_at == cursor_dt, ProjectEvent.id < cursor_id),
            )
        )

    rows = list(
        (
            await session.scalars(
                stmt.order_by(ProjectEvent.created_at.desc(), ProjectEvent.id.desc()).limit(
                    limit + 1
                )
            )
        ).all()
    )
    has_more = len(rows) > limit
    page = rows[:limit]

    actor_ids = {row.actor_user_id for row in page if row.actor_user_id is not None}
    actor_names: dict[str, str] = {}
    if actor_ids:
        actor_rows = (
            await session.execute(select(User.id, User.name).where(User.id.in_(actor_ids)))
        ).all()
        actor_names = {uid: name for uid, name in actor_rows}

    items = [
        ProjectTimelineEventOut(
            id=row.id,
            project_id=row.project_id,
            event_type=row.event_type,  # type: ignore[arg-type]
            actor_user_id=row.actor_user_id,
            actor_name=actor_names.get(row.actor_user_id) if row.actor_user_id else None,
            entity_type=row.entity_type,
            entity_id=row.entity_id,
            meta=dict(row.meta_json or {}),
            created_at=row.created_at,
        )
        for row in page
    ]
    next_cursor = _encode_cursor(page[-1].created_at, page[-1].id) if has_more and page else None
    return ProjectTimelineOut(items=items, next_cursor=next_cursor, has_more=has_more)
