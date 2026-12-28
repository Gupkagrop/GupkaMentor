"""Маршруты управления долговременной памятью проекта (project_memory)."""

from fastapi import APIRouter, Response, status
from pydantic import BaseModel
from sqlalchemy import select

from app.agent.memory import (
    DecisionEventOut,
    ProjectMemoryCreate,
    ProjectMemoryOut,
    ProjectMemoryUpdate,
    bounded_project_review_context,
    create_project_memory,
    delete_project_memory,
    list_decision_events,
    list_project_memory,
    load_project_memory_context,
    project_stage_context,
    update_project_memory,
)
from app.api.deps import DbSessionDep, SessionFactoryDep
from app.core.errors import COMMON_ERROR_RESPONSES, AppError
from app.core.security import CurrentUserDep
from app.schemas.project import ARTIFACT_REVIEW_CHAIN
from app.services.membership import get_accessible_project, require_active_project
from app.storage.database import begin_immediate
from app.storage.models import Artifact, Material, MentorExcludedMaterial

router = APIRouter(prefix="/api/v1", tags=["memory"], responses=COMMON_ERROR_RESPONSES)


class MaterialSetting(BaseModel):
    excluded: bool


class ImpactItem(BaseModel):
    module: str
    version: int
    status: str


@router.get("/projects/{project_id}/memory/impact")
async def preview_project_change_impact(
    project_id: str, source: str, user: CurrentUserDep, session: DbSessionDep
) -> list[ImpactItem]:
    """Показывает сохранённые зависимые разделы без изменения данных."""
    await get_accessible_project(session, project_id, user.id)
    if source not in ARTIFACT_REVIEW_CHAIN:
        raise AppError("VALIDATION_ERROR", "Неизвестный раздел проекта", 422)
    targets = ARTIFACT_REVIEW_CHAIN[ARTIFACT_REVIEW_CHAIN.index(source) + 1 :]
    rows = (
        await session.scalars(
            select(Artifact).where(
                Artifact.project_id == project_id,
                Artifact.module_type.in_(targets),
                Artifact.current_version > 0,
            )
        )
    ).all()
    by_module = {row.module_type: row for row in rows}
    return [
        ImpactItem(
            module=name, version=by_module[name].current_version, status=by_module[name].status
        )
        for name in targets
        if name in by_module
    ]


@router.get("/projects/{project_id}/memory/materials")
async def list_mentor_material_settings(
    project_id: str, user: CurrentUserDep, session: DbSessionDep
) -> list[dict[str, str | bool]]:
    await get_accessible_project(session, project_id, user.id)
    rows = (
        await session.execute(
            select(Material, MentorExcludedMaterial.id)
            .outerjoin(MentorExcludedMaterial, MentorExcludedMaterial.material_id == Material.id)
            .where(Material.project_id == project_id)
            .order_by(Material.code)
        )
    ).all()
    return [
        {
            "id": material.id,
            "code": material.code,
            "title": material.title,
            "excluded": excluded is not None,
        }
        for material, excluded in rows
    ]


@router.put("/projects/{project_id}/memory/materials/{material_id}")
async def set_mentor_material_setting(
    project_id: str,
    material_id: str,
    payload: MaterialSetting,
    user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> MaterialSetting:
    async with begin_immediate(session_factory) as session:
        await require_active_project(session, project_id, user.id)
        material = await session.get(Material, material_id)
        if material is None or material.project_id != project_id:
            raise AppError("NOT_FOUND", "Материал не найден", 404)
        existing = await session.scalar(
            select(MentorExcludedMaterial).where(
                MentorExcludedMaterial.project_id == project_id,
                MentorExcludedMaterial.material_id == material_id,
            )
        )
        if payload.excluded and existing is None:
            session.add(MentorExcludedMaterial(project_id=project_id, material_id=material_id))
        elif not payload.excluded and existing is not None:
            await session.delete(existing)
    return payload


@router.get("/projects/{project_id}/memory")
async def get_project_memory_list(
    project_id: str,
    user: CurrentUserDep,
    session: DbSessionDep,
) -> list[ProjectMemoryOut]:
    """Возвращает записи долговременной памяти проекта."""
    return await list_project_memory(session, project_id, user.id)


@router.get("/projects/{project_id}/memory/context")
async def get_project_memory_context(
    project_id: str,
    user: CurrentUserDep,
    session: DbSessionDep,
) -> list[dict[str, str]]:
    """Показывает срез данных для следующего хода наставника."""
    await get_accessible_project(session, project_id, user.id)
    artifacts = list(
        (await session.scalars(select(Artifact).where(Artifact.project_id == project_id))).all()
    )
    return (
        await load_project_memory_context(session, project_id)
        + [project_stage_context(artifacts)]
        + bounded_project_review_context(artifacts)
    )


@router.get("/projects/{project_id}/memory/decisions")
async def get_decision_history(
    project_id: str, user: CurrentUserDep, session: DbSessionDep
) -> list[DecisionEventOut]:
    """Возвращает историю принятых вручную решений проекта."""
    return await list_decision_events(session, project_id, user.id)


@router.post("/projects/{project_id}/memory", status_code=status.HTTP_201_CREATED)
async def add_project_memory_entry(
    project_id: str,
    payload: ProjectMemoryCreate,
    user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> ProjectMemoryOut:
    """Создаёт новую запись долговременной памяти проекта."""
    return await create_project_memory(session_factory, project_id, user.id, payload)


@router.patch("/projects/{project_id}/memory/{memory_id}")
async def edit_project_memory_entry(
    project_id: str,
    memory_id: str,
    payload: ProjectMemoryUpdate,
    user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> ProjectMemoryOut:
    return await update_project_memory(session_factory, project_id, user.id, memory_id, payload)


@router.delete(
    "/projects/{project_id}/memory/{memory_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def remove_project_memory_entry(
    project_id: str,
    memory_id: str,
    user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> None:
    """Удаляет запись долговременной памяти проекта."""
    await delete_project_memory(session_factory, project_id, user.id, memory_id)
