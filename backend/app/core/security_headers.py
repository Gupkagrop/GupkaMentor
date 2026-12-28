"""Заголовки безопасности для HTTP-ответов приложения."""

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

__all__ = ["CSP_POLICY", "SecurityHeadersMiddleware", "build_security_headers"]

CSP_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; "
    "frame-src 'self' https://stats.gupka-mentor-ai.denislopuhov.ru; "
    "object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)

_DEV_DOCS_PATHS = frozenset({"/docs", "/docs/oauth2-redirect", "/redoc"})
_API_HEADER_NAMES = frozenset({"Cache-Control", "X-Robots-Tag"})


def is_api_path(path: str) -> bool:
    """Определяет, относится ли путь к API."""
    return path == "/api" or path.startswith("/api/")


def build_security_headers(
    path: str,
    scheme: str,
    *,
    include_csp: bool = True,
    docs_enabled: bool = False,
) -> dict[str, str]:
    """Собирает заголовки безопасности с учётом пути и схемы запроса."""
    headers = {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        "Cross-Origin-Opener-Policy": "same-origin",
        "Cross-Origin-Resource-Policy": "same-origin",
    }
    if include_csp and not (docs_enabled and path in _DEV_DOCS_PATHS):
        headers["Content-Security-Policy"] = CSP_POLICY
    if scheme == "https":
        headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if is_api_path(path):
        headers["Cache-Control"] = (
            "no-cache, no-store, no-transform" if path.endswith("/stream") else "no-store"
        )
        headers["X-Robots-Tag"] = "noindex, nofollow"
    return headers


class SecurityHeadersMiddleware:
    """Добавляет заголовки безопасности без буферизации тела ответа."""

    def __init__(self, app: ASGIApp, *, docs_enabled: bool = False) -> None:
        """Сохраняет оборачиваемое ASGI-приложение и флаг активности /docs."""
        self.app = app
        self._docs_enabled = docs_enabled

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Дополняет начальное сообщение HTTP-ответа."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        scheme = str(scope.get("scheme", ""))
        path = str(scope.get("path", ""))
        is_api = is_api_path(path)
        security_headers = build_security_headers(path, scheme, docs_enabled=self._docs_enabled)

        async def send_with_security_headers(message: Message) -> None:
            """Обновляет заголовки перед отправкой ответа."""
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                if "server" in headers:
                    del headers["server"]
                for key, value in security_headers.items():
                    if is_api and key in _API_HEADER_NAMES:
                        headers[key] = value
                    else:
                        headers.setdefault(key, value)
            await send(message)

        await self.app(scope, receive, send_with_security_headers)
