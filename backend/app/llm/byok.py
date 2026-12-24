"""Гибридный режим BYOK (Bring Your Own Key) с жёсткой SSRF и DNS-rebinding защитой."""

from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
import ssl
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Annotated, Any
from urllib.parse import urlsplit

import httpcore
import httpx
from fastapi import Depends, Request

from app.api.deps import SettingsDep
from app.config import Settings
from app.core.errors import AppError
from app.core.security import CurrentUserDep
from app.llm.base import ChatTransport
from app.llm.openai_compat import OpenAICompatibleProvider
from app.llm.registry import ProviderChainTransport, ProviderEntry

__all__ = [
    "BYOKOverride",
    "BYOKOverrideDep",
    "DEFAULT_BYOK_BASE_URL",
    "extract_byok_override",
    "is_public_global_ip",
    "resolve_turn_transport",
    "validate_byok_base_url",
]

DEFAULT_BYOK_BASE_URL = "https://openrouter.ai/api/v1"
_HEADER_API_KEY = "x-llm-api-key"
_HEADER_MODEL = "x-llm-model"
_HEADER_BASE_URL = "x-llm-base-url"
MODEL_ID_PATTERN = r"^[A-Za-z0-9._:/-]{1,128}$"
_MODEL_ID_RE = re.compile(MODEL_ID_PATTERN)
_ALLOWED_HTTPS_PORTS = frozenset({443})
_CGNAT_NETWORK = ipaddress.ip_network("100.64.0.0/10")
_IPV6_TRANSLATION_NETWORKS = tuple(
    ipaddress.IPv6Network(prefix) for prefix in ("64:ff9b::/96", "64:ff9b:1::/48", "2002::/16")
)
_FORBIDDEN_HOST_SUFFIXES = (".localhost", ".local", ".internal", ".home.arpa")
_MAX_API_KEY_LEN = 512
_MAX_BASE_URL_LEN = 512
_BYOK_DNS_TIMEOUT_S = 5.0


@dataclass(frozen=True, slots=True)
class BYOKOverride:
    """Временная per-request конфигурация пользовательского OpenAI-совместимого провайдера."""

    api_key: str = field(repr=False)
    model: str
    base_url: str
    canonical_host: str
    port: int
    pinned_ip: str


