"""Индивидуальный доступ заказчиков и наблюдателей к витрине."""

from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.deps import DbSessionDep, SessionFactoryDep
from app.core.errors import AppError
from app.core.security import CurrentUserDep
from app.services.membership import require_active_project_owner, require_project_owner
from app.services.notifications import emit_project_notification
from app.services.shares import PublicShareOut, ShareSection, build_share_snapshot
from app.storage.database import begin_immediate
from app.storage.models import PersonalProjectShare, Project, User, utc_now

router = APIRouter(prefix="/api/v1", tags=["shares"])


class Grant(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    email: str = Field(min_length=3, max_length=320)
    role: Literal["observer", "customer"]
    sections: list[ShareSection] = Field(min_length=1, max_length=6)
    days: int = Field(ge=1, le=365)


class GrantOut(BaseModel):
    id: str
    email: str
    name: str
    role: str
    sections: list[str]
    expires_at: datetime


def grant_out(grant: PersonalProjectShare, user: User) -> GrantOut:
    return GrantOut(
        id=grant.id,
        email=user.email,
        name=user.name,
        role=grant.role,
        sections=grant.sections_json,
        expires_at=grant.expires_at,
    )


@router.get("/projects/{project_id}/personal-shares")
async def grants(project_id: str, user: CurrentUserDep, session: DbSessionDep) -> list[GrantOut]:
    await require_project_owner(session, project_id, user.id)
    rows = (
        await session.execute(
            select(PersonalProjectShare, User)
            .join(User, User.id == PersonalProjectShare.user_id)
            .where(PersonalProjectShare.project_id == project_id)
            .order_by(PersonalProjectShare.created_at.desc())
        )
    ).all()
    return [grant_out(share, recipient) for share, recipient in rows]


@router.post("/projects/{project_id}/personal-shares")
async def create_grant(
    project_id: str, payload: Grant, user: CurrentUserDep, session_factory: SessionFactoryDep
) -> GrantOut:
    async with begin_immediate(session_factory) as session:
        await require_active_project_owner(session, project_id, user.id)
        recipient = await session.scalar(select(User).where(User.email == payload.email.lower()))
        if recipient is None or recipient.id == user.id:
            raise AppError("NOT_FOUND", "Аккаунт не найден", 404)
        share = await session.scalar(
            select(PersonalProjectShare).where(
                PersonalProjectShare.project_id == project_id,
                PersonalProjectShare.user_id == recipient.id,
            )
        )
        if share is None:
            share = PersonalProjectShare(
                project_id=project_id,
                user_id=recipient.id,
                role=payload.role,
                sections_json=list(dict.fromkeys(payload.sections)),
                expires_at=utc_now() + timedelta(days=payload.days),
            )
            session.add(share)
        else:
            share.role = payload.role
            share.sections_json = list(dict.fromkeys(payload.sections))
            share.expires_at = utc_now() + timedelta(days=payload.days)
        await session.flush()
        await emit_project_notification(
            session,
            project_id=project_id,
            event_type="needs_review",
            title="Вам предоставлен доступ к проекту",
            actor_user_id=user.id,
            recipient_user_ids=[recipient.id],
            target_path="/dashboard?shared=1",
            dedup_key=f"personal-share:{share.id}",
        )
        return grant_out(share, recipient)


@router.delete("/projects/{project_id}/personal-shares/{share_id}", status_code=204)
async def revoke_grant(
    project_id: str, share_id: str, user: CurrentUserDep, session_factory: SessionFactoryDep
) -> None:
    async with begin_immediate(session_factory) as session:
        await require_project_owner(session, project_id, user.id)
        share = await session.scalar(
            select(PersonalProjectShare).where(
                PersonalProjectShare.project_id == project_id, PersonalProjectShare.id == share_id
            )
        )
        if share is not None:
            await session.delete(share)


class SharedItem(BaseModel):
    id: str
    title: str
    role: str
    expires_at: datetime


@router.get("/shared-with-me")
async def shared_with_me(user: CurrentUserDep, session: DbSessionDep) -> list[SharedItem]:
    rows = (
        await session.execute(
            select(PersonalProjectShare, Project)
            .join(Project, Project.id == PersonalProjectShare.project_id)
            .where(
                PersonalProjectShare.user_id == user.id,
                PersonalProjectShare.expires_at > utc_now(),
                Project.archived_at.is_(None),
            )
        )
    ).all()
    return [
        SharedItem(id=share.id, title=project.title, role=share.role, expires_at=share.expires_at)
        for share, project in rows
    ]


@router.get("/shared-with-me/{share_id}")
async def read_shared(share_id: str, user: CurrentUserDep, session: DbSessionDep) -> PublicShareOut:
    row = (
        await session.execute(
            select(PersonalProjectShare, Project)
            .join(Project, Project.id == PersonalProjectShare.project_id)
            .where(
                PersonalProjectShare.id == share_id,
                PersonalProjectShare.user_id == user.id,
                PersonalProjectShare.expires_at > utc_now(),
                Project.archived_at.is_(None),
            )
        )
    ).first()
    if row is None:
        raise AppError("NOT_FOUND", "Доступ к проекту недоступен", 404)
    share, project = row
    return await build_share_snapshot(session, project, share.sections_json, share.expires_at)
