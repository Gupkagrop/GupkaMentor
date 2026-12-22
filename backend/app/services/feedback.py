"""Сервис оценок ответов ИИ (up/down) и пользовательских отчётов обратной связи."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import datetime
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import AppError
from app.storage.database import begin_immediate
from app.storage.models import (
    AgentRun,
    AiFeedback,
    ChatMessage,
    ChatThread,
    Dialog,
    Message,
    ProjectMember,
    UserFeedback,
    utc_now,
)

AiFeedbackSource = Literal["trainer", "chat"]
AiFeedbackRating = Literal["up", "down"]
UserFeedbackKind = Literal["bug", "idea", "ux"]

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")


class AiFeedbackUpsertRequest(BaseModel):
    """Запрос постановки или обновления оценки собственного ответа ассистента."""

    model_config = ConfigDict(extra="forbid")

    source: AiFeedbackSource
    message_id: str = Field(min_length=1, max_length=36)
    rating: AiFeedbackRating
    reason: str | None = Field(default=None, max_length=64)
    comment: str | None = Field(default=None, max_length=1000)

    @field_validator("message_id", "reason", "comment", mode="before")
    @classmethod
    def strip_strings(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value


class AiFeedbackOut(BaseModel):
    """Подтверждённая оценка ответа ассистента."""

    source: AiFeedbackSource
    message_id: str
    rating: AiFeedbackRating
    reason: str | None = None
    comment: str | None = None
    provider: str | None = None
    model_id: str | None = None
    updated_at: datetime


class UserFeedbackCreateRequest(BaseModel):
    """Обращение пользователя: ошибка, идея или замечание по UX."""

    model_config = ConfigDict(extra="forbid")

    kind: UserFeedbackKind
    message: str = Field(min_length=3, max_length=2000)
    route: str | None = Field(default=None, max_length=500)
    app_version: str | None = Field(default=None, max_length=64)
    viewport: str | None = Field(default=None, max_length=32)

    @field_validator("message")
    @classmethod
    def clean_message(cls, value: str) -> str:
        cleaned = _CONTROL_CHARS_RE.sub(" ", value).strip()
        if len(cleaned) < 3:
            raise ValueError("Сообщение должно содержать минимум 3 символа")
        return cleaned


class UserFeedbackReportOut(BaseModel):
    """Зарегистрированное обращение пользователя."""

    id: str
    kind: UserFeedbackKind
    status: str
    route: str | None = None
    created_at: datetime


def sanitize_feedback_route(raw_route: str | None) -> str | None:
    """Очищает маршрут от query/fragment (чтобы не принимать ключи и токены из URL)."""
    if not raw_route or not isinstance(raw_route, str):
        return None
    cleaned = _CONTROL_CHARS_RE.sub("", raw_route).strip()
    if not cleaned:
        return None
    try:
        parsed = urlsplit(cleaned)
    except ValueError:
        return None
    if parsed.scheme or parsed.netloc:
        return None
    path_only = parsed.path.strip()
    if not path_only.startswith("/") or path_only.startswith("//"):
        return None
    return path_only[:200]


async def _resolve_accessible_assistant_meta(
    session: AsyncSession,
    user_id: str,
    source: AiFeedbackSource,
    message_id: str,
) -> tuple[str | None, str | None, str | None]:
    """Проверяет доступ к ответу ассистента и возвращает (project_id, provider, model_id)."""
    if source == "trainer":
        row = (
            await session.execute(
                select(Message, Dialog.project_id)
                .join(Dialog, Dialog.id == Message.dialog_id)
                .join(ProjectMember, ProjectMember.project_id == Dialog.project_id)
                .where(
                    Message.id == message_id,
                    Message.role == "assistant",
                    ProjectMember.user_id == user_id,
                )
            )
        ).first()
        if row is None:
            raise AppError(
                code="NOT_FOUND", message="Сообщение ассистента не найдено", status_code=404
            )
        msg, project_id = row
        meta = msg.meta_json if isinstance(msg.meta_json, dict) else {}
        turn_id = meta.get("turn_id")
        provider: str | None = None
        model_id: str | None = None
        if isinstance(turn_id, str) and turn_id.strip():
            run = await session.get(AgentRun, turn_id.strip())
            if run is not None:
                provider = run.provider
                model_id = run.model_id
        return str(project_id), provider, model_id

    chat_row = await session.scalar(
        select(ChatMessage)
        .join(ChatThread, ChatThread.id == ChatMessage.thread_id)
        .where(
            ChatMessage.id == message_id,
            ChatMessage.role == "assistant",
            ChatThread.user_id == user_id,
        )
    )
    if chat_row is None:
        raise AppError(code="NOT_FOUND", message="Сообщение ассистента не найдено", status_code=404)
    return None, None, chat_row.model_id


async def upsert_ai_feedback(
    session_factory: async_sessionmaker[AsyncSession],
    user_id: str,
    payload: AiFeedbackUpsertRequest,
) -> AiFeedbackOut:
    """Создаёт или обновляет оценку (up/down) собственного доступного ответа ассистента."""
    async with begin_immediate(session_factory) as session:
        project_id, provider, model_id = await _resolve_accessible_assistant_meta(
            session, user_id, payload.source, payload.message_id
        )
        now = utc_now()
        existing = await session.scalar(
            select(AiFeedback).where(
                AiFeedback.user_id == user_id,
                AiFeedback.source == payload.source,
                AiFeedback.message_id == payload.message_id,
            )
        )
        if existing is None:
            existing = AiFeedback(
                user_id=user_id,
                source=payload.source,
                message_id=payload.message_id,
                project_id=project_id,
                rating=payload.rating,
                reason=payload.reason,
                comment=payload.comment,
                provider=provider,
                model_id=model_id,
                created_at=now,
                updated_at=now,
            )
            session.add(existing)
        else:
            existing.rating = payload.rating
            existing.reason = payload.reason
            existing.comment = payload.comment
            existing.provider = provider or existing.provider
            existing.model_id = model_id or existing.model_id
            existing.updated_at = now
        await session.flush()
        return AiFeedbackOut(
            source=payload.source,
            message_id=existing.message_id,
            rating=payload.rating,
            reason=existing.reason,
            comment=existing.comment,
            provider=existing.provider,
            model_id=existing.model_id,
            updated_at=existing.updated_at,
        )


async def delete_ai_feedback(
    session_factory: async_sessionmaker[AsyncSession],
    user_id: str,
    source: AiFeedbackSource,
    message_id: str,
) -> None:
    """Снимает пользовательскую оценку после проверки доступа к сообщению."""
    async with begin_immediate(session_factory) as session:
        await _resolve_accessible_assistant_meta(session, user_id, source, message_id)
        existing = await session.scalar(
            select(AiFeedback).where(
                AiFeedback.user_id == user_id,
                AiFeedback.source == source,
                AiFeedback.message_id == message_id,
            )
        )
        if existing is not None:
            await session.delete(existing)
            await session.flush()


async def load_user_ai_ratings(
    session: AsyncSession,
    user_id: str,
    source: AiFeedbackSource,
    message_ids: Sequence[str],
) -> dict[str, AiFeedbackRating]:
    """Пакетно загружает my_rating для списка сообщений ассистента."""
    if not message_ids:
        return {}
    rows = (
        await session.execute(
            select(AiFeedback.message_id, AiFeedback.rating).where(
                AiFeedback.user_id == user_id,
                AiFeedback.source == source,
                AiFeedback.message_id.in_(message_ids),
            )
        )
    ).all()
    result: dict[str, AiFeedbackRating] = {}
    for msg_id, raw_rating in rows:
        if raw_rating in ("up", "down"):
            result[str(msg_id)] = raw_rating  # type: ignore[assignment]
    return result


async def create_user_feedback_report(
    session_factory: async_sessionmaker[AsyncSession],
    user_id: str,
    payload: UserFeedbackCreateRequest,
) -> UserFeedbackReportOut:
    """Сохраняет обращение пользователя (очищая route от query и fragment)."""
    clean_route = sanitize_feedback_route(payload.route)
    clean_version = (
        _CONTROL_CHARS_RE.sub("", payload.app_version).strip()[:64] or None
        if payload.app_version
        else None
    )
    clean_viewport = (
        _CONTROL_CHARS_RE.sub("", payload.viewport).strip()[:32] or None
        if payload.viewport
        else None
    )
    async with begin_immediate(session_factory) as session:
        row = UserFeedback(
            user_id=user_id,
            kind=payload.kind,
            message=payload.message,
            route=clean_route,
            app_version=clean_version,
            viewport=clean_viewport,
            status="new",
            created_at=utc_now(),
        )
        session.add(row)
        await session.flush()
        return UserFeedbackReportOut(
            id=row.id,
            kind=payload.kind,
            status=row.status,
            route=row.route,
            created_at=row.created_at,
        )
