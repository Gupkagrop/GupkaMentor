"""Проверка собранного клиента и настоящего HTTP-потока без внешних ключей."""

import asyncio
import secrets
import socket
import sys
import tempfile
from contextlib import AsyncExitStack
from pathlib import Path
from unittest.mock import patch

import uvicorn

from app.config import Settings
from app.core.errors import AppError
from app.llm.base import ChatCompletionResponse
from app.llm.mock import MockLLMProvider
from app.main import create_app
from app.seed import DEMO_EMAIL, DEMO_PASSWORD, seed_demo_data
from scripts.sse_proxy import https_proxy


async def run(folder: Path) -> None:
    app = create_app(
        settings=Settings(
            _env_file=None,
            jwt_secret=secrets.token_hex(40),
            database_url="sqlite+aiosqlite:///" + (folder / "test.sqlite").as_posix(),
            llm_provider="mock",
            llm_provider_chain="mock",
        )
    )
    cancelled = asyncio.Event()
    release = asyncio.Event()
    calls = 0
    original = MockLLMProvider.complete

    async def simulated(self, request, **kwargs):
        nonlocal calls
        if not request.on_delta:
            return await original(self, request, **kwargs)
        calls += 1
        if calls == 1:
            raise AppError(
                code="LLM_BUSY",
                message="Модель занята",
                status_code=429,
                headers={"Retry-After": "2"},
            )
        await request.on_delta("Начало")
        if calls == 3:
            try:
                await asyncio.sleep(12)
            except asyncio.CancelledError:
                cancelled.set()
                raise
        await asyncio.wait_for(release.wait(), 15)
        await request.on_delta(" ответа")
        return ChatCompletionResponse(finish_reason="stop", model_id="mock", text="Начало ответа")

    @app.post("/api/v1/test-release")
    async def finish() -> None:
        release.set()

    async with AsyncExitStack() as stack:
        await run_server(folder, app, simulated, stack, cancelled, lambda: calls)


async def run_server(folder, app, simulated, stack, cancelled, call_count):
    with socket.socket() as sock, patch.object(MockLLMProvider, "complete", simulated):
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, timeout_graceful_shutdown=5))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(25):
                while not server.started:
                    if task.done():
                        await task
                    await asyncio.sleep(0.05)
            seed = await seed_demo_data(app.state.session_factory)
            app.state.settings.admin_user_ids = seed.user_id
            port = sock.getsockname()[1]
            proxy = "--nginx" in sys.argv or "--caddy" in sys.argv
            if proxy:
                port = await stack.enter_async_context(
                    https_proxy(folder, port, caddy="--caddy" in sys.argv)
                )
            proc = await asyncio.create_subprocess_exec(
                "node",
                "scripts/browser_sse.cjs",
                str(port),
                DEMO_EMAIL,
                DEMO_PASSWORD,
                "https" if proxy else "http",
                stdin=asyncio.subprocess.DEVNULL,
            )
            try:
                assert await asyncio.wait_for(proc.wait(), 60) == 0
                await asyncio.wait_for(cancelled.wait(), 4)
                assert call_count() == 3
            finally:
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()
        finally:
            server.should_exit = True
            await task


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(run(Path(tmp)))
