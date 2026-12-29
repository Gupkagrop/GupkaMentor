"""Маршруты управления проектами, жизненным циклом, сводкой hub, пульсом и экспортом."""

import json
from typing import Annotated

from fastapi import APIRouter, Query, Response, status
from pydantic import BaseModel

from app.api.deps import DbSessionDep, SessionFactoryDep, SettingsDep
from app.core.errors import COMMON_ERROR_RESPONSES
from app.core.security import CurrentUserDep
from app.schemas.artifact import ArtifactModule, ArtifactOut
from app.schemas.backlog import BacklogListResponse
from app.schemas.material import MaterialOut
from app.schemas.membership import ProjectMemberOut
from app.schemas.project import (
    OnboardingPayload,
    ProjectCreate,
    ProjectDeleteRequest,
    ProjectDuplicateRequest,
    ProjectOpenOut,
    ProjectOut,
    ProjectOverviewOut,
    ProjectPulseOut,
    ProjectRecapOut,
    ProjectScope,
    ProjectsHubOut,
    ProjectTemplateOut,
    ProjectUpdate,
)
from app.schemas.team_review import TeamReviewOut
from app.services.artifact import list_project_artifacts
from app.services.backlog import list_backlog_items
from app.services.material import list_materials
from app.services.membership import list_project_members
from app.services.project import (
    archive_project,
    create_project,
    delete_project,
    duplicate_project,
    get_project,
    get_project_overview,
    get_project_pulse,
    get_project_recap,
    get_projects_hub,
    list_projects,
    mark_project_opened,
    open_demo_project,
    unarchive_project,
    update_onboarding,
    update_project,
)
from app.services.project_export import (
    ExportFormat,
    build_export_filename,
    build_project_json_payload,
    build_project_zip_bytes,
    load_project_export_bundle,
    render_project_agent_spec,
    render_project_markdown,
)
from app.services.project_templates import list_project_templates
from app.services.team_review import list_team_reviews
from app.services.timeline import (
    ProjectEventType,
    ProjectTimelineOut,
    RecentAction,
    list_project_timeline,
    recent_actions,
)
from app.storage.database import begin_read_snapshot

router = APIRouter(prefix="/api/v1/projects", tags=["projects"], responses=COMMON_ERROR_RESPONSES)


class WorkspaceResourcesOut(BaseModel):
    artifacts: dict[ArtifactModule, ArtifactOut]
    backlog: BacklogListResponse
    materials: list[MaterialOut]
    members: list[ProjectMemberOut]
    reviews: list[TeamReviewOut]


@router.get("/{project_id}/workspace-resources")
async def get_workspace_resources(
    project_id: str, user: CurrentUserDep, session_factory: SessionFactoryDep
) -> WorkspaceResourcesOut:
    """Возвращает данные редакторов и команды из одного снимка чтения."""
    async with begin_read_snapshot(session_factory) as session:
        return WorkspaceResourcesOut(
            artifacts=await list_project_artifacts(session, project_id, user.id),
            backlog=await list_backlog_items(session, project_id, user.id),
            materials=await list_materials(session, project_id, user.id),
            members=await list_project_members(session, project_id, user.id),
            reviews=await list_team_reviews(session, project_id, user.id),
        )


@router.get("")
async def get_projects(
    current_user: CurrentUserDep,
    session: DbSessionDep,
    scope: Annotated[ProjectScope, Query()] = "active",
) -> list[ProjectOut]:
    """Возвращает список проектов текущего пользователя (по умолчанию только активные)."""
    return await list_projects(session=session, owner_id=current_user.id, scope=scope)


@router.post("", status_code=status.HTTP_201_CREATED)
async def post_project(
    payload: ProjectCreate,
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
) -> ProjectOut:
    """Создаёт проект (опционально из шаблона) и общий чат по умолчанию."""
    return await create_project(
        session_factory=session_factory,
        owner_id=current_user.id,
        payload=payload,
        settings=settings,
    )


# Статические пути регистрируются строго до параметрического /{project_id}.
@router.get("/templates")
async def get_project_templates() -> list[ProjectTemplateOut]:
    """Возвращает каталог стартовых шаблонов проектов."""
    return list_project_templates()


@router.get("/recent-actions")
async def read_recent_actions(
    current_user: CurrentUserDep, session: DbSessionDep
) -> list[RecentAction]:
    """Последние личные действия в доступных проектах."""
    return await recent_actions(session, current_user.id)


@router.get("/hub")
async def get_hub(
    current_user: CurrentUserDep,
    session: DbSessionDep,
) -> ProjectsHubOut:
    """Возвращает агрегированную сводку рабочего центра /dashboard."""
    return await get_projects_hub(session=session, user_id=current_user.id)


@router.post("/demo")
async def post_demo_project(
    user: CurrentUserDep, factory: SessionFactoryDep, settings: SettingsDep, filled: bool = False
) -> ProjectOut:
    return await open_demo_project(factory, user.id, settings, filled=filled)


@router.get("/{project_id}")
async def get_project_detail(
    project_id: str,
    current_user: CurrentUserDep,
    session: DbSessionDep,
) -> ProjectOut:
    """Возвращает детальную информацию о проекте текущего пользователя."""
    return await get_project(session=session, project_id=project_id, owner_id=current_user.id)


