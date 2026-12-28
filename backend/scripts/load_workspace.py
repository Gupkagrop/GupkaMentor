"""Параллельное открытие проектов разными пользователями в одноразовой БД."""

import asyncio
import secrets
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

import httpx
from pydantic_settings import SettingsConfigDict

from app.config import Settings
from app.llm.base import (
    BeforePhysicalSendHook,
    ChatCompletionRequest,
    ChatCompletionResponse,
    OnCompletionsHttpHook,
)
from app.llm.mock import MockLLMProvider
from app.main import create_app

original_complete = MockLLMProvider.complete


async def streaming_complete(
    self: MockLLMProvider,
    request: ChatCompletionRequest,
    *,
    deadline: float,
    before_physical_send: BeforePhysicalSendHook | None = None,
    on_completions_http: OnCompletionsHttpHook | None = None,
) -> ChatCompletionResponse:
    response = await original_complete(
        self,
        request,
        deadline=deadline,
        before_physical_send=before_physical_send,
        on_completions_http=on_completions_http,
    )
    if request.on_delta and response.text:
        for index in range(0, len(response.text), 48):
            await request.on_delta(response.text[index : index + 48])
            await asyncio.sleep(0.01)
    return response


class LoadSettings(Settings):
    model_config = SettingsConfigDict(env_file=None)


async def run(path: Path) -> None:
    settings = LoadSettings(
        jwt_secret=secrets.token_hex(40),
        database_url=f"sqlite+aiosqlite:///{path.as_posix()}",
        llm_provider="mock",
        llm_provider_chain="mock",
        rate_limit_enabled=False,
    )
    app = create_app(settings=settings)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://localhost/api/v1/"
        ) as c,
    ):
        users = []
        for i in range(20):
            reg = await c.post(
                "auth/register",
                json={
                    "name": f"Участник {i}",
                    "email": f"qa{i}@example.com",
                    "password": secrets.token_urlsafe(20),
                },
            )
            headers = {"Authorization": "Bearer " + reg.raise_for_status().json()["access_token"]}
            project = await c.post("projects", headers=headers, json={"title": f"Проект {i}"})
            users.append((headers, project.raise_for_status().json()["id"]))

        async def visit(headers: dict[str, str], pid: str) -> float:
            start = perf_counter()
            for url in ("projects", f"projects/{pid}/overview", f"projects/{pid}/discussion"):
                (await c.get(url, headers=headers)).raise_for_status()
            return 1000 * (perf_counter() - start)

        async def stream(headers: dict[str, str]) -> float:
            start = perf_counter()
            response = await c.post(
                "chat/threads/first-message/stream",
                headers=headers,
                json={"content": "Проверка потока", "client_message_id": secrets.token_hex(16)},
            )
            response.raise_for_status()
            events = [
                line.partition(":")[2].strip()
                for line in response.text.splitlines()
                if line.startswith("event:")
            ]
            if not events or events[-1] != "done" or "delta" not in events:
                raise RuntimeError(f"Поток не завершён: {events[:6]}")
            return 1000 * (perf_counter() - start)

        for count in (5, 10, 20):
            durations = []
            for _ in range(3):
                durations.extend(await asyncio.gather(*(visit(*u) for u in users[:count])))
            p95 = sorted(durations)[ceil(0.95 * len(durations)) - 1]
            print(f"users={count} requests={len(durations) * 3} visit_p95_ms={p95:.0f}")
            async with asyncio.TaskGroup() as group:
                streams = [group.create_task(stream(headers)) for headers, _ in users[:count]]
            times = [task.result() for task in streams]
            print(f"mock_sse={count} done_p95_ms={sorted(times)[ceil(0.95 * count) - 1]:.0f}")


async def main() -> None:
    with patch.object(MockLLMProvider, "complete", streaming_complete), TemporaryDirectory() as tmp:
        await asyncio.wait_for(run(Path(tmp) / "load.sqlite"), timeout=150)


if __name__ == "__main__":
    asyncio.run(main())
