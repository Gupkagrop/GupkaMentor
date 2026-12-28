"""Сервисный слой персональных уведомлений, объединённой ленты и 15-минутной дедупликации."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import AppError
from app.storage.database import begin_immediate
from app.storage.models import (
    Announcement,
    AnnouncementRead,
    PersonalProjectShare,
    Project,
    ProjectMember,
    UserNotification,
    utc_now,
)

NotificationEventType = Literal[
    "mention",
    "discussion",
    "draft_applied",
    "task_assigned",
    "needs_review",
    "member_joined",
    "sprint_started",
]
NotificationFeedKind = Literal["all", "event", "announcement"]

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")
_WHITESPACE_RE = re.compile(r"\s+")
_DEDUP_WINDOW = timedelta(minutes=15)


class UnreadCountOut(BaseModel):
    """Счётчики непрочитанных объявлений, событий проектов и флаг режима обслуживания."""

    announcements_unread: int = Field(ge=0)
    events_unread: int = Field(ge=0)
    total_unread: int = Field(ge=0)
    maintenance_mode: bool = False
    maintenance_message: str | None = None


class NotificationFeedItemOut(BaseModel):
    """Элемент объединённой ленты уведомлений (событие или объявление)."""

    id: str
    kind: Literal["event", "announcement"]
    event_type: str | None = None
    project_id: str | None = None
    title: str
    body: str
    target_path: str | None = None
    read: bool
    read_at: datetime | None = None
    created_at: datetime


class NotificationFeedResponse(BaseModel):
    """Пагинированная лента уведомлений пользователя."""

    items: list[NotificationFeedItemOut] = Field(default_factory=list)
    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)


class MarkAllReadOut(BaseModel):
    """Результат массовой отметки всех уведомлений прочитанными."""

    marked_announcements: int = Field(ge=0)
    marked_events: int = Field(ge=0)


def sanitize_internal_path(raw_path: str | None) -> str:
    """Разрешает только безопасный относительный внутренний путь (без схемы и //)."""
    if not raw_path or not isinstance(raw_path, str):
        return "/dashboard"
    cleaned = _CONTROL_CHARS_RE.sub("", raw_path).strip()
    if not cleaned.startswith("/") or cleaned.startswith("//") or "://" in cleaned:
        return "/dashboard"
    if "\\" in cleaned or len(cleaned) > 300:
        return "/dashboard"
    return cleaned


def sanitize_notification_text(raw: str | None, max_len: int) -> str:
    """Убирает управляющие символы, схлопывает пробелы и обрезает текст по длине."""
    if not raw or not isinstance(raw, str):
        return ""
    cleaned = _CONTROL_CHARS_RE.sub(" ", raw)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip()
    return cleaned[:max_len]


async def emit_project_notification(
    session: AsyncSession,
    *,
    project_id: str,
    event_type: NotificationEventType,
    title: str,
    body: str = "",
    target_path: str = "/dashboard",
    actor_user_id: str | None,
    recipient_user_ids: Sequence[str] | None = None,
    dedup_key: str | None = None,
) -> int:
    """Пишет уведомления внутри текущей транзакции, исключая инициатора и склеивая дубли."""
    if recipient_user_ids is None:
        raw_recipients = list(
            (
                await session.scalars(
                    select(ProjectMember.user_id).where(ProjectMember.project_id == project_id)
                )
            ).all()
        )
    else:
        raw_recipients = list(recipient_user_ids)

    targets = [uid for uid in dict.fromkeys(raw_recipients) if uid and uid != actor_user_id]
    if not targets:
        return 0

    clean_title = sanitize_notification_text(title, 200) or "Событие проекта"
    clean_body = sanitize_notification_text(body, 500)
    clean_path = sanitize_internal_path(target_path)
    clean_dedup = sanitize_notification_text(dedup_key, 128) or None
    now = utc_now()
    dedup_cutoff = now - _DEDUP_WINDOW

    written = 0
    for uid in targets:
        existing: UserNotification | None = None
        if clean_dedup is not None:
            existing = await session.scalar(
                select(UserNotification)
                .where(
                    UserNotification.user_id == uid,
                    UserNotification.dedup_key == clean_dedup,
                    UserNotification.read_at.is_(None),
                    UserNotification.created_at >= dedup_cutoff,
                )
                .order_by(UserNotification.created_at.desc(), UserNotification.id.desc())
                .limit(1)
            )
        if existing is not None:
            existing.title = clean_title
            existing.body = clean_body
            existing.target_path = clean_path
            existing.actor_user_id = actor_user_id
            existing.created_at = now
        else:
            session.add(
                UserNotification(
                    user_id=uid,
                    project_id=project_id,
                    event_type=event_type,
                    title=clean_title,
                    body=clean_body,
                    target_path=clean_path,
                    actor_user_id=actor_user_id,
                    dedup_key=clean_dedup,
                    read_at=None,
                    created_at=now,
                )
            )
        written += 1
    return written


def _accessible_events_clause(user_id: str) -> object:
    """Условие актуального доступа к событиям: глобальные или по проектам с членством."""
    member_projects = select(ProjectMember.project_id).where(ProjectMember.user_id == user_id)
    return or_(
        UserNotification.project_id.is_(None),
        UserNotification.project_id.in_(member_projects),
        select(PersonalProjectShare.id)
        .join(Project, Project.id == PersonalProjectShare.project_id)
        .where(
            PersonalProjectShare.user_id == user_id,
            PersonalProjectShare.project_id == UserNotification.project_id,
            UserNotification.dedup_key == "personal-share:" + PersonalProjectShare.id,
            PersonalProjectShare.expires_at > utc_now(),
            Project.archived_at.is_(None),
        )
        .exists(),
    )


async def get_unread_counts(
    session: AsyncSession,
    user_id: str,
    *,
    maintenance_mode: bool = False,
    maintenance_message: str | None = None,
) -> UnreadCountOut:
    """Считает непрочитанные объявления, доступные события и статус обслуживания."""
    announcements_unread = int(
        (
            await session.scalar(
                select(func.count(Announcement.id))
                .select_from(Announcement)
                .outerjoin(
                    AnnouncementRead,
                    and_(
                        AnnouncementRead.announcement_id == Announcement.id,
                        AnnouncementRead.user_id == user_id,
                    ),
                )
                .where(AnnouncementRead.user_id.is_(None))
            )
        )
        or 0
    )
    events_unread = int(
        (
            await session.scalar(
                select(func.count(UserNotification.id)).where(
                    UserNotification.user_id == user_id,
                    UserNotification.read_at.is_(None),
                    _accessible_events_clause(user_id),  # type: ignore[arg-type]
                )
            )
        )
        or 0
    )
    return UnreadCountOut(
        announcements_unread=announcements_unread,
        events_unread=events_unread,
        total_unread=announcements_unread + events_unread,
        maintenance_mode=maintenance_mode,
        maintenance_message=maintenance_message,
    )


async def list_notifications_feed(
    session: AsyncSession,
    user_id: str,
    *,
    kind: NotificationFeedKind = "all",
    unread_only: bool = False,
    limit: int = 20,
    offset: int = 0,
) -> NotificationFeedResponse:
    """Возвращает объединённую ленту объявлений и событий проектов с фильтрами."""
    items: list[NotificationFeedItemOut] = []

    if kind in ("all", "event"):
        event_filters = [
            UserNotification.user_id == user_id,
            _accessible_events_clause(user_id),
        ]
        if unread_only:
            event_filters.append(UserNotification.read_at.is_(None))
        event_rows = (
            await session.scalars(
                select(UserNotification).where(*event_filters)  # type: ignore[arg-type]
            )
        ).all()
        for ev in event_rows:
            items.append(
                NotificationFeedItemOut(
                    id=ev.id,
                    kind="event",
                    event_type=ev.event_type,
                    project_id=ev.project_id,
                    title=ev.title,
                    body=ev.body,
                    target_path=ev.target_path,
                    read=ev.read_at is not None,
                    read_at=ev.read_at,
                    created_at=ev.created_at,
                )
            )

    if kind in ("all", "announcement"):
        ann_stmt = select(Announcement, AnnouncementRead.user_id).outerjoin(
            AnnouncementRead,
            and_(
                AnnouncementRead.announcement_id == Announcement.id,
                AnnouncementRead.user_id == user_id,
            ),
        )
        if unread_only:
            ann_stmt = ann_stmt.where(AnnouncementRead.user_id.is_(None))
        for ann, reader_id in (await session.execute(ann_stmt)).all():
            items.append(
                NotificationFeedItemOut(
                    id=ann.id,
                    kind="announcement",
                    event_type=None,
                    project_id=None,
                    title=ann.title,
                    body=ann.text,
                    target_path=None,
                    read=reader_id is not None,
                    read_at=None,
                    created_at=ann.created_at,
                )
            )

    items.sort(key=lambda row: (row.created_at, row.id), reverse=True)
    total = len(items)
    page = items[offset : offset + limit]
    return NotificationFeedResponse(items=page, total=total, limit=limit, offset=offset)


async def mark_event_read(
    session_factory: async_sessionmaker[AsyncSession],
    user_id: str,
    event_id: str,
) -> None:
    """Отмечает событие прочитанным после проверки владельца и доступа к проекту."""
    async with begin_immediate(session_factory) as session:
        row = await session.scalar(
            select(UserNotification).where(
                UserNotification.id == event_id,
                UserNotification.user_id == user_id,
                _accessible_events_clause(user_id),  # type: ignore[arg-type]
            )
        )
        if row is None:
            raise AppError(code="NOT_FOUND", message="Уведомление не найдено", status_code=404)
        if row.read_at is None:
            row.read_at = utc_now()
            await session.flush()


async def mark_all_notifications_read(
    session_factory: async_sessionmaker[AsyncSession],
    user_id: str,
) -> MarkAllReadOut:
    """Отмечает все доступные объявления и события пользователя прочитанными."""
    async with begin_immediate(session_factory) as session:
        unread_ann_ids = list(
            (
                await session.scalars(
                    select(Announcement.id)
                    .select_from(Announcement)
                    .outerjoin(
                        AnnouncementRead,
                        and_(
                            AnnouncementRead.announcement_id == Announcement.id,
                            AnnouncementRead.user_id == user_id,
                        ),
                    )
                    .where(AnnouncementRead.user_id.is_(None))
                )
            ).all()
        )
        for ann_id in unread_ann_ids:
            session.add(AnnouncementRead(announcement_id=ann_id, user_id=user_id))

        res = await session.execute(
            update(UserNotification)
            .where(
                UserNotification.user_id == user_id,
                UserNotification.read_at.is_(None),
                _accessible_events_clause(user_id),  # type: ignore[arg-type]
            )
            .values(read_at=utc_now())
        )
        marked_events = int(res.rowcount or 0) if isinstance(res, CursorResult) else 0
        await session.flush()
        return MarkAllReadOut(
            marked_announcements=len(unread_ann_ids),
            marked_events=marked_events,
        )
