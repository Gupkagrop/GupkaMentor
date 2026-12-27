"""Маршруты управления долговременной памятью проекта (project_memory)."""

from fastapi import APIRouter, Response, status

from app.agent.memory import (
    ProjectMemoryCreate,
    ProjectMemoryOut,
    ProjectMemoryUpdate,
    create_project_memory,
    delete_project_memory,
    list_project_memory,
    update_project_memory,
)
from app.api.deps import DbSessionDep, SessionFactoryDep
from app.core.errors import COMMON_ERROR_RESPONSES
from app.core.security import CurrentUserDep

router = APIRouter(prefix="/api/v1", tags=["memory"], responses=COMMON_ERROR_RESPONSES)


@router.get("/projects/{project_id}/memory")
async def get_project_memory_list(
    project_id: str,
    user: CurrentUserDep,
    session: DbSessionDep,
) -> list[ProjectMemoryOut]:
    """Возвращает записи долговременной памяти проекта."""
    return await list_project_memory(session, project_id, user.id)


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
