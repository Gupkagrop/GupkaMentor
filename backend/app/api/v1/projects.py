"""Маршруты управления проектами, анкетой онбординга и обзором прогресса."""

import json
from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from app.api.deps import DbSessionDep, SessionFactoryDep, SettingsDep
from app.core.errors import COMMON_ERROR_RESPONSES
from app.core.security import CurrentUserDep
from app.schemas.project import (
    OnboardingPayload,
    ProjectCreate,
    ProjectOut,
    ProjectOverviewOut,
    ProjectRecapOut,
    ProjectUpdate,
)
from app.services.project import (
    create_project,
    get_project,
    get_project_overview,
    get_project_recap,
    list_projects,
    open_demo_project,
    update_onboarding,
    update_project,
)
from app.services.project_export import (
    ExportFormat,
    build_export_filename,
    build_project_json_payload,
    build_project_zip_bytes,
    load_project_export_bundle,
    render_project_markdown,
)

router = APIRouter(prefix="/api/v1/projects", tags=["projects"], responses=COMMON_ERROR_RESPONSES)


@router.get("")
async def get_projects(
    current_user: CurrentUserDep,
    session: DbSessionDep,
) -> list[ProjectOut]:
    """Возвращает список проектов текущего пользователя."""
    return await list_projects(session=session, owner_id=current_user.id)


@router.post("", status_code=status.HTTP_201_CREATED)
async def post_project(
    payload: ProjectCreate,
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
) -> ProjectOut:
    """Создаёт проект и общий чат по умолчанию."""
    return await create_project(
        session_factory=session_factory,
        owner_id=current_user.id,
        payload=payload,
        settings=settings,
    )


@router.get("/{project_id}")
async def get_project_detail(
    project_id: str,
    current_user: CurrentUserDep,
    session: DbSessionDep,
) -> ProjectOut:
    """Возвращает детальную информацию о проекте текущего пользователя."""
    return await get_project(session=session, project_id=project_id, owner_id=current_user.id)


@router.post("/demo")
async def post_demo_project(
    user: CurrentUserDep, factory: SessionFactoryDep, settings: SettingsDep
) -> ProjectOut:
    return await open_demo_project(factory, user.id, settings)


@router.patch("/{project_id}")
async def patch_project(
    project_id: str,
    payload: ProjectUpdate,
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> ProjectOut:
    """Частично обновляет название и/или описание проекта."""
    return await update_project(
        session_factory=session_factory,
        project_id=project_id,
        owner_id=current_user.id,
        payload=payload,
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


@router.get(
    "/{project_id}/export",
    responses={
        200: {
            "description": "Обезличенный экспорт проекта (markdown, json или zip)",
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
    """Экспортирует обезличенный снимок проекта в формате markdown, json или zip."""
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
    return Response(
        content=render_project_markdown(bundle).encode("utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers=headers,
    )
