"""ASGI-middleware режима обслуживания: 503 на не-админские мутации без обхода авторизации."""

from __future__ import annotations

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.errors import ErrorDetail, ErrorResponse

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_EXEMPT_EXACT_PATHS = frozenset({"/api/v1/health", "/api/v1/auth/login", "/api/v1/auth/logout"})
_ADMIN_PREFIX = "/api/v1/admin/"
_DEFAULT_MAINTENANCE_MESSAGE = "Платформа временно на техническом обслуживании. Попробуйте позже."


def resolve_maintenance_state(state: object) -> tuple[bool, str | None]:
    """Возвращает (включён ли режим обслуживания, сообщение для пользователя)."""
    maint_state = getattr(state, "maintenance_state", (False, None))
    is_enabled = bool(maint_state[0]) if isinstance(maint_state, tuple) else False
    if not is_enabled:
        return False, None
    custom_msg = maint_state[1] if isinstance(maint_state, tuple) and len(maint_state) > 1 else None
    message = (
        custom_msg.strip()
        if isinstance(custom_msg, str) and custom_msg.strip()
        else _DEFAULT_MAINTENANCE_MESSAGE
    )
    return True, message


class MaintenanceMiddleware:
    """Блокирует обычные изменения (503) по in-memory состоянию app.state.maintenance_state."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method", "GET")).upper()
        if method in _SAFE_METHODS:
            await self.app(scope, receive, send)
            return

        path = str(scope.get("path", ""))
        if path in _EXEMPT_EXACT_PATHS or path == "/api/v1/admin" or path.startswith(_ADMIN_PREFIX):
            # Авторизация на /api/v1/admin/* выполняется штатно через AdminDep.
            await self.app(scope, receive, send)
            return

        app_state = scope.get("app")
        state = getattr(app_state, "state", None)
        is_enabled, message = resolve_maintenance_state(state)
        if not is_enabled:
            await self.app(scope, receive, send)
            return

        payload = ErrorResponse(
            error=ErrorDetail(
                code="MAINTENANCE_MODE", message=message or _DEFAULT_MAINTENANCE_MESSAGE
            )
        ).model_dump()
        response = JSONResponse(
            status_code=503,
            content=payload,
            headers={"Retry-After": "60", "Cache-Control": "no-store"},
        )
        await response(scope, receive, send)
