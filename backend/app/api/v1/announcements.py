"""Объявления, баннеры, персональная лента уведомлений и отметки прочтения."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, select

from app.api.deps import DbSessionDep, SessionFactoryDep
from app.api.v1.admin import AdminDep
from app.core.errors import COMMON_ERROR_RESPONSES, AppError
from app.core.maintenance import resolve_maintenance_state
from app.core.security import CurrentUserDep
from app.services.admin import write_audit_event
from app.services.notifications import (
    MarkAllReadOut,
    NotificationFeedKind,
    NotificationFeedResponse,
    UnreadCountOut,
    get_unread_counts,
    list_notifications_feed,
    mark_all_notifications_read,
    mark_event_read,
)
from app.storage.database import begin_immediate
from app.storage.models import Announcement, AnnouncementRead, EmailPreferences, utc_now

router = APIRouter(prefix="/api/v1", tags=["announcements"], responses=COMMON_ERROR_RESPONSES)


class AnnouncementCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=2000)
    is_banner: bool = False


class AnnouncementUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str | None = Field(default=None, min_length=1, max_length=100)
    text: str | None = Field(default=None, min_length=1, max_length=2000)
    is_banner: bool | None = None


class AnnouncementOut(AnnouncementCreate):
    id: str
    created_at: datetime
    updated_at: datetime | None = None
    read: bool


def _output(item: Announcement, read: bool) -> AnnouncementOut:
    return AnnouncementOut(
        id=item.id,
        title=item.title,
        text=item.text,
        is_banner=bool(item.is_banner),
        created_at=item.created_at,
        updated_at=item.updated_at,
        read=read,
    )


@router.get("/notifications")
async def list_notifications(
    user: CurrentUserDep, session: DbSessionDep, offset: Annotated[int, Query(ge=0)] = 0
) -> list[AnnouncementOut]:
    result = await session.execute(
        select(Announcement, AnnouncementRead.user_id)
        .outerjoin(
            AnnouncementRead,
            and_(
                AnnouncementRead.announcement_id == Announcement.id,
                AnnouncementRead.user_id == user.id,
            ),
        )
        .order_by(Announcement.created_at.desc(), Announcement.id.desc())
        .offset(offset)
        .limit(25)
    )
    return [_output(item, reader is not None) for item, reader in result]


# Статические пути /notifications/* регистрируются строго до /{announcement_id}/read.
class EmailSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    daily_events: bool = False
    weekly_digest: bool = False


@router.get("/notifications/email-settings")
async def get_email_settings(user: CurrentUserDep, session: DbSessionDep) -> EmailSettings:
    row = await session.get(EmailPreferences, user.id)
    if row is None:
        return EmailSettings()
    return EmailSettings(daily_events=row.daily_events, weekly_digest=row.weekly_digest)


@router.put("/notifications/email-settings")
async def put_email_settings(
    payload: EmailSettings, user: CurrentUserDep, factory: SessionFactoryDep
) -> EmailSettings:
    async with begin_immediate(factory) as session:
        row = await session.get(EmailPreferences, user.id)
        if row is None:
            row = EmailPreferences(user_id=user.id)
            session.add(row)
        row.daily_events = payload.daily_events
        row.weekly_digest = payload.weekly_digest
    return payload


@router.get("/notifications/banner")
async def get_active_banner(
    user: CurrentUserDep,
    session: DbSessionDep,
) -> AnnouncementOut | None:
    """Возвращает последний непрочитанный баннер (is_banner=True) или null."""
    row = (
        await session.execute(
            select(Announcement)
            .outerjoin(
                AnnouncementRead,
                and_(
                    AnnouncementRead.announcement_id == Announcement.id,
                    AnnouncementRead.user_id == user.id,
                ),
            )
            .where(Announcement.is_banner.is_(True), AnnouncementRead.user_id.is_(None))
            .order_by(Announcement.created_at.desc(), Announcement.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    return _output(row, False) if row is not None else None


@router.get("/notifications/unread-count")
async def get_notifications_unread_count(
    request: Request,
    user: CurrentUserDep,
    session: DbSessionDep,
) -> UnreadCountOut:
    """Возвращает счётчики непрочитанных уведомлений и состояние режима обслуживания."""
    maintenance_mode, maintenance_message = resolve_maintenance_state(request.app.state)
    return await get_unread_counts(
        session,
        user.id,
        maintenance_mode=maintenance_mode,
        maintenance_message=maintenance_message,
    )


@router.get("/notifications/feed")
async def get_notifications_feed(
    user: CurrentUserDep,
    session: DbSessionDep,
    kind: Annotated[NotificationFeedKind, Query()] = "all",
    unread_only: Annotated[bool, Query()] = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> NotificationFeedResponse:
    """Возвращает объединённую ленту объявлений и событий с фильтрами и пагинацией."""
    return await list_notifications_feed(
        session,
        user.id,
        kind=kind,
        unread_only=unread_only,
        limit=limit,
        offset=offset,
    )


@router.put("/notifications/events/{event_id}/read", status_code=status.HTTP_204_NO_CONTENT)
async def mark_notification_event_read(
    event_id: str,
    user: CurrentUserDep,
    factory: SessionFactoryDep,
) -> Response:
    """Отмечает персональное событие проекта прочитанным после проверки доступа."""
    await mark_event_read(factory, user.id, event_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/notifications/read-all")
async def mark_all_read(
    user: CurrentUserDep,
    factory: SessionFactoryDep,
) -> MarkAllReadOut:
    """Отмечает все доступные объявления и события пользователя прочитанными."""
    return await mark_all_notifications_read(factory, user.id)


@router.put("/notifications/{announcement_id}/read", status_code=status.HTTP_204_NO_CONTENT)
async def mark_notification_read(
    announcement_id: str, user: CurrentUserDep, factory: SessionFactoryDep
) -> Response:
    async with begin_immediate(factory) as session:
        if await session.get(Announcement, announcement_id) is None:
            raise AppError("NOT_FOUND", "Объявление не найдено", 404)
        if await session.get(AnnouncementRead, (announcement_id, user.id)) is None:
            session.add(AnnouncementRead(announcement_id=announcement_id, user_id=user.id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/admin/announcements")
async def admin_list_announcements(
    _admin: AdminDep,
    session: DbSessionDep,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[AnnouncementOut]:
    """Возвращает список объявлений и баннеров для админ-панели."""
    items = (
        await session.scalars(
            select(Announcement)
            .order_by(Announcement.created_at.desc(), Announcement.id.desc())
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return [_output(item, False) for item in items]


@router.post("/admin/announcements", status_code=status.HTTP_201_CREATED)
async def publish_announcement(
    payload: AnnouncementCreate, admin: AdminDep, factory: SessionFactoryDep
) -> AnnouncementOut:
    async with begin_immediate(factory) as session:
        item = Announcement(
            title=payload.title,
            text=payload.text,
            is_banner=payload.is_banner,
        )
        session.add(item)
        await session.flush()
        write_audit_event(
            session,
            actor_id=admin.id,
            action="announcement_create",
            target_type="announcement",
            target_id=item.id,
            details={"is_banner": item.is_banner},
        )
        return _output(item, False)


@router.patch("/admin/announcements/{announcement_id}")
async def update_announcement(
    announcement_id: str,
    payload: AnnouncementUpdate,
    admin: AdminDep,
    factory: SessionFactoryDep,
) -> AnnouncementOut:
    """Обновляет заголовок, текст или флаг баннера объявления."""
    async with begin_immediate(factory) as session:
        item = await session.get(Announcement, announcement_id)
        if item is None:
            raise AppError("NOT_FOUND", "Объявление не найдено", 404)
        fields = payload.model_fields_set
        if "title" in fields and payload.title is not None:
            item.title = payload.title
        if "text" in fields and payload.text is not None:
            item.text = payload.text
        if "is_banner" in fields and payload.is_banner is not None:
            item.is_banner = payload.is_banner
        item.updated_at = utc_now()
        write_audit_event(
            session,
            actor_id=admin.id,
            action="announcement_update",
            target_type="announcement",
            target_id=item.id,
            details={"is_banner": item.is_banner},
        )
        await session.flush()
        return _output(item, False)


@router.delete("/admin/announcements/{announcement_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_announcement(
    announcement_id: str,
    admin: AdminDep,
    factory: SessionFactoryDep,
) -> Response:
    """Удаляет объявление или баннер и фиксирует событие аудита."""
    async with begin_immediate(factory) as session:
        item = await session.get(Announcement, announcement_id)
        if item is None:
            raise AppError("NOT_FOUND", "Объявление не найдено", 404)
        await session.delete(item)
        write_audit_event(
            session,
            actor_id=admin.id,
            action="announcement_delete",
            target_type="announcement",
            target_id=announcement_id,
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
