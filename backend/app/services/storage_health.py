"""Статус резервирования и файловой системы без раскрытия путей."""

import contextlib
import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel
from sqlalchemy.engine import make_url

from app.config import Settings


class StorageHealth(BaseModel):
    state: Literal["ok", "stale", "missing", "unknown", "disabled"]
    free_bytes: int | None
    verified_at: datetime | None = None
    backup_bytes: int | None = None


def storage_health(settings: Settings) -> StorageHealth:
    db = make_url(settings.database_url).database
    free = None
    if db and db != ":memory:":
        with contextlib.suppress(OSError):
            free = shutil.disk_usage(Path(db).parent).free
    if not settings.backup_status_file:
        return StorageHealth(state="disabled", free_bytes=free)
    try:
        data = json.loads(Path(settings.backup_status_file).read_text(encoding="utf-8"))
        stamp = datetime.fromisoformat(data["verified_at"])
        size = int(data["bytes"])
        age = datetime.now(UTC) - stamp
        if age < timedelta() or size <= 0:
            raise ValueError
        return StorageHealth(
            state="stale" if age > timedelta(hours=27) else "ok",
            verified_at=stamp,
            backup_bytes=size,
            free_bytes=free,
        )
    except FileNotFoundError:
        return StorageHealth(state="missing", free_bytes=free)
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        return StorageHealth(state="unknown", free_bytes=free)
