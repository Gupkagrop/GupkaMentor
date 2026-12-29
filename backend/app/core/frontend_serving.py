"""Раздача сборки фронтенда и маршрутов SPA через FastAPI."""

import re
from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
)
from starlette.routing import Match, Route
from starlette.types import Scope

from app.config import Settings
from app.core.errors import ErrorDetail, ErrorResponse
from app.core.security_headers import is_api_path

__all__ = ["mount_frontend_dist", "resolve_frontend_dist_dir"]

_HTML_MEDIA_TYPE = "text/html; charset=utf-8"
_MEDIA_TYPES = {
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": _HTML_MEDIA_TYPE,
    ".svg": "image/svg+xml",
    ".webmanifest": "application/manifest+json; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".xml": "application/xml; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
}

_HOURLY_CACHE = "public, max-age=3600"
_DAILY_CACHE = "public, max-age=86400"
_ROOT_STATIC_FILES: dict[str, tuple[str, str, dict[str, str]]] = {
    "/robots.txt": ("robots.txt", _HOURLY_CACHE, {}),
    "/sitemap.xml": ("sitemap.xml", _HOURLY_CACHE, {}),
    "/manifest.webmanifest": ("manifest.webmanifest", _HOURLY_CACHE, {}),
    "/sw.js": ("sw.js", "no-cache", {}),
    "/offline.html": ("offline.html", "no-cache", {"X-Robots-Tag": "noindex, nofollow"}),
    "/offline-reader.css": ("offline-reader.css", "no-cache", {}),
    "/offline-reader.js": ("offline-reader.js", "no-cache", {}),
    "/offline-vault.js": ("offline-vault.js", "no-cache", {}),
    "/theme-init.js": ("theme-init.js", _DAILY_CACHE, {}),
    "/favicon.svg": ("favicon.svg", _DAILY_CACHE, {}),
    "/favicon.ico": ("favicon.ico", _DAILY_CACHE, {}),
    "/apple-touch-icon.png": ("apple-touch-icon.png", _DAILY_CACHE, {}),
    "/icon-192.png": ("icon-192.png", _DAILY_CACHE, {}),
    "/icon-512.png": ("icon-512.png", _DAILY_CACHE, {}),
    "/error.css": ("error.css", _DAILY_CACHE, {}),
    "/og-cover.png": (
        "og-cover.png",
        _DAILY_CACHE,
        {"Cross-Origin-Resource-Policy": "cross-origin"},
    ),
}

_PRIVATE_APP_PREFIXES: tuple[str, ...] = (
    "dashboard",
    "chat",
    "search",
    "notifications",
    "admin",
    "invite",
)
PUBLIC_SPA_RE = re.compile(r"^/(login|register|faq|terms|privacy|consent|cookies)?/?$")
SHARE_SPA_RE = re.compile(r"^/share/[^/]+/?$")
PRIVATE_SPA_RE = re.compile(
    rf"^/({'|'.join(_PRIVATE_APP_PREFIXES)}|chat/[^/]+|projects(/[^/]+(/(onboarding|export))?)?)/?$"
)

_NO_INDEX_HEADERS = {"X-Robots-Tag": "noindex, nofollow"}
_NOT_FOUND_HEADERS = {"Cache-Control": "no-store", **_NO_INDEX_HEADERS}
_SHARE_HEADERS = {"Cache-Control": "no-store", **_NO_INDEX_HEADERS}
_SPA_HEADERS = {"Cache-Control": "no-cache"}


def resolve_frontend_dist_dir(settings: Settings) -> Path:
    """Возвращает абсолютный путь к сборке фронтенда."""
    if settings.frontend_dist_dir:
        return Path(settings.frontend_dist_dir).expanduser().resolve()
    return (Path(__file__).resolve().parents[3] / "frontend" / "dist").resolve()


def _is_safe_rel_path(rel_path: str) -> bool:
    """Проверяет, что путь относительный и не содержит переходов к родителю или двоеточий."""
    if not rel_path or "\x00" in rel_path or "\\" in rel_path or rel_path.startswith("/"):
        return False
    segments = rel_path.split("/")
    return (
        all(":" not in seg for seg in segments)
        and ".." not in segments
        and not Path(rel_path).is_absolute()
    )


def _resolve_contained_file(base_dir: Path, rel_path: str) -> Path | None:
    """Находит существующий файл внутри разрешённого каталога."""
    if not _is_safe_rel_path(rel_path):
        return None
    try:
        base_resolved = base_dir.resolve()
        candidate = (base_resolved / rel_path).resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    if candidate.is_relative_to(base_resolved) and candidate.is_file():
        return candidate
    return None


def _json_not_found() -> JSONResponse:
    """Возвращает ответ об отсутствующем ресурсе в формате ошибок API."""
    payload = ErrorResponse(error=ErrorDetail(code="NOT_FOUND", message="Ресурс не найден"))
    return JSONResponse(payload.model_dump(), status_code=404, headers=_NOT_FOUND_HEADERS)


