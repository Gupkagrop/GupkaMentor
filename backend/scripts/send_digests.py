"""Ежедневный запуск добровольных уведомлений и еженедельной сводки."""

import asyncio

from app.config import get_settings
from app.services.email_digest import process_digests
from app.storage.database import create_engine_and_factory


async def main() -> None:
    settings = get_settings()
    engine, factory = create_engine_and_factory(settings.database_url)
    try:
        async with factory() as session:
            sent, failed = await process_digests(session, settings)
            print(f"Писем принято: {sent}, ошибок: {failed}")
            if failed:
                raise SystemExit(1)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
