"""Согласование конкретной версии документа участником проекта."""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.deps import DbSessionDep, SessionFactoryDep
from app.core.errors import AppError
from app.core.security import CurrentUserDep
from app.services.membership import require_active_project, require_active_project_owner
from app.services.notifications import emit_project_notification
from app.storage.database import begin_immediate
from app.storage.models import (
    Artifact,
    DocumentApproval,
    DocumentApprovalEvent,
    ProjectMember,
    SectionOwner,
    utc_now,
)

router = APIRouter(prefix="/api/v1/projects/{project_id}/approvals", tags=["members"])
Module = Literal["ikr", "research_plan", "research_analysis", "smarter", "canvas", "story_map"]


class ApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    module_type: str
    version: int
    status: str
    requested_by: str
    reviewer_id: str
    updated_at: datetime
    current: bool = True


class ApprovalEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    module_type: str
    version: int
    action: str
    actor_id: str | None
    reviewer_id: str | None
    created_at: datetime
    excerpt: str
    comment: str


@router.get("/history", response_model=list[ApprovalEventOut])
async def history(
    project_id: str, user: CurrentUserDep, session: DbSessionDep
) -> list[ApprovalEventOut]:
    await require_active_project(session, project_id, user.id)
    events = await session.scalars(
        select(DocumentApprovalEvent)
        .where(DocumentApprovalEvent.project_id == project_id)
        .order_by(DocumentApprovalEvent.created_at.desc(), DocumentApprovalEvent.id.desc())
        .limit(100)
    )
    return [ApprovalEventOut.model_validate(event) for event in events]


class RequestApproval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reviewer_id: str
    expected_version: int


