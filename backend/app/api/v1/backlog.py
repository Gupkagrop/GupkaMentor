"""Маршруты продуктового бэклога проекта (92:842)."""

from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response, status

from app.api.deps import DbSessionDep, SessionFactoryDep, SettingsDep
from app.core.errors import COMMON_ERROR_RESPONSES
from app.core.security import CurrentUserDep
from app.schemas.backlog import (
    AgentBriefOut,
    BacklogExecutor,
    BacklogItemCreate,
    BacklogItemOut,
    BacklogItemType,
    BacklogItemUpdate,
    BacklogListResponse,
    BacklogPriority,
    BacklogReorderRequest,
    BacklogStatus,
    UserTasksResponse,
)
from app.services.backlog import (
    build_agent_brief,
    create_backlog_item,
    delete_backlog_item,
    list_backlog_items,
    list_backlog_trash,
    list_user_tasks,
    reorder_backlog_items,
    restore_backlog_item,
    update_backlog_item,
)

router = APIRouter(prefix="/api/v1", tags=["backlog"], responses=COMMON_ERROR_RESPONSES)


@router.get("/users/me/tasks")
async def get_my_tasks(
    current_user: CurrentUserDep,
    session: DbSessionDep,
    project_id: Annotated[str | None, Query(max_length=64)] = None,
    status_filter: Annotated[BacklogStatus | None, Query(alias="status")] = None,
    priority: Annotated[BacklogPriority | None, Query()] = None,
    sprint_id: Annotated[str | None, Query(max_length=64)] = None,
    due: Literal["overdue", "week", "none"] | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> UserTasksResponse:
    """Возвращает назначенные пользователю задачи по всем активным проектам без дублей."""
    return await list_user_tasks(
        session=session,
        user_id=current_user.id,
        project_id=project_id,
        status=status_filter,
        priority=priority,
        sprint_id=sprint_id,
        due=due,
        limit=limit,
        offset=offset,
    )


@router.get("/projects/{project_id}/backlog-trash")
async def get_backlog_trash(
    project_id: str, current_user: CurrentUserDep, session: DbSessionDep
) -> list[dict[str, str]]:
    """Возвращает удалённые задачи участникам проекта."""
    return await list_backlog_trash(session, project_id, current_user.id)


@router.post("/projects/{project_id}/backlog-trash/{item_id}/restore")
async def post_backlog_restore(
    project_id: str, item_id: str, current_user: CurrentUserDep, session_factory: SessionFactoryDep
) -> BacklogItemOut:
    """Восстанавливает удалённую задачу в активный проект."""
    return await restore_backlog_item(session_factory, project_id, current_user.id, item_id)


@router.get("/projects/{project_id}/backlog")
async def get_backlog_items(
    project_id: str,
    current_user: CurrentUserDep,
    session: DbSessionDep,
    q: Annotated[str | None, Query(max_length=200)] = None,
    item_type: Annotated[BacklogItemType | None, Query(alias="type")] = None,
    priority: Annotated[BacklogPriority | None, Query()] = None,
    status: Annotated[BacklogStatus | None, Query()] = None,
    assignee_user_id: Annotated[str | None, Query(max_length=64)] = None,
    executor: Annotated[BacklogExecutor | None, Query()] = None,
) -> BacklogListResponse:
    """Возвращает список задач бэклога проекта с фильтрацией и текущей версией списка."""
    return await list_backlog_items(
        session=session,
        project_id=project_id,
        user_id=current_user.id,
        q=q,
        item_type=item_type,
        priority=priority,
        status=status,
        assignee_user_id=assignee_user_id,
        executor=executor,
    )


@router.post("/projects/{project_id}/backlog", status_code=status.HTTP_201_CREATED)
async def post_backlog_item(
    project_id: str,
    payload: BacklogItemCreate,
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
) -> BacklogItemOut:
    """Создаёт новую карточку бэклога и увеличивает backlog_version проекта."""
    return await create_backlog_item(
        session_factory=session_factory,
        project_id=project_id,
        user_id=current_user.id,
        payload=payload,
        settings=settings,
    )


@router.post("/projects/{project_id}/backlog/reorder")
async def post_backlog_reorder(
    project_id: str,
    payload: BacklogReorderRequest,
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> BacklogListResponse:
    """Атомарно меняет порядок карточек бэклога с проверкой backlog_version."""
    return await reorder_backlog_items(
        session_factory=session_factory,
        project_id=project_id,
        user_id=current_user.id,
        payload=payload,
    )


@router.patch("/projects/{project_id}/backlog/{item_id}")
async def patch_backlog_item(
    project_id: str,
    item_id: str,
    payload: BacklogItemUpdate,
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> BacklogItemOut:
    """Частично обновляет задачу бэклога с проверкой expected_version."""
    return await update_backlog_item(
        session_factory=session_factory,
        project_id=project_id,
        user_id=current_user.id,
        item_id=item_id,
        payload=payload,
    )


@router.delete("/projects/{project_id}/backlog/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_backlog_item(
    project_id: str,
    item_id: str,
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
    expected_version: Annotated[int | None, Query(ge=1)] = None,
) -> Response:
    """Удаляет задачу бэклога и нормализует позиции оставшихся карточек."""
    await delete_backlog_item(
        session_factory=session_factory,
        project_id=project_id,
        user_id=current_user.id,
        item_id=item_id,
        expected_version=expected_version,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/projects/{project_id}/backlog/{item_id}/agent-brief")
async def post_backlog_agent_brief(
    project_id: str,
    item_id: str,
    current_user: CurrentUserDep,
    session: DbSessionDep,
) -> AgentBriefOut:
    """Формирует детерминированное ТЗ по задаче бэклога без вызова LLM."""
    return await build_agent_brief(
        session=session,
        project_id=project_id,
        user_id=current_user.id,
        item_id=item_id,
    )
