"""Безопасная подсказка о задержке перед ручным повтором."""

from app.core.errors import AppError


def retry_hint(exc: AppError) -> dict[str, int]:
    if exc.code != "LLM_BUSY" or exc.status_code != 429:
        return {}
    raw = (exc.headers or {}).get("Retry-After", "")
    seconds = int(raw) if len(raw) <= 2 and raw.isascii() and raw.isdigit() else 5
    return {"retry_after_seconds": seconds if 1 <= seconds <= 60 else 5}