def _serve_static_file(base_dir: Path, rel_path: str, headers: dict[str, str]) -> Response:
    """Отдаёт статический файл с заданными заголовками или возвращает JSON 404."""
    candidate = _resolve_contained_file(base_dir, rel_path)
    if candidate is None:
        return _json_not_found()
    return FileResponse(
        candidate, media_type=_MEDIA_TYPES.get(candidate.suffix.lower()), headers=headers
    )


def _static_endpoint(
    dist_dir: Path, filename: str, cache_control: str, extra_headers: dict[str, str]
) -> Callable[[], Response]:
    """Создаёт обработчик для конкретного файла в корне сборки."""
    headers = {"Cache-Control": cache_control, **extra_headers}

    def serve() -> Response:
        """Отдаёт файл, закреплённый за маршрутом."""
        return _serve_static_file(dist_dir, filename, headers)

    return serve


async def _redirect_index() -> RedirectResponse:
    """Перенаправляет запрос к index.html на главную страницу."""
    return RedirectResponse(url="/", status_code=301)


class _SpaFallbackRoute(Route):
    """Catch-all маршрут SPA, не перехватывающий и не ломающий 404/405 на путях /api/*."""

    def matches(self, scope: Scope) -> tuple[Match, Scope]:
        """Возвращает Match.NONE для любых /api и /api/* запросов."""
        if scope["type"] == "http" and is_api_path(str(scope.get("path", ""))):
            return Match.NONE, {}
        return super().matches(scope)


def _serve_spa(norm_path: str, dist_resolved: Path) -> Response:
    """Выбирает ответ для маршрута SPA или отсутствующей страницы."""
    if is_api_path(norm_path):
        return _json_not_found()
    if PUBLIC_SPA_RE.fullmatch(norm_path):
        slug = norm_path.strip("/")
        route_file = f"{slug}/index.html" if slug else "landing.html"
        route_html = _resolve_contained_file(dist_resolved, route_file)
        if route_html is not None:
            return FileResponse(route_html, media_type=_HTML_MEDIA_TYPE, headers=_SPA_HEADERS)
        index_html = _resolve_contained_file(dist_resolved, "index.html")
        if index_html is None:
            return _json_not_found()
        return FileResponse(index_html, media_type=_HTML_MEDIA_TYPE, headers=_SPA_HEADERS)
    if SHARE_SPA_RE.fullmatch(norm_path):
        index_html = _resolve_contained_file(dist_resolved, "index.html")
        if index_html is None:
            return _json_not_found()
        return FileResponse(index_html, media_type=_HTML_MEDIA_TYPE, headers=_SHARE_HEADERS)
    if PRIVATE_SPA_RE.fullmatch(norm_path):
        index_html = _resolve_contained_file(dist_resolved, "index.html")
        if index_html is None:
            return _json_not_found()
        return FileResponse(
            index_html, media_type=_HTML_MEDIA_TYPE, headers={**_SPA_HEADERS, **_NO_INDEX_HEADERS}
        )
    not_found_html = _resolve_contained_file(dist_resolved, "404.html")
    if not_found_html is not None:
        return FileResponse(
            not_found_html, status_code=404, media_type=_HTML_MEDIA_TYPE, headers=_NOT_FOUND_HEADERS
        )
    return PlainTextResponse("Not Found", status_code=404, headers=_NOT_FOUND_HEADERS)


def mount_frontend_dist(app: FastAPI, settings: Settings) -> bool:
    """Регистрирует маршруты фронтенда, если сборка содержит index.html."""
    dist_resolved = resolve_frontend_dist_dir(settings).resolve()
    if _resolve_contained_file(dist_resolved, "index.html") is None:
        return False

    def serve_asset(asset_path: str) -> Response:
        """Отдаёт ресурс сборки с длительным кешированием."""
        assets_dir = dist_resolved / "assets"
        try:
            assets_resolved = assets_dir.resolve(strict=True)
        except (OSError, RuntimeError):
            return _json_not_found()
        if not assets_resolved.is_relative_to(dist_resolved):
            return _json_not_found()
        return _serve_static_file(
            assets_resolved, asset_path, {"Cache-Control": "public, max-age=31536000, immutable"}
        )

    def serve_spa(request: Request) -> Response:
        """Нормализует путь и выбирает страницу SPA."""
        full_path = str(request.path_params.get("full_path", ""))
        norm_path = "/" + full_path.lstrip("/")
        return _serve_spa(norm_path, dist_resolved)

    app.add_api_route(
        "/index.html", _redirect_index, methods=["GET", "HEAD"], include_in_schema=False
    )
    app.add_api_route(
        "/assets/{asset_path:path}", serve_asset, methods=["GET", "HEAD"], include_in_schema=False
    )
    for route, (filename, cache_control, extra_headers) in _ROOT_STATIC_FILES.items():
        app.add_api_route(
            route,
            _static_endpoint(dist_resolved, filename, cache_control, extra_headers),
            methods=["GET", "HEAD"],
            include_in_schema=False,
        )
    for route in ("/", "/{full_path:path}"):
        app.router.routes.append(
            _SpaFallbackRoute(
                route,
                endpoint=serve_spa,
                methods=["GET", "HEAD"],
                include_in_schema=False,
            )
        )
    return True
