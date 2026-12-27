"""Долговременная память проекта (project_memory) и компакция старых ходов диалога."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import AppError
from app.core.pii import redact_pii
from app.services.membership import get_accessible_project, require_active_project
from app.storage.database import begin_immediate
from app.storage.models import AiDraft, Artifact, Dialog, Message, ProjectMemory, utc_now

__all__ = [
    "MAX_MEMORY_CONTENT_CHARS",
    "MAX_MEMORY_ENTRIES_PER_PROJECT",
    "MemoryKind",
    "ProjectMemoryCreate",
    "ProjectMemoryOut",
    "compact_older_history",
    "create_project_memory",
    "delete_project_memory",
    "list_project_memory",
    "load_project_memory_context",
]

MemoryKind = Literal["decision", "constraint", "fact", "preference", "summary"]
MAX_MEMORY_ENTRIES_PER_PROJECT = 50
MAX_MEMORY_CONTENT_CHARS = 1000


class ProjectMemoryCreate(BaseModel):
    """Запрос создания записи долговременной памяти проекта."""

    kind: MemoryKind = "fact"
    content: str = Field(min_length=3, max_length=MAX_MEMORY_CONTENT_CHARS)
    source_mode: str | None = Field(default=None, max_length=50)
    source_message_id: str | None = Field(default=None, max_length=36)


class ProjectMemoryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: MemoryKind
    content: str = Field(min_length=3, max_length=MAX_MEMORY_CONTENT_CHARS)
    expected_updated_at: datetime


class ProjectMemoryOut(BaseModel):
    """Публичное представление записи долговременной памяти проекта."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    kind: MemoryKind
    content: str
    source_mode: str | None = None
    source_message_id: str | None = None
    created_by: str | None = None
    created_at: datetime
    updated_at: datetime


async def list_project_memory(
    session: AsyncSession,
    project_id: str,
    owner_id: str,
) -> list[ProjectMemoryOut]:
    """Возвращает записи памяти проекта (сначала свежие)."""
    await get_accessible_project(session, project_id, owner_id)
    rows = (
        await session.scalars(
            select(ProjectMemory)
            .where(ProjectMemory.project_id == project_id)
            .order_by(ProjectMemory.updated_at.desc(), ProjectMemory.id.desc())
        )
    ).all()
    return [ProjectMemoryOut.model_validate(row) for row in rows]


async def create_project_memory(
    session_factory: async_sessionmaker[AsyncSession],
    project_id: str,
    owner_id: str,
    payload: ProjectMemoryCreate,
) -> ProjectMemoryOut:
    """Добавляет запись в память проекта с проверкой квоты и принадлежности source_message_id."""
    cleaned_content = payload.content.strip()
    if len(cleaned_content) < 3:
        raise AppError(
            code="VALIDATION_ERROR",
            message="Текст записи памяти должен содержать минимум 3 символа",
            status_code=422,
        )

    async with begin_immediate(session_factory) as session:
        await require_active_project(session, project_id, owner_id)
        count = int(
            (
                await session.scalar(
                    select(func.count(ProjectMemory.id)).where(
                        ProjectMemory.project_id == project_id
                    )
                )
            )
            or 0
        )
        if count >= MAX_MEMORY_ENTRIES_PER_PROJECT:
            raise AppError(
                code="QUOTA_EXCEEDED",
                message="Превышен лимит записей памяти проекта",
                status_code=409,
                details={"resource": "project_memory", "limit": MAX_MEMORY_ENTRIES_PER_PROJECT},
            )

        resolved_source_msg_id: str | None = None
        if payload.source_message_id:
            msg_row = await session.scalar(
                select(Message)
                .join(Dialog, Dialog.id == Message.dialog_id)
                .where(
                    Message.id == payload.source_message_id,
                    Dialog.project_id == project_id,
                )
            )
            if msg_row is None:
                raise AppError(
                    code="NOT_FOUND",
                    message="Исходное сообщение не найдено",
                    status_code=404,
                )
            resolved_source_msg_id = msg_row.id

        now = utc_now()
        entry = ProjectMemory(
            project_id=project_id,
            kind=payload.kind,
            content=cleaned_content,
            source_mode=payload.source_mode.strip() if payload.source_mode else None,
            source_message_id=resolved_source_msg_id,
            created_by=owner_id,
            created_at=now,
            updated_at=now,
        )
        session.add(entry)
        await session.flush()

    return ProjectMemoryOut.model_validate(entry)


async def update_project_memory(
    session_factory: async_sessionmaker[AsyncSession],
    project_id: str,
    owner_id: str,
    memory_id: str,
    payload: ProjectMemoryUpdate,
) -> ProjectMemoryOut:
    async with begin_immediate(session_factory) as session:
        await require_active_project(session, project_id, owner_id)
        entry = await session.get(ProjectMemory, memory_id)
        if entry is None or entry.project_id != project_id:
            raise AppError("NOT_FOUND", "Запись не найдена", 404)
        if entry.updated_at != payload.expected_updated_at:
            raise AppError(
                "VERSION_CONFLICT",
                "Запись уже изменилась. Скопируйте правку и обновите список.",
                409,
            )
        entry.content = payload.content
        entry.kind = payload.kind
        entry.updated_at = utc_now()
        await session.flush()
        return ProjectMemoryOut.model_validate(entry)


