"""Долговременная память проекта (project_memory) и компакция старых ходов диалога."""

from __future__ import annotations

import json
from collections import OrderedDict
from collections.abc import Sequence
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import AppError
from app.core.pii import redact_pii
from app.schemas.project import ARTIFACT_REVIEW_CHAIN, ArtifactSnapshot, compute_review_trigger_map
from app.services.membership import get_accessible_project, require_active_project
from app.storage.database import begin_immediate
from app.storage.models import (
    AiDraft,
    Artifact,
    Dialog,
    MentorDecisionEvent,
    Message,
    ProjectMemory,
    Sprint,
    utc_now,
)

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
    reason: str = Field(default="", max_length=1000)


class ProjectMemoryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: MemoryKind
    content: str = Field(min_length=3, max_length=MAX_MEMORY_CONTENT_CHARS)
    expected_updated_at: datetime
    reason: str = Field(default="", max_length=1000)


class DecisionEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    memory_id: str
    author_id: str | None
    action: str
    kind: str
    content: str
    reason: str
    created_at: datetime


async def list_decision_events(
    session: AsyncSession, project_id: str, user_id: str
) -> list[DecisionEventOut]:
    await get_accessible_project(session, project_id, user_id)
    rows = (
        await session.scalars(
            select(MentorDecisionEvent)
            .where(MentorDecisionEvent.project_id == project_id)
            .order_by(MentorDecisionEvent.created_at.desc(), MentorDecisionEvent.id.desc())
            .limit(100)
        )
    ).all()
    return [DecisionEventOut.model_validate(row) for row in rows]


def record_decision_event(
    session: AsyncSession, entry: ProjectMemory, user_id: str, action: str, reason: str = ""
) -> None:
    session.add(
        MentorDecisionEvent(
            project_id=entry.project_id,
            memory_id=entry.id,
            author_id=user_id,
            action=action,
            kind=entry.kind,
            content=entry.content,
            reason=reason.strip(),
        )
    )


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
        if entry.kind == "decision":
            record_decision_event(session, entry, owner_id, "created", payload.reason)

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
        was_decision = entry.kind == "decision"
        entry.content = payload.content
        entry.kind = payload.kind
        entry.updated_at = utc_now()
        if was_decision or entry.kind == "decision":
            record_decision_event(session, entry, owner_id, "updated", payload.reason)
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
        if entry.kind == "decision":
            record_decision_event(session, entry, owner_id, "deleted")
        await session.delete(entry)


def project_review_context(artifacts: Sequence[Artifact]) -> list[dict[str, str]]:
    """Срез сохранённых данных с явной версией. Не передаём служебные поля и контакты."""
    fields = {
        "ikr": ("level_1_self_service", "level_2_no_system", "level_3_no_need"),
        "research_plan": ("target_audience", "hypotheses"),
        "research_analysis": ("summary", "findings", "hypothesis_verdicts"),
        "story_map": ("roles",),
        "smarter": ("specific", "measurable", "achievable", "relevant", "time_bound"),
        "canvas": ("problem", "customer_segments", "solution"),
    }
    result = []
    order = ("ikr", "research_plan", "research_analysis", "smarter", "canvas", "story_map")
    for art in sorted(
        artifacts,
        key=lambda item: order.index(item.module_type) if item.module_type in order else len(order),
    ):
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
                    "content": f"v{art.current_version} " + " ".join(parts)[:290],
                }
            )
    return result


def bounded_project_review_context(
    artifacts: Sequence[Artifact], *, max_total_chars: int = 1800
) -> list[dict[str, str]]:
    """Ограничивает срез разделов для каждого хода наставника."""
    result: list[dict[str, str]] = []
    remaining = max_total_chars
    for entry in project_review_context(artifacts):
        if remaining <= 32:
            break
        content = entry["content"]
        if len(content) > remaining:
            content = content[: remaining - 1].rstrip() + "…"
        result.append({**entry, "content": content})
        remaining -= len(content)
    return result