@router.patch("/{project_id}")
async def patch_project(
    project_id: str,
    payload: ProjectUpdate,
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> ProjectOut:
    """Частично обновляет название и/или описание активного проекта."""
    return await update_project(
        session_factory=session_factory,
        project_id=project_id,
        owner_id=current_user.id,
        payload=payload,
    )


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def remove_project(
    project_id: str,
    payload: ProjectDeleteRequest,
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> None:
    """Безвозвратно удаляет проект (владелец, точное совпадение confirm_title)."""
    await delete_project(
        session_factory=session_factory,
        project_id=project_id,
        user_id=current_user.id,
        confirm_title=payload.confirm_title,
    )


@router.post("/{project_id}/open")
async def post_project_open(
    project_id: str,
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> ProjectOpenOut:
    """Явно отмечает последнее открытие активного проекта текущим участником."""
    return await mark_project_opened(
        session_factory=session_factory,
        project_id=project_id,
        user_id=current_user.id,
    )


@router.post("/{project_id}/archive")
async def post_project_archive(
    project_id: str,
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
) -> ProjectOut:
    """Переводит проект в архивный режим только для чтения (только владелец)."""
    return await archive_project(
        session_factory=session_factory,
        project_id=project_id,
        user_id=current_user.id,
        settings=settings,
    )


@router.post("/{project_id}/unarchive")
async def post_project_unarchive(
    project_id: str,
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
) -> ProjectOut:
    """Восстанавливает проект из архива (только владелец, с проверкой квоты активных)."""
    return await unarchive_project(
        session_factory=session_factory,
        project_id=project_id,
        user_id=current_user.id,
        settings=settings,
    )


@router.post("/{project_id}/duplicate", status_code=status.HTTP_201_CREATED)
async def post_project_duplicate(
    project_id: str,
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
    payload: ProjectDuplicateRequest | None = None,
) -> ProjectOut:
    """Создаёт активную копию проекта (онбординг, артефакты v1 и задачи todo)."""
    return await duplicate_project(
        session_factory=session_factory,
        project_id=project_id,
        user_id=current_user.id,
        payload=payload or ProjectDuplicateRequest(),
        settings=settings,
    )


@router.put("/{project_id}/onboarding")
async def put_onboarding(
    project_id: str,
    payload: OnboardingPayload,
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> ProjectOut:
    """Сохраняет ответы онбординга и отмечает анкету пройденной."""
    return await update_onboarding(
        session_factory=session_factory,
        project_id=project_id,
        owner_id=current_user.id,
        payload=payload,
    )


@router.get("/{project_id}/overview")
async def get_overview(
    project_id: str,
    current_user: CurrentUserDep,
    session: DbSessionDep,
) -> ProjectOverviewOut:
    """Возвращает прогресс трёх фаз PDLC и рекомендованный следующий шаг."""
    return await get_project_overview(
        session=session,
        project_id=project_id,
        owner_id=current_user.id,
    )


@router.get("/{project_id}/recap")
async def get_recap(
    project_id: str,
    current_user: CurrentUserDep,
    session: DbSessionDep,
) -> ProjectRecapOut:
    """Возвращает персональную сводку «Что изменилось для меня» для участника проекта."""
    return await get_project_recap(
        session=session,
        project_id=project_id,
        user_id=current_user.id,
    )


@router.get("/{project_id}/pulse")
async def get_pulse(
    project_id: str,
    current_user: CurrentUserDep,
    session: DbSessionDep,
) -> ProjectPulseOut:
    """Возвращает пульс качества доказательств, обязательств ретро и готовности задач."""
    return await get_project_pulse(
        session=session,
        project_id=project_id,
        user_id=current_user.id,
    )


@router.get("/{project_id}/timeline")
async def get_timeline(
    project_id: str,
    current_user: CurrentUserDep,
    session: DbSessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: Annotated[str | None, Query(max_length=256)] = None,
    event_type: ProjectEventType | None = None,
) -> ProjectTimelineOut:
    """Возвращает подтверждённые вехи проекта с курсорной пагинацией (0 PII)."""
    return await list_project_timeline(
        session=session,
        project_id=project_id,
        user_id=current_user.id,
        limit=limit,
        cursor=cursor,
        event_type=event_type,
    )


@router.get(
    "/{project_id}/export",
    responses={
        200: {
            "description": "Обезличенный экспорт проекта (markdown, json, zip или agent_spec)",
            "content": {
                "text/markdown": {"schema": {"type": "string"}},
                "application/json": {"schema": {"type": "object"}},
                "application/zip": {"schema": {"type": "string", "format": "binary"}},
            },
        }
    },
)
async def export_project(
    project_id: str,
    current_user: CurrentUserDep,
    session: DbSessionDep,
    export_format: Annotated[ExportFormat, Query(alias="format")] = "markdown",
) -> Response:
    """Экспортирует обезличенный снимок проекта (markdown, json, zip или agent_spec)."""
    bundle = await load_project_export_bundle(session, project_id, current_user.id)
    filename = build_export_filename(bundle.project, export_format)
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}

    if export_format == "json":
        payload = json.dumps(build_project_json_payload(bundle), ensure_ascii=False, indent=2)
        return Response(
            content=payload.encode("utf-8"),
            media_type="application/json; charset=utf-8",
            headers=headers,
        )
    if export_format == "zip":
        return Response(
            content=build_project_zip_bytes(bundle),
            media_type="application/zip",
            headers=headers,
        )
    if export_format == "agent_spec":
        return Response(
            content=render_project_agent_spec(bundle).encode("utf-8"),
            media_type="text/markdown; charset=utf-8",
            headers=headers,
        )
    return Response(
        content=render_project_markdown(bundle).encode("utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers=headers,
    )