async def delete_project_memory(
    session_factory: async_sessionmaker[AsyncSession],
    project_id: str,
    owner_id: str,
    memory_id: str,
) -> None:
    """Удаляет запись долговременной памяти проекта."""
    async with begin_immediate(session_factory) as session:
        await require_active_project(session, project_id, owner_id)
        entry = await session.scalar(
            select(ProjectMemory).where(
                ProjectMemory.id == memory_id,
                ProjectMemory.project_id == project_id,
            )
        )
        if entry is None:
            raise AppError(
                code="NOT_FOUND",
                message="Запись памяти проекта не найдена",
                status_code=404,
            )
        await session.delete(entry)


def project_review_context(artifacts: Sequence[Artifact]) -> list[dict[str, str]]:
    """Срез сохранённых данных с явной версией. Не передаём служебные поля и контакты."""
    fields = {
        "research_plan": ("target_audience", "hypotheses"),
        "research_analysis": ("summary", "findings"),
        "story_map": ("roles",),
        "smarter": ("specific", "measurable", "achievable", "relevant", "time_bound"),
        "canvas": ("problem", "customer_segments", "solution"),
    }
    result = []
    for art in artifacts:
        if art.current_version < 1 or art.module_type not in fields:
            continue
        parts = [
            key + "=" + redact_pii(json.dumps(art.data_json[key], ensure_ascii=False))[:480]
            for key in fields[art.module_type]
            if art.data_json.get(key)
        ]
        if parts:
            result.append(
                {
                    "kind": "summary",
                    "source_mode": art.module_type,
                    "content": f"v{art.current_version} " + " ".join(parts)[:1050],
                }
            )
    return result


async def recent_decisions(session: AsyncSession, project_id: str) -> list[tuple[str, str, str]]:
    drafts = await session.execute(
        select(AiDraft.status, AiDraft.artifact_type, AiDraft.summary)
        .where(AiDraft.project_id == project_id, AiDraft.status.in_(("applied", "dismissed")))
        .order_by(AiDraft.created_at.desc(), AiDraft.id.desc())
        .limit(4)
    )
    items: list[tuple[str, str, str]] = []
    for status, module, summary in drafts:
        label = "Применено ранее" if status == "applied" else "Отклонено, не считать фактом"
        items.append(("summary", f"{label} ({module}): {summary[:180]}", module))
    versions = await session.execute(
        select(Artifact.module_type, Artifact.current_version)
        .where(Artifact.project_id == project_id, Artifact.current_version > 0)
        .order_by(Artifact.updated_at.desc())
        .limit(6)
    )
    state = ", ".join(f"{module} v{version}" for module, version in versions)
    if state:
        items.insert(0, ("summary", "Последние сохранённые разделы: " + state, "overview"))
    return items


async def load_project_memory_context(
    session: AsyncSession,
    project_id: str,
    *,
    limit: int = 12,
    max_total_chars: int = 2400,
) -> list[dict[str, str]]:
    """Загружает компактный срез памяти проекта для контекста хода без ПДн."""
    rows = (
        await session.execute(
            select(ProjectMemory.kind, ProjectMemory.content, ProjectMemory.source_mode)
            .where(ProjectMemory.project_id == project_id)
            .order_by(ProjectMemory.updated_at.desc(), ProjectMemory.id.desc())
            .limit(limit)
        )
    ).all()

    items: list[dict[str, str]] = []
    used_chars = 0
    sources = [(r[0], r[1], r[2]) for r in rows]
    if len(sources) < limit:
        sources.extend(await recent_decisions(session, project_id))
    for kind, content, source_mode in sources[:limit]:
        snippet = redact_pii(" ".join(str(content or "").split()))
        if not snippet:
            continue
        remaining = max_total_chars - used_chars
        if remaining <= 32:
            break
        if len(snippet) > remaining:
            snippet = f"{snippet[: remaining - 1].rstrip()}…"
        entry: dict[str, str] = {"kind": str(kind), "content": snippet}
        if isinstance(source_mode, str) and source_mode.strip():
            entry["source_mode"] = source_mode.strip()
        items.append(entry)
        used_chars += len(snippet)
    return items


def compact_older_history(
    older_pairs: Sequence[tuple[Any, ...]],
    *,
    max_chars: int = 1800,
) -> str | None:
    """Детерминированно сжимает более ранние пары сообщений диалога в краткую сводку."""
    if not older_pairs:
        return None
    lines: list[str] = []
    used_chars = 0
    # older_pairs приходит в хронологическом порядке (от старых к более свежим).
    for pair in older_pairs:
        user_content = redact_pii(" ".join(str(pair[0] or "").split()))
        user_mode = str(pair[1] or "general")
        assistant_content = redact_pii(" ".join(str(pair[2] or "").split()))
        if len(user_content) > 120:
            user_content = f"{user_content[:119].rstrip()}…"
        if len(assistant_content) > 160:
            assistant_content = f"{assistant_content[:159].rstrip()}…"
        if not user_content and not assistant_content:
            continue
        line = f"[{user_mode}] Команда: {user_content} → Тренер: {assistant_content}"
        extra = len(line) + (1 if lines else 0)
        if used_chars + extra > max_chars:
            if not lines:
                lines.append(f"{line[: max_chars - 1].rstrip()}…")
            break
        lines.append(line)
        used_chars += extra
    return "\n".join(lines) if lines else None
