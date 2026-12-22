"""Маршруты списка, добавления, обновления и файлового импорта материалов проекта."""

from typing import Annotated

from fastapi import APIRouter, File, Form, Query, Request, UploadFile, status

from app.api.deps import DbSessionDep, RateLimiterDep, SessionFactoryDep, SettingsDep
from app.core.errors import COMMON_ERROR_RESPONSES, AppError
from app.core.rate_limit import extract_client_ip
from app.core.security import CurrentUserDep
from app.schemas.material import (
    MaterialCreate,
    MaterialImportOut,
    MaterialKind,
    MaterialOut,
    MaterialStatus,
    MaterialUpdate,
)
from app.services.file_import import import_material_file
from app.services.material import create_material, list_materials, update_material

router = APIRouter(
    prefix="/api/v1/projects/{project_id}/materials",
    tags=["materials"],
    responses=COMMON_ERROR_RESPONSES,
)

_IMPORT_RATE_LIMIT_PER_MIN = 30


@router.get("")
async def get_materials(
    project_id: str,
    current_user: CurrentUserDep,
    session: DbSessionDep,
    limit: Annotated[int | None, Query(ge=1, le=200)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[MaterialOut]:
    """Возвращает список материалов проекта в порядке создания (с опциональной пагинацией)."""
    return await list_materials(
        session=session,
        project_id=project_id,
        owner_id=current_user.id,
        limit=limit,
        offset=offset,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
async def post_material(
    project_id: str,
    payload: MaterialCreate,
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
) -> MaterialOut:
    """Добавляет заметку или интервью и присваивает монотонный код Mxx/Rxx."""
    return await create_material(
        session_factory=session_factory,
        project_id=project_id,
        owner_id=current_user.id,
        payload=payload,
        settings=settings,
    )


@router.post("/import", status_code=status.HTTP_201_CREATED)
async def post_material_import(
    project_id: str,
    request: Request,
    file: Annotated[UploadFile, File()],
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
    rate_limiter: RateLimiterDep,
    title: Annotated[str | None, Form()] = None,
    kind: Annotated[MaterialKind, Form()] = "note",
    status_value: Annotated[MaterialStatus, Form(alias="status")] = "conducted",
    plan_action_ref: Annotated[str | None, Form()] = None,
    redact_pii_flag: Annotated[bool, Form(alias="redact_pii")] = False,
) -> MaterialImportOut:
    """Импортирует материал из файла (.md/.txt/.pdf/.docx) с проверкой размера и PII."""
    rate_limiter.check_ip_limit(
        "material_import",
        extract_client_ip(request),
        _IMPORT_RATE_LIMIT_PER_MIN,
        enabled=settings.rate_limit_enabled,
    )
    try:
        raw_bytes = await file.read(settings.max_import_file_bytes + 1)
    finally:
        await file.close()

    if len(raw_bytes) > settings.max_import_file_bytes:
        raise AppError(
            code="PAYLOAD_TOO_LARGE",
            message="Размер загружаемого файла превышает допустимый лимит",
            status_code=413,
        )

    return await import_material_file(
        session_factory=session_factory,
        settings=settings,
        project_id=project_id,
        owner_id=current_user.id,
        filename=file.filename or "",
        raw_bytes=raw_bytes,
        title=title,
        kind=kind,
        status=status_value,
        plan_action_ref=plan_action_ref,
        redact_pii_on_import=redact_pii_flag,
    )


@router.patch("/{material_id}")
async def patch_material(
    project_id: str,
    material_id: str,
    payload: MaterialUpdate,
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> MaterialOut:
    """Частично обновляет метаданные, статус проведения или текст материала."""
    return await update_material(
        session_factory=session_factory,
        project_id=project_id,
        owner_id=current_user.id,
        material_id=material_id,
        payload=payload,
    )