def is_public_global_ip(raw_ip: str) -> bool:
    """Проверяет, что IP — публичный глобальный адрес (без CGNAT/scoped)."""
    # Отклоняем scoped IPv6 вида fe80::1%eth0.
    if "%" in raw_ip:
        return False
    try:
        ip = ipaddress.ip_address(raw_ip)
    except ValueError:
        return False

    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped

    if (
        not ip.is_global
        or ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return False

    if isinstance(ip, ipaddress.IPv4Address):
        return ip not in _CGNAT_NETWORK
    return not any(ip in prefix for prefix in _IPV6_TRANSLATION_NETWORKS)


def _reject_byok(
    message: str, *, status_code: int = 400, code: str = "BYOK_INVALID_CONFIG"
) -> AppError:
    """Формирует безопасную ошибку валидации BYOK без отражения пользовательских секретов."""
    return AppError(code=code, message=message, status_code=status_code)


async def _resolve_and_verify_host(canonical_host: str, port: int) -> str:
    """Один раз разрешает DNS и гарантирует, что ВСЕ A/AAAA адреса публично маршрутизируемы."""
    loop = asyncio.get_running_loop()
    try:
        async with asyncio.timeout(_BYOK_DNS_TIMEOUT_S):
            infos = await loop.getaddrinfo(
                canonical_host,
                port,
                family=socket.AF_UNSPEC,
                type=socket.SOCK_STREAM,
            )
    except TimeoutError as exc:
        raise _reject_byok("Превышен таймаут разрешения DNS для BYOK-провайдера") from exc
    except OSError as exc:
        raise _reject_byok("Не удалось разрешить адрес BYOK-провайдера") from exc

    verified_ips: list[str] = []
    seen: set[str] = set()
    for _family, _socktype, _proto, _canonname, sockaddr in infos:
        raw_ip = str(sockaddr[0])
        if not is_public_global_ip(raw_ip):
            raise _reject_byok("Указанный BYOK-хост указывает на недопустимый сетевой адрес")
        # Для IPv4-mapped IPv6 сохраняем чистый IPv4-литерал для соединения.
        parsed = ipaddress.ip_address(raw_ip)
        if isinstance(parsed, ipaddress.IPv6Address) and parsed.ipv4_mapped is not None:
            normalized_ip = str(parsed.ipv4_mapped)
        else:
            normalized_ip = str(parsed)
        if normalized_ip not in seen:
            seen.add(normalized_ip)
            verified_ips.append(normalized_ip)

    if not verified_ips:
        raise _reject_byok("DNS не вернул допустимых адресов для BYOK-провайдера")

    # Предпочитаем IPv4 при наличии для предсказуемой работы на VPS без IPv6-выхода.
    for ip_str in verified_ips:
        if ":" not in ip_str:
            return ip_str
    return verified_ips[0]


async def validate_byok_base_url(
    raw_url: str,
    *,
    allowed_hosts: tuple[str, ...] | None,
) -> tuple[str, str, int, str]:
    """Валидирует BYOK base_url (HTTPS, allowlist, SSRF) -> (url, host, port, pinned_ip)."""
    if allowed_hosts == ():
        raise _reject_byok(
            "Список разрешённых хостов BYOK пуст",
            status_code=403,
            code="BYOK_DISABLED",
        )

    cleaned = raw_url.strip().rstrip("/")
    if (
        not cleaned
        or len(cleaned) > _MAX_BASE_URL_LEN
        or any(ord(char) <= 32 or ord(char) == 127 or char == "\\" for char in cleaned)
    ):
        raise _reject_byok("Некорректный адрес BYOK-провайдера")

    try:
        parsed = urlsplit(cleaned)
        port = parsed.port if parsed.port is not None else 443
    except ValueError as exc:
        raise _reject_byok("Некорректный адрес BYOK-провайдера") from exc
    if parsed.scheme.lower() != "https":
        raise _reject_byok("BYOK поддерживает только HTTPS-адреса провайдеров")
    if parsed.username is not None or parsed.password is not None:
        raise _reject_byok("Учётные данные в URL BYOK запрещены")
    if parsed.query or parsed.fragment:
        raise _reject_byok("Параметры запроса и фрагменты в URL BYOK запрещены")

    raw_host = parsed.hostname
    if not raw_host:
        raise _reject_byok("Не указан хост BYOK-провайдера")

    try:
        canonical_host = raw_host.strip().lower().rstrip(".").encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise _reject_byok("Некорректный домен BYOK-провайдера") from exc
    if (
        not canonical_host
        or canonical_host == "localhost"
        or any(canonical_host.endswith(suffix) for suffix in _FORBIDDEN_HOST_SUFFIXES)
    ):
        raise _reject_byok("Локальные и внутренние домены для BYOK запрещены")

    # Отклоняем прямые IP-литералы (обход SNI/allowlist и риск SSRF).
    try:
        ipaddress.ip_address(canonical_host)
    except ValueError:
        pass
    else:
        raise _reject_byok("IP-литералы в URL BYOK запрещены")

    if "." not in canonical_host or not re.fullmatch(r"[a-z0-9.-]+", canonical_host):
        raise _reject_byok("Укажите публичное доменное имя провайдера")
    if allowed_hosts is not None and canonical_host not in allowed_hosts:
        raise _reject_byok(
            "Хост BYOK-провайдера не входит в разрешённый список сервера",
            status_code=403,
            code="BYOK_HOST_NOT_ALLOWED",
        )

    if port not in _ALLOWED_HTTPS_PORTS:
        raise _reject_byok("Разрешён только порт HTTPS 443 для BYOK")

    pinned_ip = await _resolve_and_verify_host(canonical_host, port)
    normalized_path = parsed.path.rstrip("/")
    normalized_url = f"https://{canonical_host}{normalized_path}"
    return normalized_url, canonical_host, port, pinned_ip


class _PinnedNetworkBackend(httpcore.AsyncNetworkBackend):
    """Сетевой бэкенд httpcore, жёстко закрепляющий проверенный IP (защита от DNS rebinding)."""

    def __init__(self, *, allowed_host: str, pinned_ip: str, allowed_port: int) -> None:
        self._allowed_host = allowed_host
        self._pinned_ip = pinned_ip
        self._allowed_port = allowed_port
        self._inner = httpcore.AnyIOBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,  # noqa: ASYNC109
        local_address: str | None = None,
        socket_options: Iterable[Any] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        if host.strip().lower().rstrip(".") != self._allowed_host or port != self._allowed_port:
            raise _reject_byok("Попытка соединения BYOK с неразрешённым хостом или портом")
        # Подключаемся строго к заранее проверенному IP без повторного DNS-запроса.
        return await self._inner.connect_tcp(
            self._pinned_ip,
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )

    async def connect_unix_socket(
        self,
        path: str,
        timeout: float | None = None,  # noqa: ASYNC109
        socket_options: Iterable[Any] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        raise _reject_byok("Unix-сокеты запрещены для BYOK")

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


class _PinnedAsyncTransport(httpx.AsyncHTTPTransport):
    """AsyncHTTPTransport httpx поверх httpcore.AsyncConnectionPool с закреплённым IP и TLS SNI."""

    def __init__(
        self,
        *,
        allowed_host: str,
        pinned_ip: str,
        allowed_port: int,
    ) -> None:
        super().__init__(retries=0, trust_env=False)
        ssl_context = ssl.create_default_context()
        backend = _PinnedNetworkBackend(
            allowed_host=allowed_host,
            pinned_ip=pinned_ip,
            allowed_port=allowed_port,
        )
        # Подменяем пул на закреплённый backend, сохраняя маппинг исключений и потоков httpx.
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=ssl_context,
            network_backend=backend,
            retries=0,
        )


async def extract_byok_override(
    request: Request,
    settings: SettingsDep,
    _user: CurrentUserDep,
) -> BYOKOverride | None:
    """Извлекает и валидирует временные BYOK-заголовки; ключи никогда не пишутся в БД/логи."""
    raw_key = request.headers.get(_HEADER_API_KEY, "").strip()
    raw_model = request.headers.get(_HEADER_MODEL, "").strip()
    raw_base_url = request.headers.get(_HEADER_BASE_URL, "").strip()

    if not raw_key and not raw_model and not raw_base_url:
        return None

    if not settings.byok_enabled:
        raise _reject_byok(
            "Режим BYOK отключён на сервере",
            status_code=403,
            code="BYOK_DISABLED",
        )

    if not raw_key:
        raise _reject_byok("Для режима BYOK обязателен заголовок X-LLM-Api-Key")
    if not valid_provider_key(raw_key):
        raise _reject_byok("Некорректный формат заголовка X-LLM-Api-Key")

    resolved_model = raw_model or settings.openrouter_model
    if not _MODEL_ID_RE.fullmatch(resolved_model):
        raise _reject_byok("Некорректный идентификатор модели в X-LLM-Model")

    target_base_url = raw_base_url or DEFAULT_BYOK_BASE_URL
    normalized_url, canonical_host, port, pinned_ip = await validate_byok_base_url(
        target_base_url,
        allowed_hosts=None if settings.byok_allow_public_hosts else settings.byok_allowed_host_list,
    )
    return BYOKOverride(
        api_key=raw_key,
        model=resolved_model,
        base_url=normalized_url,
        canonical_host=canonical_host,
        port=port,
        pinned_ip=pinned_ip,
    )


BYOKOverrideDep = Annotated[BYOKOverride | None, Depends(extract_byok_override)]


def valid_provider_key(key: str) -> bool:
    """Проверяет пригодность токена для заголовка Authorization."""
    return 0 < len(key) <= _MAX_API_KEY_LEN and all(33 <= ord(char) <= 126 for char in key)


def pinned_client(host: str, port: int, ip: str, timeout_s: float) -> httpx.AsyncClient:
    """Создаёт клиент с проверкой TLS, закреплённым IP и без редиректов или прокси."""
    return httpx.AsyncClient(
        transport=_PinnedAsyncTransport(allowed_host=host, pinned_ip=ip, allowed_port=port),
        follow_redirects=False,
        trust_env=False,
        timeout=httpx.Timeout(timeout_s, connect=10.0),
    )


@asynccontextmanager
async def resolve_turn_transport(
    default_transport: ChatTransport,
    byok: BYOKOverride | None,
    settings: Settings,
) -> AsyncIterator[ChatTransport]:
    """Возвращает серверный транспорт или временный BYOK-клиент с гарантированным закрытием."""
    if byok is None:
        yield default_transport
        return

    async with pinned_client(
        byok.canonical_host, byok.port, byok.pinned_ip, float(settings.llm_turn_deadline_s)
    ) as client:
        provider = OpenAICompatibleProvider(
            provider_name="byok",
            base_url=byok.base_url,
            api_key=byok.api_key,
            model=byok.model,
            timeout_s=float(settings.llm_turn_deadline_s),
            client=client,
        )
        # Изолируем BYOK в собственном семафоре/cooldown (use_legacy_slot=False в LLMGateway),
        # чтобы медленный или 429 BYOK-хост не блокировал глобальный Semaphore(1).
        yield ProviderChainTransport(
            (
                ProviderEntry(
                    name="byok",
                    transport=provider,
                    model=byok.model,
                    max_concurrency=4,
                ),
            )
        )
