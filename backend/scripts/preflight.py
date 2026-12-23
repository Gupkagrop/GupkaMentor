"""Проверка релиза перед миграциями и стартом systemd без сетевых вызовов."""

import re
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import ValidationError
from sqlalchemy.engine import make_url

from app.config import Settings, get_settings


def validate(settings: Settings) -> None:
    if settings.llm_env != "prod" or "mock" in settings.resolved_provider_chain:
        raise ValueError("Нужны prod и цепочка без mock")
    if not re.fullmatch("[0-9a-f]{7,40}", settings.app_build_sha):
        raise ValueError("Нет SHA релиза")
    if not settings.rate_limit_enabled:
        raise ValueError("Отключена защита частоты запросов")
    origin = settings.cors_origins
    host = urlsplit(origin).hostname or ""
    if not re.fullmatch(r"https://[a-z0-9.-]+\.[a-z]{2,}", origin) or host.endswith(
        (".example", ".invalid", ".localhost")
    ):
        raise ValueError("Задайте реальный HTTPS-домен в CORS_ORIGINS")
    for provider in settings.resolved_provider_chain:
        if provider in ("cloudru", "openrouter"):
            key = (
                settings.openrouter_api_key
                if provider == "openrouter"
                else settings.cloudru_api_key
            )
            if not key or key.get_secret_value().strip().startswith(
                ("<", "change-me", "replace-me", "...")
            ):
                raise ValueError("Проверьте ключ провайдера")
    db = Path(make_url(settings.database_url).database or "")
    if not db.is_absolute() or not db.parent.is_dir():
        raise ValueError("Нужен абсолютный путь SQLite с существующим каталогом")
    dist = Path(settings.frontend_dist_dir or "")
    if not (dist / "index.html").is_file() or f"<loc>{origin}/</loc>" not in (
        dist / "sitemap.xml"
    ).read_text(encoding="utf8"):
        raise ValueError("Не найдена сборка для заданного домена")


if __name__ == "__main__":
    try:
        cfg = get_settings()
        validate(cfg)
    except ValidationError as error:
        fields = ", ".join(str(item["loc"]) for item in error.errors(include_input=False))
        raise SystemExit("Проверьте параметры prod.env " + fields) from None
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc)) from None
    if not cfg.registration_invite_code and not cfg.registration_allowed_email_domains:
        print("Проверьте режим регистрации в админке. Ограничения окружения отсутствуют.")
    print("Проверен релиз", cfg.app_build_sha, cfg.primary_llm_provider, cfg.active_llm_model)
