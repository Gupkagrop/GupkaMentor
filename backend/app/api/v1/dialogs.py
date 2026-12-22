"""Маршруты диалогов с ИИ-тренером, ленивого first-message, SSE-стриминга и BYOK."""

import asyncio
import contextlib
import inspect
from collections.abc import AsyncIterable, Callable, Coroutine
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel

from app.api.deps import (
    DbSessionDep,
    LLMProviderDep,
    LocksDep,
    RateLimiterDep,
    SessionFactoryDep,
    SettingsDep,
)
from app.core.errors import COMMON_ERROR_RESPONSES, AppError
from app.core.logging import SecretRedactingFilter
from app.core.rate_limit import extract_client_ip
from app.core.security import CurrentUserDep
from app.llm.byok import BYOKOverrideDep, resolve_turn_transport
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

_DISCONNECT_POLL_INTERVAL_S = 0.25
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
        "OUTPUT_SECURITY_VIOLATION",
        "SOURCE_NOT_IN_PROJECT",
        "GENERATION_IN_PROGRESS",
        "CLIENT_MESSAGE_ID_CONFLICT",
        "QUOTA_EXCEEDED",
        "AI_DAILY_QUOTA_EXCEEDED",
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
    default_provider: str
    default_model: str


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


async def _is_client_disconnected(request: Request) -> bool:
    checker = getattr(request, "is_disconnected", None)
    if not callable(checker):
        return False
    res = checker()
    if inspect.isawaitable(res):
        return bool(await res)
    return bool(res)


async def _run_with_disconnect_cancel[T](
    request: Request,
    coro: Coroutine[Any, Any, T],
) -> T:
    """Выполняет корутину хода тренера и отменяет задачу при отключении клиента."""
    task = asyncio.create_task(coro)
    try:
        while not task.done():
            done, _ = await asyncio.wait({task}, timeout=_DISCONNECT_POLL_INTERVAL_S)
            if done:
                break
            if await _is_client_disconnected(request):
                task.cancel()
                try:
                    return await task
                except asyncio.CancelledError:
                    raise AppError(
                        code="LLM_CANCELLED",
                        message="Запрос отменён клиентом",
                        status_code=499,
                    ) from None
        return await task
    except asyncio.CancelledError:
        if not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        raise


def _make_safe_error_event(exc: BaseException) -> ServerSentEvent:
    """Преобразует исключение хода в безопасное SSE error-событие без утечки секретов."""
    if isinstance(exc, AppError):
        safe_code = exc.code if exc.code in _SAFE_SSE_STATUS_CODES else "LLM_PROVIDER_ERROR"
        safe_message = SecretRedactingFilter.redact(exc.message)[:300]
        return ServerSentEvent(
            event="error",
            data={"code": safe_code, "message": safe_message, "status_code": exc.status_code},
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
) -> AsyncIterable[ServerSentEvent]:
    """Стримит безопасные status/step события и терминальный done/error через SSE."""

    async def _generator() -> AsyncIterable[ServerSentEvent]:
        queue: asyncio.Queue[ServerSentEvent | object] = asyncio.Queue(maxsize=_SSE_QUEUE_MAXSIZE)
        terminal_event: ServerSentEvent | None = None

        async def _on_event(evt: dict[str, Any]) -> None:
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
                item = await queue.get()
                if item is _SSE_SENTINEL:
                    break
                if isinstance(item, ServerSentEvent):
                    yield item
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
) -> LLMConfigOut:
    """Возвращает публичную конфигурацию LLM и статус режима BYOK."""
    return LLMConfigOut(
        byok_enabled=settings.byok_enabled,
        byok_allowed_hosts=list(settings.byok_allowed_host_list),
        default_provider=settings.primary_llm_provider,
        default_model=settings.active_llm_model,
    )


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
) -> DialogDetailOut:
    """Возвращает историю ходов диалога из снимка чтения с учётом протухания running."""
    return await dialog_service.get_dialog_detail(
        session_factory,
        project_id,
        user.id,
        dialog_id,
        stale_run_seconds=settings.stale_run_seconds,
        limit=limit,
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
    llm_provider: LLMProviderDep,
    byok: BYOKOverrideDep,
) -> SendMessageResponse:
    """Атомарно создаёт диалог (320:3) и выполняет первый ход ИИ-тренера."""

    async def _execute() -> SendMessageResponse:
        async with resolve_turn_transport(llm_provider, byok, settings) as active_transport:
            return await trainer_service.send_first_message(
                session_factory=session_factory,
                settings=settings,
                locks=locks,
                llm_provider=active_transport,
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
    payload: FirstMessageRequest,
    user: CurrentUserDep,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
    locks: LocksDep,
    llm_provider: LLMProviderDep,
    byok: BYOKOverrideDep,
) -> AsyncIterable[ServerSentEvent]:
    """Атомарно создаёт диалог и стримит безопасные шаги первого хода ИИ-тренера (SSE)."""

    async def _run(
        on_event: Callable[[dict[str, Any]], asyncio.Future[None] | Coroutine[Any, Any, None]],
    ) -> SendMessageResponse:
        async with resolve_turn_transport(llm_provider, byok, settings) as active_transport:
            return await trainer_service.send_first_message(
                session_factory=session_factory,
                settings=settings,
                locks=locks,
                llm_provider=active_transport,
                project_id=project_id,
                owner_id=user.id,
                payload=payload,
                on_event=on_event,
            )

    async for event in _stream_turn_sse(run_coro_factory=_run):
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
    llm_provider: LLMProviderDep,
    byok: BYOKOverrideDep,
) -> SendMessageResponse:
    """Отправляет сообщение ИИ-тренеру и возвращает ответ с шагами агента и черновиком."""

    async def _execute() -> SendMessageResponse:
        async with resolve_turn_transport(llm_provider, byok, settings) as active_transport:
            return await trainer_service.send_message(
                session_factory=session_factory,
                settings=settings,
                locks=locks,
                llm_provider=active_transport,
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
    payload: SendMessageRequest,
    user: CurrentUserDep,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
    locks: LocksDep,
    llm_provider: LLMProviderDep,
    byok: BYOKOverrideDep,
) -> AsyncIterable[ServerSentEvent]:
    """Отправляет сообщение ИИ-тренеру и стримит безопасные шаги и итог хода (SSE)."""

    async def _run(
        on_event: Callable[[dict[str, Any]], asyncio.Future[None] | Coroutine[Any, Any, None]],
    ) -> SendMessageResponse:
        async with resolve_turn_transport(llm_provider, byok, settings) as active_transport:
            return await trainer_service.send_message(
                session_factory=session_factory,
                settings=settings,
                locks=locks,
                llm_provider=active_transport,
                project_id=project_id,
                owner_id=user.id,
                dialog_id=dialog_id,
                payload=payload,
                on_event=on_event,
            )

    async for event in _stream_turn_sse(run_coro_factory=_run):
        yield event
