"""Маршруты свободного личного ИИ-чата (/api/v1/chat) с SSE-стримингом и BYOK."""

import asyncio
import contextlib
from collections.abc import AsyncIterable, Callable, Coroutine
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile, status
from fastapi.sse import EventSourceResponse, ServerSentEvent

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
from app.llm.site import SiteTurnTransportDep
from app.schemas.chat import (
    ChatExtractOut,
    ChatFirstMessageRequest,
    ChatSendRequest,
    ChatSendResponse,
    ChatThreadCreate,
    ChatThreadDetailOut,
    ChatThreadOut,
    ChatThreadUpdate,
)
from app.services import chat as chat_service

router = APIRouter(prefix="/api/v1/chat", tags=["chat"], responses=COMMON_ERROR_RESPONSES)

_SSE_QUEUE_MAXSIZE = 32
_SSE_SENTINEL = object()
_EXTRACT_RATE_LIMIT_PER_MIN = 30
_SAFE_SSE_CODES = frozenset(
    {
        "LLM_BUSY",
        "LLM_TIMEOUT",
        "LLM_CANCELLED",
        "LLM_REFUSED",
        "LLM_PROVIDER_ERROR",
        "LLM_INPUT_LIMIT_EXCEEDED",
        "GENERATION_IN_PROGRESS",
        "CLIENT_MESSAGE_ID_CONFLICT",
        "AI_DAILY_QUOTA_EXCEEDED",
        "FEATURE_DISABLED",
        "AI_BUDGET_EXCEEDED",
        "NOT_FOUND",
        "VALIDATION_ERROR",
        "BYOK_DISABLED",
        "BYOK_HOST_NOT_ALLOWED",
        "BYOK_INVALID_CONFIG",
    }
)


def _enforce_chat_rate_limit(
    request: Request,
    settings: SettingsDep,
    rate_limiter: RateLimiterDep,
) -> None:
    """Ограничивает частоту ходов свободного чата до DNS-проверки BYOK и старта SSE."""
    rate_limiter.check_ip_limit(
        "chat_message",
        extract_client_ip(request),
        settings.trainer_message_rate_limit_per_min,
        enabled=settings.rate_limit_enabled,
    )


_ChatRateLimitDep = Depends(_enforce_chat_rate_limit)


def _make_safe_error_event(exc: BaseException) -> ServerSentEvent:
    """Преобразует исключение хода чата в безопасное SSE error-событие без секретов."""
    if isinstance(exc, AppError):
        safe_code = exc.code if exc.code in _SAFE_SSE_CODES else "LLM_PROVIDER_ERROR"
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
                "message": "Превышено время ожидания ответа ассистента",
                "status_code": 504,
            },
        )
    return ServerSentEvent(
        event="error",
        data={
            "code": "LLM_PROVIDER_ERROR",
            "message": "Ошибка при выполнении запроса в чате",
            "status_code": 502,
        },
    )


def _stream_chat_sse(
    *,
    run_coro_factory: Callable[
        [Callable[[dict[str, Any]], Coroutine[Any, Any, None]]],
        Coroutine[Any, Any, ChatSendResponse],
    ],
    request: Request | None = None,
) -> AsyncIterable[ServerSentEvent]:
    """Передаёт status, фрагменты delta и терминальное done/error для хода свободного чата."""

    async def _generator() -> AsyncIterable[ServerSentEvent]:
        if request is not None and await is_client_disconnected(request):
            return

        queue: asyncio.Queue[ServerSentEvent | object] = asyncio.Queue(maxsize=_SSE_QUEUE_MAXSIZE)
        terminal_event: ServerSentEvent | None = None
        disconnected = False

        async def _on_event(evt: dict[str, Any]) -> None:
            await queue.put(
                ServerSentEvent(event="delta" if evt.get("type") == "delta" else "status", data=evt)
            )

        async def _runner_task() -> None:
            nonlocal terminal_event
            try:
                response = await run_coro_factory(_on_event)
                terminal_event = ServerSentEvent(
                    event="done",
                    data=response.model_dump(mode="json"),
                )
            except asyncio.CancelledError:
                raise
            except BaseException as exc:
                terminal_event = _make_safe_error_event(exc)
            await queue.put(_SSE_SENTINEL)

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


@router.get("/threads")
async def list_chat_threads(
    user: CurrentUserDep,
    session: DbSessionDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ChatThreadOut]:
    """Возвращает личные треды свободного ИИ-чата текущего пользователя."""
    return await chat_service.list_threads(session, user.id, limit=limit, offset=offset)


