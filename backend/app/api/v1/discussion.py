"""Обсуждения по разделам и задачам, присутствие только в открытой вкладке."""

from datetime import datetime, timedelta
from time import monotonic

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.deps import DbSessionDep, SessionFactoryDep
from app.core.errors import AppError
from app.core.security import CurrentUserDep
from app.services.membership import is_project_member, require_active_project
from app.services.notifications import emit_project_notification
from app.storage.database import begin_immediate
from app.storage.models import BacklogItem, DiscussionNote, ProjectMember, utc_now

router = APIRouter(prefix="/api/v1/projects/{project_id}/discussion", tags=["members"])


class Note(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    text: str = Field(min_length=1, max_length=1200)
    target: str = Field(
        pattern=r"^(ikr|research|smarter|canvas|story_map|backlog|sprints|overview|task:[a-zA-Z0-9-]{1,36})$"
    )
    mention: str | None = Field(default=None, max_length=36)


class Posted(Note):
    id: str
    author_id: str
    created_at: datetime


class Feed(BaseModel):
    items: list[Posted]
    online: list[str]


@router.get("")
async def feed(
    project_id: str, current_user: CurrentUserDep, session: DbSessionDep, request: Request
) -> Feed:
    await require_active_project(session, project_id, current_user.id)
    online: dict[tuple[str, str], float] = getattr(request.app.state, "online", {})
    now = monotonic()
    online = {k: v for k, v in online.items() if now - v < 65}
    online[project_id, current_user.id] = now
    request.app.state.online = online
    members = await session.scalars(
        select(ProjectMember.user_id).where(ProjectMember.project_id == project_id)
    )
    notes = await session.scalars(
        select(DiscussionNote)
        .where(DiscussionNote.project_id == project_id)
        .order_by(DiscussionNote.created_at.desc())
        .limit(100)
    )
    return Feed(
        items=[Posted.model_validate(n, from_attributes=True) for n in notes],
        online=[uid for uid in members if (project_id, uid) in online],
    )


@router.post("", status_code=201)
async def post_note(
    project_id: str, payload: Note, current_user: CurrentUserDep, session_factory: SessionFactoryDep
) -> Posted:
    async with begin_immediate(session_factory) as session:
        await require_active_project(session, project_id, current_user.id)
        recent = await session.scalar(
            select(DiscussionNote.id)
            .where(
                DiscussionNote.project_id == project_id,
                DiscussionNote.author_id == current_user.id,
                DiscussionNote.created_at >= utc_now() - timedelta(minutes=1),
            )
            .offset(19)
            .limit(1)
        )
        if recent:
            raise AppError("RATE_LIMITED", "Не более 20 комментариев в минуту", 429)
        if payload.mention is not None and not await is_project_member(
            session, project_id, payload.mention
        ):
            raise AppError("VALIDATION_ERROR", "Участник недоступен", 422)
        if payload.target.startswith("task:"):
            item = await session.get(BacklogItem, payload.target[5:])
            if not item or item.project_id != project_id:
                raise AppError("VALIDATION_ERROR", "Задача недоступна", 422)
        note = DiscussionNote(
            project_id=project_id, author_id=current_user.id, **payload.model_dump()
        )
        session.add(note)
        await session.flush()
        if payload.mention:
            await emit_project_notification(
                session,
                project_id=project_id,
                event_type="mention",
                title="Вас упомянули в обсуждении",
                target_path=f"/projects/{project_id}?tool=overview",
                actor_user_id=current_user.id,
                recipient_user_ids=[payload.mention],
            )
        return Posted.model_validate(note, from_attributes=True)
