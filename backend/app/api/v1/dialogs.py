"""Маршруты диалогов с ИИ-тренером, ленивого first-message, SSE-стриминга и BYOK."""

import asyncio
import contextlib
from collections.abc import AsyncIterable, Callable, Coroutine
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel

from app.api.deps import (
    DbSessionDep,
    LocksDep,
    RateLimiterDep,
    SessionFactoryDep,
    SettingsDep,
)
from app.api.disconnect import (
    DISCONNECT_POLL_INTERVAL_S,
    is_client_disconnected,
    run_with_disconnect_cancel,
)
from app.api.v1.stream_errors import retry_hint
from app.core.errors import COMMON_ERROR_RESPONSES, AppError
from app.core.logging import SecretRedactingFilter
from app.core.rate_limit import extract_client_ip
from app.core.security import CurrentUserDep
from app.llm.byok import BYOKOverrideDep
from app.llm.catalog import fetch_model_ids
from app.llm.site import (
    SiteModel,
    SiteTurnTransportDep,
    primary_model,
    public_models,
    read_site_configuration,
)
from app.schemas.dialog import (
    DialogCreateRequest,
    DialogDetailOut,
    DialogModule,
    DialogOut,
    FirstMessageRequest,
    SendMessageRequest,
    SendMessageResponse,
)
from app.services import dialog as dialog_service
from app.services import trainer as trainer_service

router = APIRouter(prefix="/api/v1", tags=["dialogs"], responses=COMMON_ERROR_RESPONSES)

_DISCONNECT_POLL_INTERVAL_S = DISCONNECT_POLL_INTERVAL_S
_is_client_disconnected = is_client_disconnected
_run_with_disconnect_cancel = run_with_disconnect_cancel
_SSE_QUEUE_MAXSIZE = 64
_SSE_SENTINEL = object()
_SAFE_SSE_STATUS_CODES = frozenset(
    {
        "LLM_BUSY",
        "LLM_TIMEOUT",
        "LLM_CANCELLED",
        "LLM_REFUSED",
        "LLM_INVALID_JSON",
        "LLM_PROVIDER_ERROR",
        "LLM_INPUT_LIMIT_EXCEEDED",
        "OUTPUT_SECURITY_VIOLATION",
        "SOURCE_NOT_IN_PROJECT",
        "GENERATION_IN_PROGRESS",
        "DIALOG_ALREADY_EXISTS",
        "CLIENT_MESSAGE_ID_CONFLICT",
        "QUOTA_EXCEEDED",
        "AI_DAILY_QUOTA_EXCEEDED",
        "FEATURE_DISABLED",
        "AI_BUDGET_EXCEEDED",
        "NOT_FOUND",
        "FORBIDDEN",
        "VALIDATION_ERROR",
        "BYOK_DISABLED",
        "BYOK_HOST_NOT_ALLOWED",
        "BYOK_INVALID_CONFIG",
    }
)


class LLMConfigOut(BaseModel):
    """Публичная сводка возможностей LLM и режима BYOK (без секретов)."""

    byok_enabled: bool
    byok_allowed_hosts: list[str]
    byok_allow_public_hosts: bool
    default_provider: str
    default_model: str
    site_models: list[SiteModel]


def _enforce_trainer_rate_limit(
    request: Request,
    settings: SettingsDep,
    rate_limiter: RateLimiterDep,
) -> None:
    """Проверяет IP rate limit хода тренера ДО DNS BYOK и ДО старта HTTP 200 SSE-потока."""
    rate_limiter.check_ip_limit(
        "trainer_message",
        extract_client_ip(request),
        settings.trainer_message_rate_limit_per_min,
        enabled=settings.rate_limit_enabled,
    )


_TrainerRateLimitDep = Depends(_enforce_trainer_rate_limit)


def _make_safe_error_event(exc: BaseException) -> ServerSentEvent:
    """Преобразует исключение хода в безопасное SSE error-событие без утечки секретов."""
    if isinstance(exc, AppError):
        safe_code = exc.code if exc.code in _SAFE_SSE_STATUS_CODES else "LLM_PROVIDER_ERROR"
        safe_message = SecretRedactingFilter.redact(exc.message)[:300]
        return ServerSentEvent(
            event="error",
            data={
                "code": safe_code,
                "message": safe_message,
                "status_code": exc.status_code,
                **retry_hint(exc),
            },
        )
    if isinstance(exc, TimeoutError):
        return ServerSentEvent(
            event="error",
            data={
                "code": "LLM_TIMEOUT",
                "message": "Превышено время ожидания ответа ИИ-тренера",
                "status_code": 504,
            },
        )
    return ServerSentEvent(
        event="error",
        data={
            "code": "LLM_PROVIDER_ERROR",
            "message": "Ошибка при выполнении хода ИИ-тренера",
            "status_code": 502,
        },
    )


