"""Параллельное открытие проектов разными пользователями в одноразовой БД."""

import asyncio
import secrets
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import httpx
from pydantic_settings import SettingsConfigDict

from app.config import Settings
from app.main import create_app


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

        for count in (5, 10, 20):
            durations = []
            for _ in range(3):
                durations.extend(await asyncio.gather(*(visit(*u) for u in users[:count])))
            p95 = sorted(durations)[ceil(0.95 * len(durations)) - 1]
            print(f"users={count} requests={len(durations) * 3} visit_p95_ms={p95:.0f}")


async def main() -> None:
    with TemporaryDirectory() as tmp:
        await asyncio.wait_for(run(Path(tmp) / "load.sqlite"), timeout=150)


if __name__ == "__main__":
    asyncio.run(main())
