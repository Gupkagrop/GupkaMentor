"""Добровольные письма о проектной активности без текста приватных данных."""

import asyncio
import hashlib
from datetime import datetime, timedelta
from typing import Literal

import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.storage.models import (
    BacklogItem,
    EmailPreferences,
    Project,
    ProjectEvent,
    ProjectMember,
    User,
    UserNotification,
    utc_now,
)


async def activity_count(
    session: AsyncSession, user_id: str, since: datetime, kind: Literal["daily", "weekly"]
) -> tuple[int, int]:
    memberships = select(ProjectMember.project_id).where(ProjectMember.user_id == user_id)
    if kind == "daily":
        activity = await session.scalar(
            select(func.count(UserNotification.id)).where(
                UserNotification.user_id == user_id,
                UserNotification.read_at.is_(None),
                UserNotification.created_at >= since,
                or_(
                    UserNotification.project_id.is_(None),
                    UserNotification.project_id.in_(memberships),
                ),
            )
        )
    else:
        activity = await session.scalar(
            select(func.count(ProjectEvent.id))
            .join(Project, Project.id == ProjectEvent.project_id)
            .where(
                Project.id.in_(memberships),
                Project.archived_at.is_(None),
                ProjectEvent.created_at >= since,
            )
        )
    tasks = await session.scalar(
        select(func.count(BacklogItem.id))
        .join(Project, Project.id == BacklogItem.project_id)
        .where(
            Project.id.in_(memberships),
            Project.archived_at.is_(None),
            BacklogItem.assignee_user_id == user_id,
            BacklogItem.status != "done",
        )
    )
    return int(activity or 0), int(tasks or 0)


async def send_digest(
    settings: Settings, email: str, user_id: str, kind: str, count: int, tasks: int, period: str
) -> None:
    if not settings.resend_api_key or not settings.resend_from_email:
        raise RuntimeError("Resend не настроен")
    link = settings.cors_origin_list[0].rstrip("/")
    subject = "События GupkaMentor" if kind == "daily" else "Неделя в GupkaMentor"
    label = "непрочитанных событий" if kind == "daily" else "изменений в проектах"
    body = (
        f"За период: {count} {label}. Открытых задач: {tasks}.\n\n"
        f"Откройте уведомления: {link}/notifications\n"
        f"Изменить настройки писем можно на странице уведомлений: {link}/notifications"
    )
    key = hashlib.sha256(f"{user_id}:{kind}:{period}".encode()).hexdigest()
    async with httpx.AsyncClient(timeout=10, trust_env=False) as client:
        response = await client.post(
            "https://api.resend.com/emails",
            headers={
                "Authorization": "Bearer " + settings.resend_api_key.get_secret_value(),
                "Idempotency-Key": "gupkamentor/" + key,
            },
            json={
                "from": settings.resend_from_email,
                "to": [email],
                "subject": subject,
                "text": body,
            },
        )
        response.raise_for_status()


async def process_digests(
    session: AsyncSession, settings: Settings, now: datetime | None = None
) -> tuple[int, int]:
    now = now or utc_now()
    records = (
        await session.execute(
            select(EmailPreferences, User)
            .join(User)
            .where(
                User.email_verified_at.is_not(None),
                or_(User.banned_until.is_(None), User.banned_until <= now),
                or_(
                    EmailPreferences.daily_events.is_(True),
                    EmailPreferences.weekly_digest.is_(True),
                ),
            )
        )
    ).all()
    sent = failed = 0
    for pref, user in records:
        kinds: list[Literal["daily", "weekly"]] = []
        if pref.daily_events and (
            pref.daily_sent_at is None or now - pref.daily_sent_at >= timedelta(hours=23)
        ):
            kinds.append("daily")
        if (
            pref.weekly_digest
            and (
                now.weekday() == 0
                or (
                    pref.weekly_sent_at is not None
                    and now - pref.weekly_sent_at >= timedelta(days=7)
                )
            )
            and (pref.weekly_sent_at is None or now - pref.weekly_sent_at >= timedelta(days=6))
        ):
            kinds.append("weekly")
        for kind in kinds:
            previous = pref.daily_sent_at if kind == "daily" else pref.weekly_sent_at
            since = previous or now - timedelta(days=1 if kind == "daily" else 7)
            count, tasks = await activity_count(session, user.id, since, kind)
            if kind == "daily" and not count or kind == "weekly" and not (count or tasks):
                continue
            period = (
                now.date().isoformat()
                if kind == "daily"
                else f"{now.isocalendar().year}-{now.isocalendar().week}"
            )
            try:
                for attempt in range(3):
                    try:
                        await send_digest(settings, user.email, user.id, kind, count, tasks, period)
                        break
                    except httpx.HTTPError as error:
                        if attempt == 2 or (
                            isinstance(error, httpx.HTTPStatusError)
                            and error.response.status_code < 500
                            and error.response.status_code != 429
                        ):
                            raise
                        await asyncio.sleep(2**attempt)
            except (httpx.HTTPError, RuntimeError):
                failed += 1
                await asyncio.sleep(0.6)
                continue
            if kind == "daily":
                pref.daily_sent_at = now
            else:
                pref.weekly_sent_at = now
            await session.commit()
            sent += 1
            await asyncio.sleep(0.6)
    return sent, failed