class Decide(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approved", "draft"]
    expected_version: int


@router.get("", response_model=list[ApprovalOut])
async def list_approvals(
    project_id: str, user: CurrentUserDep, session: DbSessionDep
) -> list[ApprovalOut]:
    await require_active_project(session, project_id, user.id)
    rows = (
        await session.execute(
            select(DocumentApproval, Artifact.current_version)
            .join(
                Artifact,
                (Artifact.project_id == DocumentApproval.project_id)
                & (Artifact.module_type == DocumentApproval.module_type),
            )
            .where(DocumentApproval.project_id == project_id)
        )
    ).all()
    return [
        ApprovalOut.model_validate(a).model_copy(update={"current": a.version == version})
        for a, version in rows
    ]


@router.put("/{module}", response_model=ApprovalOut)
async def request_approval(
    project_id: str,
    module: Module,
    payload: RequestApproval,
    user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> ApprovalOut:
    async with begin_immediate(session_factory) as session:
        await require_active_project(session, project_id, user.id)
        artifact = await session.scalar(
            select(Artifact).where(
                Artifact.project_id == project_id, Artifact.module_type == module
            )
        )
        if (
            artifact is None
            or artifact.current_version != payload.expected_version
            or artifact.current_version < 1
        ):
            raise AppError("CONFLICT", "Сохраните актуальную версию документа", 409)
        reviewer = await session.scalar(
            select(ProjectMember).where(
                ProjectMember.project_id == project_id, ProjectMember.user_id == payload.reviewer_id
            )
        )
        if reviewer is None or reviewer.user_id == user.id:
            raise AppError("VALIDATION_ERROR", "Выберите другого участника проекта", 422)
        approval = await session.scalar(
            select(DocumentApproval).where(
                DocumentApproval.project_id == project_id, DocumentApproval.module_type == module
            )
        )
        if approval is None:
            approval = DocumentApproval(
                project_id=project_id,
                module_type=module,
                version=artifact.current_version,
                status="pending",
                requested_by=user.id,
                reviewer_id=reviewer.user_id,
            )
            session.add(approval)
        else:
            approval.version, approval.status = artifact.current_version, "pending"
            approval.requested_by, approval.reviewer_id, approval.updated_at = (
                user.id,
                reviewer.user_id,
                utc_now(),
            )
        session.add(
            DocumentApprovalEvent(
                project_id=project_id,
                module_type=module,
                version=approval.version,
                action="requested",
                actor_id=user.id,
                reviewer_id=reviewer.user_id,
            )
        )
        await session.flush()
        await emit_project_notification(
            session,
            project_id=project_id,
            event_type="needs_review",
            title="Документ ожидает согласования",
            actor_user_id=user.id,
            recipient_user_ids=[reviewer.user_id],
            target_path=f"/projects/{project_id}",
            dedup_key=f"approval:{module}:{artifact.current_version}:{reviewer.user_id}",
        )
        return ApprovalOut.model_validate(approval)


@router.post("/{module}/decision", response_model=ApprovalOut)
async def decide(
    project_id: str,
    module: Module,
    payload: Decide,
    user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> ApprovalOut:
    async with begin_immediate(session_factory) as session:
        await require_active_project(session, project_id, user.id)
        approval = await session.scalar(
            select(DocumentApproval).where(
                DocumentApproval.project_id == project_id, DocumentApproval.module_type == module
            )
        )
        if approval is None:
            raise AppError("NOT_FOUND", "Согласование не найдено", 404)
        if approval.reviewer_id != user.id:
            raise AppError("FORBIDDEN", "Решение принимает выбранный участник", 403)
        artifact = await session.scalar(
            select(Artifact).where(
                Artifact.project_id == project_id, Artifact.module_type == module
            )
        )
        if (
            approval.status != "pending"
            or artifact is None
            or artifact.current_version != approval.version
            or payload.expected_version != approval.version
        ):
            raise AppError("CONFLICT", "Документ изменился, запросите новое согласование", 409)
        approval.status = payload.decision
        approval.updated_at = utc_now()
        session.add(
            DocumentApprovalEvent(
                project_id=project_id,
                module_type=module,
                version=approval.version,
                action=payload.decision,
                actor_id=user.id,
                reviewer_id=user.id,
            )
        )
        await session.flush()
        await emit_project_notification(
            session,
            project_id=project_id,
            event_type="needs_review",
            title="Решение по согласованию документа",
            actor_user_id=user.id,
            recipient_user_ids=[approval.requested_by],
            target_path=f"/projects/{project_id}",
            dedup_key=f"approval-decision:{module}:{approval.version}:{payload.decision}",
        )
        return ApprovalOut.model_validate(approval)


def _contains_excerpt(value: object, excerpt: str) -> bool:
    if isinstance(value, str):
        return excerpt in value
    if isinstance(value, dict):
        return any(_contains_excerpt(child, excerpt) for child in value.values())
    if isinstance(value, list):
        return any(_contains_excerpt(child, excerpt) for child in value)
    return False


class FragmentComment(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    expected_version: int
    excerpt: str = Field(min_length=1, max_length=500)
    comment: str = Field(min_length=1, max_length=1200)


@router.post("/{module}/comments", response_model=ApprovalEventOut)
async def comment_on_fragment(
    project_id: str,
    module: Module,
    payload: FragmentComment,
    user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> ApprovalEventOut:
    async with begin_immediate(session_factory) as session:
        await require_active_project(session, project_id, user.id)
        artifact = await session.scalar(
            select(Artifact).where(
                Artifact.project_id == project_id, Artifact.module_type == module
            )
        )
        if (
            artifact is None
            or artifact.current_version != payload.expected_version
            or artifact.current_version < 1
        ):
            raise AppError("CONFLICT", "Документ изменился, обновите страницу", 409)
        if not _contains_excerpt(artifact.data_json, payload.excerpt):
            raise AppError("VALIDATION_ERROR", "Фрагмент отсутствует в сохранённой версии", 422)
        event = DocumentApprovalEvent(
            project_id=project_id,
            module_type=module,
            version=artifact.current_version,
            action="comment",
            actor_id=user.id,
            excerpt=payload.excerpt,
            comment=payload.comment,
        )
        session.add(event)
        await session.flush()
        return ApprovalEventOut.model_validate(event)


class SectionOwnerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    module_type: str
    user_id: str


class SectionOwnerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: str | None


@router.get("/owners", response_model=list[SectionOwnerOut])
async def section_owners(
    project_id: str, user: CurrentUserDep, session: DbSessionDep
) -> list[SectionOwnerOut]:
    await require_active_project(session, project_id, user.id)
    owners = await session.scalars(
        select(SectionOwner).where(SectionOwner.project_id == project_id)
    )
    return [SectionOwnerOut.model_validate(owner) for owner in owners]


@router.put("/{module}/owner", status_code=204)
async def set_section_owner(
    project_id: str,
    module: Module,
    payload: SectionOwnerRequest,
    user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> None:
    async with begin_immediate(session_factory) as session:
        await require_active_project_owner(session, project_id, user.id)
        owner = await session.scalar(
            select(SectionOwner).where(
                SectionOwner.project_id == project_id, SectionOwner.module_type == module
            )
        )
        if payload.user_id is None:
            if owner is not None:
                await session.delete(owner)
            return
        member = await session.scalar(
            select(ProjectMember).where(
                ProjectMember.project_id == project_id, ProjectMember.user_id == payload.user_id
            )
        )
        if member is None:
            raise AppError("VALIDATION_ERROR", "Выберите участника проекта", 422)
        if owner is None:
            session.add(
                SectionOwner(project_id=project_id, module_type=module, user_id=member.user_id)
            )
        else:
            owner.user_id = member.user_id
