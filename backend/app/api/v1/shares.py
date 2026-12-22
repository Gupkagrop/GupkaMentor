"""Маршруты настройки публичной витрины проекта и анонимного чтения /public/share/{token}."""

from fastapi import APIRouter, Request, Response, status

from app.api.deps import DbSessionDep, RateLimiterDep, SessionFactoryDep, SettingsDep
from app.core.errors import COMMON_ERROR_RESPONSES
from app.core.rate_limit import extract_client_ip
from app.core.security import CurrentUserDep
from app.services.shares import (
    ProjectShareConfigOut,
    ProjectShareUpsertRequest,
    PublicShareOut,
    get_project_share_config,
    get_public_share_snapshot,
    revoke_project_share,
    upsert_project_share,
)

router = APIRouter(prefix="/api/v1", tags=["shares"], responses=COMMON_ERROR_RESPONSES)

_PUBLIC_SHARE_RATE_LIMIT_PER_MIN = 60


@router.get("/projects/{project_id}/share")
async def get_share_config(
    project_id: str,
    current_user: CurrentUserDep,
    session: DbSessionDep,
) -> ProjectShareConfigOut:
    """Возвращает текущие настройки публичной витрины (только владелец)."""
    return await get_project_share_config(session, project_id, current_user.id)


@router.put("/projects/{project_id}/share")
async def put_share_config(
    project_id: str,
    payload: ProjectShareUpsertRequest,
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> ProjectShareConfigOut:
    """Создаёт, обновляет или ротирует публичную ссылку витрины (только владелец)."""
    return await upsert_project_share(session_factory, project_id, current_user.id, payload)


@router.delete("/projects/{project_id}/share", status_code=status.HTTP_204_NO_CONTENT)
async def delete_share_config(
    project_id: str,
    current_user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> Response:
    """Отзывает публичную ссылку проекта (только владелец)."""
    await revoke_project_share(session_factory, project_id, current_user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/public/share/{token}")
async def get_public_share(
    token: str,
    request: Request,
    response: Response,
    session: DbSessionDep,
    rate_limiter: RateLimiterDep,
    settings: SettingsDep,
) -> PublicShareOut:
    """Отдаёт 0 PII снимок публичной витрины (без авторизации, 60 req/min/IP)."""
    rate_limiter.check_ip_limit(
        "public_share",
        extract_client_ip(request),
        _PUBLIC_SHARE_RATE_LIMIT_PER_MIN,
        enabled=settings.rate_limit_enabled,
    )
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return await get_public_share_snapshot(session, token)