def project_stage_context(artifacts: Sequence[Artifact]) -> dict[str, str]:
    """Рассчитывает актуальную сводку без дополнительного обращения к модели."""
    snapshots = [
        ArtifactSnapshot(
            module_type=artifact.module_type,
            status=artifact.status,
            version=artifact.current_version,
            updated_at=artifact.updated_at,
        )
        for artifact in artifacts
    ]
    triggers = compute_review_trigger_map(snapshots)
    by_name = {artifact.module_type: artifact for artifact in artifacts}
    states = []
    current = None
    for name in ARTIFACT_REVIEW_CHAIN:
        artifact = by_name.get(name)
        status = artifact.status if artifact is not None else "not_started"
        version = artifact.current_version if artifact is not None else 0
        trigger = triggers.get(name)
        reason = f", проверить после изменения {trigger}" if trigger else ""
        states.append(f"{name}: {status}, v{version}{reason}")
        if current is None and status != "done":
            current = name
    return {
        "kind": "summary",
        "source_mode": "project_stage",
        "content": "Статусы сохранённых этапов: "
        + "; ".join(states)
        + ". Первый незавершённый этап: "
        + (current or "нет"),
    }


_ARTIFACT_CONTEXT_CACHE: OrderedDict[
    tuple[tuple[str, str, str, int, datetime], ...], tuple[dict[str, str], ...]
] = OrderedDict()


def project_artifact_context(artifacts: Sequence[Artifact]) -> list[dict[str, str]]:
    """Переиспользует сводку только для того же набора версий и статусов."""
    key = tuple(
        sorted(
            (item.id, item.module_type, item.status, item.current_version, item.updated_at)
            for item in artifacts
        )
    )
    cached = _ARTIFACT_CONTEXT_CACHE.get(key)
    if cached is None:
        cached = (project_stage_context(artifacts), *bounded_project_review_context(artifacts))
        _ARTIFACT_CONTEXT_CACHE[key] = cached
        if len(_ARTIFACT_CONTEXT_CACHE) > 128:
            _ARTIFACT_CONTEXT_CACHE.popitem(last=False)
    else:
        _ARTIFACT_CONTEXT_CACHE.move_to_end(key)
    return [entry.copy() for entry in cached]


async def recent_decisions(session: AsyncSession, project_id: str) -> list[tuple[str, str, str]]:
    events = await session.execute(
        select(MentorDecisionEvent.action, MentorDecisionEvent.content, MentorDecisionEvent.reason)
        .where(MentorDecisionEvent.project_id == project_id)
        .order_by(MentorDecisionEvent.created_at.desc(), MentorDecisionEvent.id.desc())
        .limit(4)
    )
    labels = {"created": "Принято", "updated": "Изменено", "deleted": "Удалено, не считать фактом"}
    items = [
        (
            "decision",
            f"{labels.get(action, action)}: {content[:180]}. Причина: {reason[:180]}",
            "decision_history",
        )
        for action, content, reason in events
    ]
    drafts = await session.execute(
        select(AiDraft.status, AiDraft.artifact_type, AiDraft.summary)
        .where(AiDraft.project_id == project_id, AiDraft.status.in_(("applied", "dismissed")))
        .order_by(AiDraft.created_at.desc(), AiDraft.id.desc())
        .limit(4)
    )
    draft_items = []
    for status, module, summary in drafts:
        label = "Применено ранее" if status == "applied" else "Отклонено, не считать фактом"
        draft_items.append(("summary", f"{label} ({module}): {summary[:180]}", module))
    combined = []
    for index in range(max(len(items), len(draft_items))):
        if index < len(items):
            combined.append(items[index])
        if index < len(draft_items):
            combined.append(draft_items[index])
    versions = await session.execute(
        select(Artifact.module_type, Artifact.current_version)
        .where(Artifact.project_id == project_id, Artifact.current_version > 0)
        .order_by(Artifact.updated_at.desc())
        .limit(6)
    )
    state = ", ".join(f"{module} v{version}" for module, version in versions)
    if state:
        combined.append(("summary", "Последние сохранённые разделы: " + state, "overview"))
    active_sprint = await session.scalar(
        select(Sprint).where(Sprint.project_id == project_id, Sprint.status == "active").limit(1)
    )
    if active_sprint is not None:
        combined.insert(
            0,
            (
                "summary",
                f"Активный спринт №{active_sprint.number}: {active_sprint.title[:100]}. "
                f"Цель: {active_sprint.goal[:250]}",
                "sprint",
            ),
        )
    return combined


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
    decisions = await recent_decisions(session, project_id)
    reserved = min(len(decisions), max(1, limit // 3))
    sources = [(r[0], r[1], r[2]) for r in rows[: max(0, limit - reserved)]]
    sources.extend(decisions[:reserved])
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
