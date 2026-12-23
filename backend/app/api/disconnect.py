"""Общая утилита отмены долгих запросов при отключении HTTP-клиента."""

import asyncio
import contextlib
import inspect
from collections.abc import Coroutine
from typing import Any

from fastapi import Request

from app.core.errors import AppError

DISCONNECT_POLL_INTERVAL_S = 0.25


async def is_client_disconnected(request: Request) -> bool:
    """Проверяет, оборвал ли HTTP-клиент соединение."""
    checker = getattr(request, "is_disconnected", None)
    if not callable(checker):
        return False
    res = checker()
    if inspect.isawaitable(res):
        return bool(await res)
    return bool(res)


async def run_with_disconnect_cancel[T](
    request: Request,
    coro: Coroutine[Any, Any, T],
) -> T:
    """Выполняет корутину и отменяет задачу при отключении клиента (499 LLM_CANCELLED)."""
    task = asyncio.create_task(coro)
    try:
        while not task.done():
            done, _ = await asyncio.wait({task}, timeout=DISCONNECT_POLL_INTERVAL_S)
            if done:
                break
            if await is_client_disconnected(request):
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