def _stream_turn_sse(
    *,
    run_coro_factory: Callable[
        [Callable[[dict[str, Any]], asyncio.Future[None] | Coroutine[Any, Any, None]]],
        Coroutine[Any, Any, SendMessageResponse],
    ],
    request: Request | None = None,
) -> AsyncIterable[ServerSentEvent]:
    """Стримит безопасные status/step события и терминальный done/error через SSE."""

    async def _generator() -> AsyncIterable[ServerSentEvent]:
        if request is not None and await is_client_disconnected(request):
            return

        queue: asyncio.Queue[ServerSentEvent | object] = asyncio.Queue(maxsize=_SSE_QUEUE_MAXSIZE)
        terminal_event: ServerSentEvent | None = None
        disconnected = False

        async def _on_event(evt: dict[str, Any]) -> None:
            if evt.get("type") == "status" and evt.get("status") == "thinking":
                return
            evt_type = str(evt.get("type") or "")
            sse_name = "status" if evt_type == "status" else "step"
            # Неблокирующая отправка: при переполнении промежуточный статус просто пропускается.
            with contextlib.suppress(asyncio.QueueFull):
                queue.put_nowait(ServerSentEvent(event=sse_name, data=evt))

        async def _runner_task() -> None:
            nonlocal terminal_event
            try:
                response = await run_coro_factory(_on_event)
                # done публикуется строго после полной валидации и сохранения в БД.
                terminal_event = ServerSentEvent(
                    event="done",
                    data=response.model_dump(mode="json"),
                )
            except asyncio.CancelledError:
                raise
            except BaseException as exc:
                terminal_event = _make_safe_error_event(exc)
            finally:
                while True:
                    try:
                        queue.put_nowait(_SSE_SENTINEL)
                        break
                    except asyncio.QueueFull:
                        with contextlib.suppress(asyncio.QueueEmpty):
                            queue.get_nowait()

        task = asyncio.create_task(_runner_task())
        try:
            yield ServerSentEvent(event="status", data={"type": "status", "status": "thinking"})
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=DISCONNECT_POLL_INTERVAL_S)
                except TimeoutError:
                    if request is not None and await is_client_disconnected(request):
                        disconnected = True
                        break
                    continue
                if item is _SSE_SENTINEL:
                    break
                if isinstance(item, ServerSentEvent):
                    yield item
            if not disconnected:
                await task
                if terminal_event is not None:
                    yield terminal_event
        finally:
            if not task.done():
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task

    return _generator()


@router.get("/llm/config")
async def get_llm_config(
    _user: CurrentUserDep,
    settings: SettingsDep,
    session: DbSessionDep,
) -> LLMConfigOut:
    """Возвращает публичную конфигурацию LLM и статус режима BYOK."""
    config = await read_site_configuration(session)
    provider, model = primary_model(config, settings)
    return LLMConfigOut(
        byok_enabled=settings.byok_enabled,
        byok_allowed_hosts=list(settings.byok_allowed_host_list),
        byok_allow_public_hosts=settings.byok_allow_public_hosts,
        default_provider=provider,
        default_model=model,
        site_models=public_models(config, settings),
    )


def _enforce_model_catalog_limit(
    request: Request,
    settings: SettingsDep,
    rate_limiter: RateLimiterDep,
) -> None:
    rate_limiter.check_ip_limit(
        "byok_models", extract_client_ip(request), 8, enabled=settings.rate_limit_enabled
    )


@router.post("/llm/byok/models", dependencies=[Depends(_enforce_model_catalog_limit)])
async def list_byok_models(byok: BYOKOverrideDep) -> list[str]:
    """Запрашивает список моделей по пользовательскому ключу без его сохранения."""
    if byok is None:
        raise AppError("BYOK_INVALID_CONFIG", "Введите адрес API и ключ провайдера", 400)
    return await fetch_model_ids(byok)


@router.get("/projects/{project_id}/dialogs")
async def list_project_dialogs(
    project_id: str,
    user: CurrentUserDep,
    session: DbSessionDep,
) -> list[DialogOut]:
    """Возвращает список диалогов проекта в порядке последней активности."""
    return await dialog_service.list_dialogs(session, project_id, user.id)


@router.post("/projects/{project_id}/dialogs", status_code=status.HTTP_201_CREATED)
async def create_project_dialog(
    project_id: str,
    payload: DialogCreateRequest,
    user: CurrentUserDep,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
) -> DialogOut:
    """Создаёт новый диалог с ИИ-тренером в проекте."""
    return await dialog_service.create_dialog(
        session_factory,
        project_id,
        user.id,
        payload,
        settings=settings,
    )


