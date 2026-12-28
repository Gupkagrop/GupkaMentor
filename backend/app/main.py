"""Точка входа FastAPI и фабрика приложения GupkaMentor."""

import asyncio
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.routing import APIRoute

from app.api.v1 import (
    admin,
    admin_llm,
    announcements,
    approvals,
    artifacts,
    auth,
    backlog,
    chat,
    dialogs,
    discussion,
    drafts,
    email_codes,
    feedback,
    health,
    materials,
    members,
    memory,
    personal_shares,
    project_invites,
    projects,
    search,
    shares,
    sprints,
    team_reviews,
    workspace,
)
from app.config import Settings, get_settings
from app.core.concurrency import RuntimeLocks
from app.core.errors import (
    COMMON_ERROR_RESPONSES,
    BodySizeLimitMiddleware,
    register_exception_handlers,
)
from app.core.frontend_serving import mount_frontend_dist
from app.core.logging import configure_logging
from app.core.maintenance import MaintenanceMiddleware
from app.core.rate_limit import RateLimiter
from app.core.security_headers import SecurityHeadersMiddleware
from app.llm.base import ChatTransport
from app.llm.registry import build_llm_transport
from app.services.quotas import (
    KEY_MAINTENANCE_MESSAGE,
    KEY_MAINTENANCE_MODE,
    get_runtime_value,
)
from app.storage.database import (
    begin_immediate,
    configure_sqlite_wal,
    create_engine_and_factory,
    init_db,
    reap_stale_runs,
)


def _generate_unique_id(route: APIRoute) -> str:
    """Формирует стабильный operationId для автогенерации OpenAPI-клиента."""
    if route.tags:
        return f"{route.tags[0]}_{route.name}"
    return route.name


def create_app(
    settings: Settings | None = None,
    extra_routers: Sequence[APIRouter] = (),
    llm_provider: ChatTransport | None = None,
) -> FastAPI:
    """Создаёт и настраивает экземпляр FastAPI с SQLite WAL, CORS и обработчиками ошибок."""
    resolved_settings = settings or get_settings()
    is_prod = resolved_settings.llm_env == "prod"
    engine, session_factory = create_engine_and_factory(resolved_settings.database_url)

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI) -> AsyncIterator[None]:
        try:
            configure_logging(log_format=resolved_settings.log_format)
            if is_prod:
                # В prod схемой БД управляет Alembic до старта приложения; create_all() запрещён.
                await configure_sqlite_wal(app_instance.state.engine)
            else:
                await init_db(app_instance.state.engine)
            async with begin_immediate(app_instance.state.session_factory) as session:
                # При запуске 1 воркера все running от прошлого процесса считаются прерванными.
                await reap_stale_runs(session, stale_seconds=0)
                is_maint = bool(await get_runtime_value(session, KEY_MAINTENANCE_MODE, False))
                maint_msg = await get_runtime_value(session, KEY_MAINTENANCE_MESSAGE, None)
                app_instance.state.maintenance_state = (
                    is_maint,
                    maint_msg if isinstance(maint_msg, str) else None,
                )
            yield
        finally:
            try:
                while app_instance.state.locks.shielded_tasks:
                    await asyncio.gather(
                        *list(app_instance.state.locks.shielded_tasks),
                        return_exceptions=True,
                    )
            finally:
                try:
                    await app_instance.state.llm_provider.aclose()
                finally:
                    await app_instance.state.engine.dispose()

    app_instance = FastAPI(
        title="GupkaMentor API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None if is_prod else "/docs",
        redoc_url=None if is_prod else "/redoc",
        openapi_url=None if is_prod else "/openapi.json",
        # Отключаем OTel-логирование в FastAPI 0.165.1 из-за несовместимого вызова
        # opentelemetry._logs.get_logger с позиционными аргументами в opentelemetry-api 1.46.0.
        telemetry={"logs": False},
        # Лимит тела запроса задаётся через BodySizeLimitMiddleware ниже, чтобы 413
        # возвращал единый JSON ErrorResponse вместо PlainTextResponse из Starlette.
        max_body_size=None,
        generate_unique_id_function=_generate_unique_id,
        responses=COMMON_ERROR_RESPONSES,
    )
    app_instance.state.settings = resolved_settings
    app_instance.state.engine = engine
    app_instance.state.session_factory = session_factory
    app_instance.state.locks = RuntimeLocks(
        argon2_semaphore=asyncio.Semaphore(resolved_settings.auth_argon2_max_concurrency)
    )
    app_instance.state.rate_limiter = RateLimiter()
    app_instance.state.maintenance_state = (False, None)
    if llm_provider is None:
        app_instance.state.llm_provider = build_llm_transport(resolved_settings)
    else:
        app_instance.state.llm_provider = llm_provider

    # Порядок add_middleware (LIFO): BodySizeLimitMiddleware внутри, затем CORSMiddleware,
    # а SecurityHeadersMiddleware добавляется последним (снаружи всех), чтобы заголовки
    # безопасности и CORS попадали на 413/404/422/429 ответы без потери CORS-заголовков.
    app_instance.add_middleware(
        BodySizeLimitMiddleware,
        max_body_size=resolved_settings.max_body_size_bytes,
        import_max_body_size=resolved_settings.max_import_file_bytes + 65536,
    )
    app_instance.add_middleware(MaintenanceMiddleware)
    app_instance.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Retry-After"],
    )
    app_instance.add_middleware(SecurityHeadersMiddleware, docs_enabled=not is_prod)
    register_exception_handlers(app_instance, resolved_settings.cors_origin_list)

    for router in (
        health.router,
        auth.router,
        email_codes.router,
        admin.router,
        admin_llm.router,
        announcements.router,
        feedback.router,
        shares.router,
        personal_shares.router,
        approvals.router,
        projects.router,
        search.router,
        members.router,
        discussion.router,
        project_invites.router,
        workspace.router,
        materials.router,
        memory.router,
        artifacts.router,
        backlog.router,
        sprints.router,
        team_reviews.router,
        dialogs.router,
        drafts.router,
        chat.router,
    ):
        app_instance.include_router(router)
    for extra_router in extra_routers:
        app_instance.include_router(extra_router)

    mount_frontend_dist(app_instance, resolved_settings)

    return app_instance


def __getattr__(name: str) -> FastAPI:
    """Лениво создаёт app при обращении ASGI-сервера к app.main:app."""
    if name == "app":
        instance = create_app()
        globals()["app"] = instance
        return instance
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
