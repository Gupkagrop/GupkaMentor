"""Обсуждения по разделам и задачам, присутствие только в открытой вкладке."""

from datetime import datetime, timedelta
from time import monotonic
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import DbSessionDep, SessionFactoryDep
from app.core.errors import AppError
from app.core.security import CurrentUserDep
from app.services.membership import is_project_member, require_active_project
from app.services.notifications import emit_project_notification
from app.storage.database import begin_immediate
from app.storage.models import BacklogItem, DiscussionNote, DiscussionState, ProjectMember, utc_now

router = APIRouter(prefix="/api/v1/projects/{project_id}/discussion", tags=["members"])


class Note(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    text: str = Field(min_length=1, max_length=1200)
    target: str = Field(
        pattern=r"^(ikr|research|smarter|canvas|story_map|backlog|sprints|overview|task:[a-zA-Z0-9-]{1,36})$"
    )
    mention: str | None = Field(default=None, max_length=36)
    mentions: list[str] = Field(default_factory=list, max_length=7)
    parent_id: str | None = Field(default=None, max_length=36)


class NewNote(Note):
    client_message_id: UUID | None = None


class Posted(Note):
    id: str
    author_id: str
    created_at: datetime
    updated_at: datetime | None = None


class Feed(BaseModel):
    items: list[Posted]
    online: list[str]
    unread: dict[str, int] = {}
    subscriptions: list[str] = []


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
    states = (
        await session.scalars(
            select(DiscussionState).where(
                DiscussionState.project_id == project_id, DiscussionState.user_id == current_user.id
            )
        )
    ).all()
    counts = await session.execute(
        select(DiscussionNote.target, func.count(DiscussionNote.id))
        .outerjoin(
            DiscussionState,
            and_(
                DiscussionState.project_id == DiscussionNote.project_id,
                DiscussionState.target == DiscussionNote.target,
                DiscussionState.user_id == current_user.id,
            ),
        )
        .where(
            DiscussionNote.project_id == project_id,
            DiscussionNote.author_id != current_user.id,
            or_(
                DiscussionState.read_at.is_(None),
                DiscussionNote.created_at > DiscussionState.read_at,
            ),
        )
        .group_by(DiscussionNote.target)
    )
    unread = {target: count for target, count in counts}
    return Feed(
        unread=unread,
        subscriptions=[state.target for state in states if state.subscribed],
        items=[Posted.model_validate(n, from_attributes=True) for n in notes],
        online=[uid for uid in members if (project_id, uid) in online],
    )


@router.post("", status_code=201)
async def post_note(
    project_id: str,
    payload: NewNote,
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> Posted:
    async with begin_immediate(session_factory) as session:
        await require_active_project(session, project_id, current_user.id)
        note_id = None
        if payload.client_message_id:
            note_id = str(
                uuid5(
                    NAMESPACE_URL,
                    f"gm:note:{project_id}:{current_user.id}:{payload.client_message_id}",
                )
            )
            existing = await session.get(DiscussionNote, note_id)
            if existing is not None:
                if (
                    existing.project_id != project_id
                    or existing.author_id != current_user.id
                    or existing.text != payload.text
                    or existing.target != payload.target
                    or existing.parent_id != payload.parent_id
                    or set(existing.mentions)
                    != set(payload.mentions + ([payload.mention] if payload.mention else []))
                ):
                    raise AppError(
                        "VERSION_CONFLICT", "Комментарий уже изменён. Обновите обсуждение.", 409
                    )
                return Posted.model_validate(existing, from_attributes=True)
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
        mentions = list(
            dict.fromkeys(payload.mentions + ([payload.mention] if payload.mention else []))
        )
        for uid in mentions:
            if not await is_project_member(session, project_id, uid):
                raise AppError("VALIDATION_ERROR", "Участник недоступен", 422)
        if payload.parent_id:
            parent = await session.get(DiscussionNote, payload.parent_id)
            if parent is None or parent.project_id != project_id or parent.target != payload.target:
                raise AppError("VALIDATION_ERROR", "Комментарий недоступен", 422)
        if payload.target.startswith("task:"):
            item = await session.get(BacklogItem, payload.target[5:])
            if not item or item.project_id != project_id:
                raise AppError("VALIDATION_ERROR", "Задача недоступна", 422)
        note = DiscussionNote(
            id=note_id,
            project_id=project_id,
            author_id=current_user.id,
            **payload.model_dump(exclude={"mentions", "client_message_id"}),
            mentions=mentions,
        )
        session.add(note)
        await session.flush()
        subscribers = (
            await session.scalars(
                select(DiscussionState.user_id)
                .join(
                    ProjectMember,
                    and_(
                        ProjectMember.project_id == DiscussionState.project_id,
                        ProjectMember.user_id == DiscussionState.user_id,
                    ),
                )
                .where(
                    DiscussionState.project_id == project_id,
                    DiscussionState.target == payload.target,
                    DiscussionState.subscribed.is_(True),
                )
            )
        ).all()
        if mentions:
            await emit_project_notification(
                session,
                project_id=project_id,
                event_type="mention",
                title="Вас упомянули в обсуждении",
                target_path=f"/projects/{project_id}?tool=overview",
                actor_user_id=current_user.id,
                recipient_user_ids=mentions,
            )
        await emit_project_notification(
            session,
            project_id=project_id,
            event_type="discussion",
            title="Новое сообщение в разделе",
            target_path=f"/projects/{project_id}?tool=overview",
            actor_user_id=current_user.id,
            recipient_user_ids=[uid for uid in subscribers if uid not in mentions],
            dedup_key=f"discussion:{project_id}:{payload.target}",
        )
        return Posted.model_validate(note, from_attributes=True)


class TargetChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: str = Field(
        pattern=r"^(ikr|research|smarter|canvas|story_map|backlog|sprints|overview|task:[a-zA-Z0-9-]{1,36})$"
    )


class SubscriptionChange(TargetChange):
    subscribed: bool


class EditNote(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    text: str = Field(min_length=1, max_length=1200)


async def state_for(
    session: AsyncSession, project_id: str, user_id: str, target: str
) -> DiscussionState:
    if target.startswith("task:"):
        task = await session.get(BacklogItem, target[5:])
        if not task or task.project_id != project_id:
            raise AppError("VALIDATION_ERROR", "Задача недоступна", 422)
    state = await session.scalar(
        select(DiscussionState).where(
            DiscussionState.project_id == project_id,
            DiscussionState.user_id == user_id,
            DiscussionState.target == target,
        )
    )
    if state is None:
        state = DiscussionState(project_id=project_id, user_id=user_id, target=target)
        session.add(state)
    return state


@router.put("/read")
async def mark_read(
    project_id: str,
    payload: TargetChange,
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> dict[str, bool]:
    async with begin_immediate(session_factory) as session:
        await require_active_project(session, project_id, current_user.id)
        state = await state_for(session, project_id, current_user.id, payload.target)
        state.read_at = utc_now()
    return {"ok": True}


@router.put("/subscription")
async def subscribe(
    project_id: str,
    payload: SubscriptionChange,
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> dict[str, bool]:
    async with begin_immediate(session_factory) as session:
        await require_active_project(session, project_id, current_user.id)
        state = await state_for(session, project_id, current_user.id, payload.target)
        state.subscribed = payload.subscribed
    return {"subscribed": payload.subscribed}


@router.patch("/{note_id}")
async def edit_note(
    project_id: str,
    note_id: str,
    payload: EditNote,
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> Posted:
    async with begin_immediate(session_factory) as session:
        await require_active_project(session, project_id, current_user.id)
        note = await session.get(DiscussionNote, note_id)
        if note is None or note.project_id != project_id:
            raise AppError("NOT_FOUND", "Комментарий не найден", 404)
        if note.author_id != current_user.id:
            raise AppError("FORBIDDEN", "Изменить комментарий может только автор", 403)
        note.text = payload.text
        note.updated_at = utc_now()
        await session.flush()
        return Posted.model_validate(note, from_attributes=True)