@router.post("/threads", status_code=status.HTTP_201_CREATED)
async def create_chat_thread(
    payload: ChatThreadCreate,
    user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> ChatThreadOut:
    """Создаёт новый пустой тред свободного ИИ-чата."""
    return await chat_service.create_thread(session_factory, user.id, payload)


@router.post("/threads/first-message", dependencies=[_ChatRateLimitDep])
async def send_first_chat_message(
    request: Request,
    payload: ChatFirstMessageRequest,
    user: CurrentUserDep,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
    locks: LocksDep,
    llm_provider: SiteTurnTransportDep,
) -> ChatSendResponse:
    """Атомарно создаёт тред и отправляет первое сообщение."""

    async def _execute() -> ChatSendResponse:
        return await chat_service.create_thread_and_send_first_message(
            session_factory=session_factory,
            locks=locks,
            settings=settings,
            transport=llm_provider,
            user_id=user.id,
            payload=payload,
        )

    return await run_with_disconnect_cancel(request, _execute())


@router.post(
    "/threads/first-message/stream",
    response_class=EventSourceResponse,
    dependencies=[_ChatRateLimitDep],
)
async def stream_first_chat_message(
    request: Request,
    payload: ChatFirstMessageRequest,
    user: CurrentUserDep,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
    locks: LocksDep,
    llm_provider: SiteTurnTransportDep,
) -> AsyncIterable[ServerSentEvent]:
    """Создаёт тред и стримит первый ход свободного чата через SSE."""

    async def _run(
        on_event: Callable[[dict[str, Any]], Coroutine[Any, Any, None]],
    ) -> ChatSendResponse:
        return await chat_service.create_thread_and_send_first_message(
            session_factory=session_factory,
            locks=locks,
            settings=settings,
            transport=llm_provider,
            user_id=user.id,
            payload=payload,
            on_event=on_event,
        )

    async for event in _stream_chat_sse(run_coro_factory=_run, request=request):
        yield event


@router.get("/threads/{thread_id}")
async def get_chat_thread(
    thread_id: str,
    user: CurrentUserDep,
    session: DbSessionDep,
    limit: Annotated[int | None, Query(ge=1, le=200)] = None,
    before: Annotated[str | None, Query(max_length=100)] = None,
    q: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
    ids: Annotated[
        list[Annotated[str, Query(min_length=1, max_length=100)]] | None, Query(max_length=100)
    ] = None,
) -> ChatThreadDetailOut:
    """Возвращает тред чата и историю его сообщений."""
    return await chat_service.get_thread_detail(
        session, user.id, thread_id, limit=limit, before=before, q=q, ids=ids
    )


@router.post("/threads/{thread_id}/branches/{message_id}", status_code=status.HTTP_201_CREATED)
async def create_branch(
    thread_id: str, message_id: str, user: CurrentUserDep, session_factory: SessionFactoryDep
) -> ChatThreadOut:
    """Создаёт вариант диалога до выбранного сообщения."""
    return await chat_service.create_chat_branch(session_factory, user.id, thread_id, message_id)


@router.get("/threads/{thread_id}/branches")
async def list_branches(
    thread_id: str, user: CurrentUserDep, session: DbSessionDep
) -> list[dict[str, str]]:
    """Показывает владельцу связанные варианты."""
    return await chat_service.list_chat_branches(session, user.id, thread_id)


@router.patch("/threads/{thread_id}")
async def patch_chat_thread(
    thread_id: str,
    payload: ChatThreadUpdate,
    user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> ChatThreadOut:
    """Обновляет заголовок, system_prompt или привязку к проекту."""
    return await chat_service.update_thread(session_factory, user.id, thread_id, payload)


@router.delete("/threads/{thread_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_chat_thread(
    thread_id: str,
    user: CurrentUserDep,
    session_factory: SessionFactoryDep,
) -> Response:
    """Идемпотентно удаляет тред чата пользователя."""
    await chat_service.delete_thread(session_factory, user.id, thread_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/extract")
async def extract_chat_file(
    request: Request,
    file: Annotated[UploadFile, File()],
    _user: CurrentUserDep,
    settings: SettingsDep,
    rate_limiter: RateLimiterDep,
) -> ChatExtractOut:
    """Извлекает и маскирует от PII текст файла (.md/.txt/.pdf/.docx) для вложения в чат."""
    rate_limiter.check_ip_limit(
        "chat_extract",
        extract_client_ip(request),
        _EXTRACT_RATE_LIMIT_PER_MIN,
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

    return await chat_service.extract_chat_attachment(
        filename=file.filename or "",
        raw_bytes=raw_bytes,
        settings=settings,
    )


@router.post("/threads/{thread_id}/messages", dependencies=[_ChatRateLimitDep])
async def send_chat_thread_message(
    thread_id: str,
    request: Request,
    payload: ChatSendRequest,
    user: CurrentUserDep,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
    locks: LocksDep,
    llm_provider: SiteTurnTransportDep,
) -> ChatSendResponse:
    """Отправляет сообщение в существующий тред свободного чата."""

    async def _execute() -> ChatSendResponse:
        return await chat_service.send_chat_message(
            session_factory=session_factory,
            locks=locks,
            settings=settings,
            transport=llm_provider,
            user_id=user.id,
            thread_id=thread_id,
            payload=payload,
        )

    return await run_with_disconnect_cancel(request, _execute())


@router.post(
    "/threads/{thread_id}/messages/stream",
    response_class=EventSourceResponse,
    dependencies=[_ChatRateLimitDep],
)
async def stream_chat_thread_message(
    thread_id: str,
    request: Request,
    payload: ChatSendRequest,
    user: CurrentUserDep,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
    locks: LocksDep,
    llm_provider: SiteTurnTransportDep,
) -> AsyncIterable[ServerSentEvent]:
    """Стримит ответ ассистента на сообщение в существующем треде через SSE."""

    async def _run(
        on_event: Callable[[dict[str, Any]], Coroutine[Any, Any, None]],
    ) -> ChatSendResponse:
        return await chat_service.send_chat_message(
            session_factory=session_factory,
            locks=locks,
            settings=settings,
            transport=llm_provider,
            user_id=user.id,
            thread_id=thread_id,
            payload=payload,
            on_event=on_event,
        )

    async for event in _stream_chat_sse(run_coro_factory=_run, request=request):
        yield event
