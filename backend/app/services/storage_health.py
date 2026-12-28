"""Статус резервирования и файловой системы без раскрытия путей."""

import contextlib
import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, TypeAdapter
from sqlalchemy.engine import make_url

from app.config import Settings


def memory_available() -> int | None:
    with contextlib.suppress(OSError, ValueError, IndexError):
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    return None


def load_average() -> float | None:
    with contextlib.suppress(OSError, ValueError, IndexError):
        return float(Path("/proc/loadavg").read_text().split()[0])
    return None


ResourcePoint = tuple[int, int, float, int]


def resource_history(settings: Settings) -> list[ResourcePoint]:
    if settings.backup_status_file:
        path = Path(settings.backup_status_file).with_name("resources.json")
        with contextlib.suppress(OSError, ValueError):
            return TypeAdapter(list[ResourcePoint]).validate_json(path.read_bytes())[-672:]
    return []


def service_memory(metric: Literal["current", "peak", "max"]) -> int | None:
    """Читаем только собственную группу службы в systemd."""
    directory = Path("/sys/fs/cgroup/system.slice/gupkamentor.service")
    with contextlib.suppress(OSError, ValueError):
        return int((directory / f"memory.{metric}").read_text().strip())
    return None


class StorageHealth(BaseModel):
    service_memory_bytes: int | None = Field(default_factory=lambda: service_memory("current"))
    service_peak_bytes: int | None = Field(default_factory=lambda: service_memory("peak"))
    service_max_bytes: int | None = Field(default_factory=lambda: service_memory("max"))
    history: list[ResourcePoint] = Field(default_factory=list)
    memory_available_bytes: int | None = Field(default_factory=memory_available)
    load_1m: float | None = Field(default_factory=load_average)
    state: Literal["ok", "stale", "missing", "unknown", "disabled"]
    free_bytes: int | None
    verified_at: datetime | None = None
    backup_bytes: int | None = None


def storage_health(settings: Settings) -> StorageHealth:
    result = _snapshot(settings)
    result.history = resource_history(settings)
    return result


def _snapshot(settings: Settings) -> StorageHealth:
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