@router.get("/projects/{project_id}/dialogs/{dialog_id}")
async def get_project_dialog_detail(
    project_id: str,
    dialog_id: str,
    user: CurrentUserDep,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
    limit: Annotated[int | None, Query(ge=1, le=200)] = None,
    before: Annotated[str | None, Query(max_length=100)] = None,
    q: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
    ids: Annotated[
        list[Annotated[str, Query(min_length=1, max_length=100)]] | None, Query(max_length=100)
    ] = None,
) -> DialogDetailOut:
    """Возвращает историю ходов диалога из снимка чтения с учётом протухания running."""
    return await dialog_service.get_dialog_detail(
        session_factory,
        project_id,
        user.id,
        dialog_id,
        stale_run_seconds=settings.stale_run_seconds,
        limit=limit,
        before=before,
        q=q,
        ids=ids,
    )


@router.get("/projects/{project_id}/modules/{module}/dialog")
async def get_or_create_project_module_dialog(
    project_id: str,
    module: DialogModule,
    user: CurrentUserDep,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
) -> DialogOut:
    """Возвращает существующий или создаёт новый диалог для выбранного модуля."""
    return await dialog_service.get_or_create_module_dialog(
        session_factory,
        project_id,
        user.id,
        module,
        settings=settings,
    )


@router.post(
    "/projects/{project_id}/dialogs/first-message",
    dependencies=[_TrainerRateLimitDep],
)
async def send_first_dialog_message(
    project_id: str,
    request: Request,
    payload: FirstMessageRequest,
    user: CurrentUserDep,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
    locks: LocksDep,
    llm_provider: SiteTurnTransportDep,
) -> SendMessageResponse:
    """Атомарно создаёт диалог (320:3) и выполняет первый ход ИИ-тренера."""

    async def _execute() -> SendMessageResponse:
        return await trainer_service.send_first_message(
            session_factory=session_factory,
            settings=settings,
            locks=locks,
            llm_provider=llm_provider,
            project_id=project_id,
            owner_id=user.id,
            payload=payload,
        )

    return await _run_with_disconnect_cancel(request, _execute())


@router.post(
    "/projects/{project_id}/dialogs/first-message/stream",
    response_class=EventSourceResponse,
    dependencies=[_TrainerRateLimitDep],
)
async def stream_first_dialog_message(
    project_id: str,
    request: Request,
    payload: FirstMessageRequest,
    user: CurrentUserDep,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
    locks: LocksDep,
    llm_provider: SiteTurnTransportDep,
) -> AsyncIterable[ServerSentEvent]:
    """Атомарно создаёт диалог и стримит безопасные шаги первого хода ИИ-тренера (SSE)."""

    async def _run(
        on_event: Callable[[dict[str, Any]], asyncio.Future[None] | Coroutine[Any, Any, None]],
    ) -> SendMessageResponse:
        return await trainer_service.send_first_message(
            session_factory=session_factory,
            settings=settings,
            locks=locks,
            llm_provider=llm_provider,
            project_id=project_id,
            owner_id=user.id,
            payload=payload,
            on_event=on_event,
        )

    async for event in _stream_turn_sse(run_coro_factory=_run, request=request):
        yield event


@router.post(
    "/projects/{project_id}/dialogs/{dialog_id}/messages",
    dependencies=[_TrainerRateLimitDep],
)
async def send_dialog_message(
    project_id: str,
    dialog_id: str,
    request: Request,
    payload: SendMessageRequest,
    user: CurrentUserDep,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
    locks: LocksDep,
    llm_provider: SiteTurnTransportDep,
) -> SendMessageResponse:
    """Отправляет сообщение ИИ-тренеру и возвращает ответ с шагами агента и черновиком."""

    async def _execute() -> SendMessageResponse:
        return await trainer_service.send_message(
            session_factory=session_factory,
            settings=settings,
            locks=locks,
            llm_provider=llm_provider,
            project_id=project_id,
            owner_id=user.id,
            dialog_id=dialog_id,
            payload=payload,
        )

    return await _run_with_disconnect_cancel(request, _execute())


@router.post(
    "/projects/{project_id}/dialogs/{dialog_id}/messages/stream",
    response_class=EventSourceResponse,
    dependencies=[_TrainerRateLimitDep],
)
async def stream_dialog_message(
    project_id: str,
    dialog_id: str,
    request: Request,
    payload: SendMessageRequest,
    user: CurrentUserDep,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
    locks: LocksDep,
    llm_provider: SiteTurnTransportDep,
) -> AsyncIterable[ServerSentEvent]:
    """Отправляет сообщение ИИ-тренеру и стримит безопасные шаги и итог хода (SSE)."""

    async def _run(
        on_event: Callable[[dict[str, Any]], asyncio.Future[None] | Coroutine[Any, Any, None]],
    ) -> SendMessageResponse:
        return await trainer_service.send_message(
            session_factory=session_factory,
            settings=settings,
            locks=locks,
            llm_provider=llm_provider,
            project_id=project_id,
            owner_id=user.id,
            dialog_id=dialog_id,
            payload=payload,
            on_event=on_event,
        )

    async for event in _stream_turn_sse(run_coro_factory=_run, request=request):
        yield event
