"""Сводка использования без содержимого проектов и сообщений."""

from datetime import datetime, timedelta
from math import ceil
from statistics import median
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.storage.models import (
    AgentRun,
    AiDraft,
    AiFeedback,
    Artifact,
    ChatLlmRun,
    Message,
    Project,
    ProjectEvent,
    User,
    utc_now,
)


class Performance(BaseModel):
    provider: str
    model: str
    channel: str
    count: int
    drafts: int
    applied: int
    success: int
    timeouts: int
    mean_ms: int
    p95_ms: int
    first_ms: int | None
    input_tokens: int
    output_tokens: int


class Insights(BaseModel):
    first_document: int
    creators: int
    onboarded: int
    stalled: dict[str, int]
    ratings: dict[str, list[int]]
    accounts: int
    registrations: int
    idle_projects: int
    sections: dict[str, int]
    first_apply_minutes: int | None
    drafts: int
    applied: int
    performance: list[Performance]


async def performance(session: AsyncSession, days: int) -> list[Performance]:
    result = []
    outcomes = await session.execute(
        select(
            AgentRun.provider,
            AgentRun.model_id,
            func.count(),
            func.count().filter(AiDraft.status == "applied"),
        )
        .select_from(AiDraft)
        .join(Message, Message.id == AiDraft.message_id)
        .join(AgentRun, AgentRun.turn_id == Message.meta_json["turn_id"].as_string())
        .where(AgentRun.created_at >= utc_now() - timedelta(days=days), AgentRun.provider != "byok")
        .group_by(AgentRun.provider, AgentRun.model_id)
    )
    totals = {(p, m): (count, applied) for p, m, count, applied in outcomes}
    for table, channel in ((AgentRun, "Наставник"), (ChatLlmRun, "Чат")):
        stmt = select(table).where(
            table.created_at >= utc_now() - timedelta(days=days), table.status != "running"
        )
        if table is ChatLlmRun:
            stmt = stmt.where(ChatLlmRun.is_byok.is_(False))
        groups: dict[tuple[str, str], list[AgentRun | ChatLlmRun]] = {}
        for run in await session.scalars(stmt):
            if not isinstance(run, (AgentRun, ChatLlmRun)) or run.provider == "byok":
                continue
            groups.setdefault((run.provider, run.model_id), []).append(run)
        for (provider, model), runs in groups.items():
            times = sorted(r.total_duration_ms for r in runs)
            first = [
                r.first_delta_ms
                for r in runs
                if isinstance(r, ChatLlmRun) and r.first_delta_ms is not None
            ]
            drafts, applied = totals.get((provider, model), (0, 0)) if table is AgentRun else (0, 0)
            result.append(
                Performance(
                    drafts=drafts,
                    applied=applied,
                    provider=provider,
                    model=model,
                    channel=channel,
                    count=len(times),
                    success=sum(r.status == "succeeded" for r in runs),
                    timeouts=sum("TIMEOUT" in (r.error_code or "").upper() for r in runs),
                    mean_ms=round(sum(times) / len(times)),
                    p95_ms=times[ceil(0.95 * len(times)) - 1],
                    first_ms=round(median(first)) if first else None,
                    input_tokens=sum(r.prompt_tokens or 0 for r in runs),
                    output_tokens=sum(r.completion_tokens or 0 for r in runs),
                )
            )
    return result


async def insights(session: AsyncSession, days: int) -> Insights:
    start = utc_now() - timedelta(days=days)
    first = (
        select(
            ProjectEvent.actor_user_id.label("uid"), func.min(ProjectEvent.created_at).label("at")
        )
        .where(ProjectEvent.event_type == "draft_applied")
        .group_by(ProjectEvent.actor_user_id)
        .subquery()
    )
    pairs = await session.execute(
        select(User.created_at, first.c.at)
        .join(first, first.c.uid == User.id)
        .where(first.c.at >= start)
    )
    minutes = [max(0, (at - created).total_seconds() / 60) for created, at in pairs]
    sections = await session.execute(
        select(Artifact.module_type, func.count())
        .where(Artifact.updated_at >= start, Artifact.current_version > 0)
        .group_by(Artifact.module_type)
    )
    counts = await session.execute(
        select(AiDraft.status, func.count())
        .where(AiDraft.created_at >= start)
        .group_by(AiDraft.status)
    )
    drafts = {k: v for k, v in counts}
    last_saved: dict[str, tuple[str, datetime]] = {}
    for project_id, section, changed in await session.execute(
        select(Artifact.project_id, Artifact.module_type, Artifact.updated_at)
        .join(Project, Project.id == Artifact.project_id)
        .where(Artifact.current_version > 0, Project.created_at >= start)
        .order_by(Artifact.updated_at, Artifact.id)
    ):
        last_saved[project_id] = (section, changed)
    creators = set()
    authors = set()
    onboarded = set()
    stalled: dict[str, int] = {}
    rows = await session.execute(
        select(
            Project.id,
            Project.owner_id,
            Project.onboarding_completed,
            Project.updated_at,
            Project.archived_at,
        ).where(Project.created_at >= start)
    )
    for pid, uid, done, updated, archived in rows:
        if any(
            pid == str(uuid5(NAMESPACE_URL, f"gupkamentor:{key}:{uid}"))
            for key in ("demo", "filled-demo")
        ):
            continue
        creators.add(uid)
        if done:
            onboarded.add(uid)
        if pid in last_saved:
            authors.add(uid)
        label, last_edit = last_saved.get(
            pid, ("После знакомства" if done else "До завершения знакомства", updated)
        )
        if archived is None and max(updated, last_edit) < utc_now() - timedelta(days=7):
            stalled[label] = stalled.get(label, 0) + 1
    ratings = await session.execute(
        select(
            AiFeedback.provider,
            AiFeedback.model_id,
            func.count().filter(AiFeedback.rating == "up"),
            func.count(),
        )
        .where(
            AiFeedback.created_at >= start,
            AiFeedback.provider.not_in(("byok", "mock")),
            AiFeedback.model_id.is_not(None),
        )
        .group_by(AiFeedback.provider, AiFeedback.model_id)
    )
    return Insights(
        first_document=len(authors),
        creators=len(creators),
        onboarded=len(onboarded),
        stalled=stalled,
        ratings={
            f"{provider} · {model}": [positive, total]
            for provider, model, positive, total in ratings
        },
        accounts=await session.scalar(select(func.count(User.id))) or 0,
        registrations=await session.scalar(
            select(func.count(User.id)).where(User.created_at >= start)
        )
        or 0,
        idle_projects=await session.scalar(
            select(func.count(Project.id)).where(
                Project.updated_at < start, Project.archived_at.is_(None)
            )
        )
        or 0,
        sections={k: v for k, v in sections},
        first_apply_minutes=round(median(minutes)) if minutes else None,
        drafts=sum(drafts.values()),
        applied=drafts.get("applied", 0),
        performance=await performance(session, days),
    )
