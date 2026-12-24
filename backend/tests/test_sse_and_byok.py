"""Тесты Этапа 2: SSE-стриминг (EventSourceResponse) и SSRF-защищённый гибридный BYOK."""

from __future__ import annotations

import asyncio
import json
import socket
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Any
from unittest.mock import patch

import httpx
import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from app.config import Settings
from app.core.errors import AppError
from app.core.logging import SecretRedactingFilter
from app.llm.base import (
    BeforePhysicalSendHook,
    ChatCompletionRequest,
    ChatCompletionResponse,
    OnCompletionsHttpHook,
)
from app.llm.byok import _PinnedNetworkBackend, is_public_global_ip, validate_byok_base_url


def _parse_sse_events(body: str) -> list[tuple[str, dict[str, Any]]]:
    """Разбирает текстовый поток text/event-stream в список пар (event, json_data)."""
    events: list[tuple[str, dict[str, Any]]] = []
    for block in body.replace("\r\n", "\n").split("\n\n"):
        lines = [line for line in block.split("\n") if line and not line.startswith(":")]
        if not lines:
            continue
        event_name = "message"
        data_lines: list[str] = []
        for line in lines:
            if line.startswith("event:"):
                event_name = line[len("event:") :].strip()
            elif line.startswith("data:"):
                data_lines.append(line[len("data:") :].strip())
        if data_lines:
            events.append((event_name, json.loads("\n".join(data_lines))))
    return events


async def _setup_project_and_dialog(
    client: AsyncClient,
    *,
    email: str,
) -> tuple[dict[str, str], str, str]:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"name": "Пользователь", "email": email, "password": "StrongPassword123!"},
    )
    assert reg.status_code == 201, reg.text
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    proj = await client.post(
        "/api/v1/projects",
        headers=headers,
        json={"title": "SSE проект", "description": "Проверка стриминга"},
    )
    assert proj.status_code == 201, proj.text
    pid = proj.json()["id"]
    dlg = await client.post(
        f"/api/v1/projects/{pid}/dialogs",
        headers=headers,
        json={"title": "Диалог SSE", "module_type": None},
    )
    assert dlg.status_code == 201, dlg.text
    return headers, pid, dlg.json()["id"]


@pytest.mark.parametrize(
    ("raw_ip", "expected"),
    [
        ("8.8.8.8", True),
        ("1.1.1.1", True),
        ("2606:4700:4700::1111", True),
        ("127.0.0.1", False),
        ("10.0.0.1", False),
        ("172.16.0.1", False),
        ("192.168.1.1", False),
        ("169.254.169.254", False),
        ("100.64.0.1", False),
        ("0.0.0.0", False),
        ("::1", False),
        ("::ffff:127.0.0.1", False),
        ("64:ff9b::a9fe:a9fe", False),
        ("2002:7f00:1::1", False),
        ("fe80::1%eth0", False),
        ("fc00::1", False),
        ("not-an-ip", False),
    ],
)
def test_is_public_global_ip(raw_ip: str, expected: bool) -> None:
    """Блокирует приватные, loopback, link-local, CGNAT, scoped и IPv4-mapped адреса."""
    assert is_public_global_ip(raw_ip) is expected


def test_secret_redacting_filter_masks_sk_keys() -> None:
    """SecretRedactingFilter маскирует OpenAI/OpenRouter/DeepSeek ключи формата sk-*."""
    sample = "error calling provider with key sk-or-v1-1234567890abcdef123456"
    redacted = SecretRedactingFilter.redact(sample)
    assert "sk-or-v1-" not in redacted
    assert "[REDACTED_API_KEY]" in redacted


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_url",
    [
        "http://openrouter.ai/api/v1",
        "https://user:pass@openrouter.ai/api/v1",
        "https://openrouter.ai/api/v1?foo=bar",
        "https://openrouter.ai/api/v1#frag",
        "https://localhost/v1",
        "https://service.local/v1",
        "https://metadata.internal/v1",
        "https://127.0.0.1/v1",
        "https://169.254.169.254/v1",
        "https://openrouter.ai:8443/api/v1",
        "https://openrouter.ai:notaport/v1",
        "https://evil.example.com/v1",
    ],
)
async def test_validate_byok_base_url_rejects_ssrf_vectors(bad_url: str) -> None:
    """validate_byok_base_url отклоняет HTTP, userinfo, query, IP-литералы, порты и чужие хосты."""
    with pytest.raises(AppError):
        await validate_byok_base_url(bad_url, allowed_hosts=("openrouter.ai",))


@pytest.mark.asyncio
async def test_validate_byok_base_url_rejects_mixed_dns_and_pins_public_ip() -> None:
    """Смешанный DNS отклоняется; при всех публичных IP возвращается pinned IP."""
    loop = asyncio.get_running_loop()

    async def _mixed_dns(*_args: Any, **_kwargs: Any) -> list[Any]:
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("1.1.1.1", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 443)),
        ]

    with patch.object(loop, "getaddrinfo", side_effect=_mixed_dns):
        with pytest.raises(AppError) as exc_info:
            await validate_byok_base_url(
                "https://openrouter.ai/api/v1", allowed_hosts=("openrouter.ai",)
            )
        assert exc_info.value.code == "BYOK_INVALID_CONFIG"

    async def _public_dns(*_args: Any, **_kwargs: Any) -> list[Any]:
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("104.18.2.115", 443))]

    with patch.object(loop, "getaddrinfo", side_effect=_public_dns):
        url, host, port, pinned = await validate_byok_base_url(
            "https://OPENROUTER.AI/api/v1/", allowed_hosts=("openrouter.ai",)
        )
    assert url == "https://openrouter.ai/api/v1"
    assert host == "openrouter.ai"
    assert port == 443
    assert pinned == "104.18.2.115"


@pytest.mark.asyncio
async def test_pinned_network_backend_enforces_host_port_and_uses_pinned_ip() -> None:
    """_PinnedNetworkBackend отклоняет чужой хост/порт и соединяется только с pinned IP."""
    backend = _PinnedNetworkBackend(
        allowed_host="openrouter.ai",
        pinned_ip="104.18.2.115",
        allowed_port=443,
    )
    called_targets: list[tuple[str, int]] = []

    async def _fake_connect_tcp(host: str, port: int, **_kwargs: Any) -> Any:
        called_targets.append((host, port))
        return object()

    with patch.object(backend._inner, "connect_tcp", side_effect=_fake_connect_tcp):
        await backend.connect_tcp("OPENROUTER.AI", 443)
        assert called_targets == [("104.18.2.115", 443)]

        with pytest.raises(AppError):
            await backend.connect_tcp("evil.example.com", 443)
        with pytest.raises(AppError):
            await backend.connect_tcp("openrouter.ai", 8443)
        with pytest.raises(AppError):
            await backend.connect_unix_socket("/tmp/secret.sock")


@pytest.mark.asyncio
async def test_sse_stream_and_first_message_stream_emit_status_and_done(
    app_client_factory: Callable[..., AbstractAsyncContextManager[tuple[FastAPI, AsyncClient]]],
    test_settings_factory: Callable[..., Settings],
) -> None:
    """SSE-эндпоинты возвращают text/event-stream, no-store, status и валидный done."""
    settings = test_settings_factory(db_name="sse_happy.sqlite")
    async with app_client_factory(settings=settings) as (_app, client):
        headers, pid, did = await _setup_project_and_dialog(client, email="sse1@example.com")

        resp = await client.post(
            f"/api/v1/projects/{pid}/dialogs/{did}/messages/stream",
            headers=headers,
            json={
                "client_message_id": "sse-cmid-1",
                "mode": "general",
                "content": "Расскажи кратко про этапы PDLC",
            },
        )
        assert resp.status_code == 200, resp.text
        assert "text/event-stream" in resp.headers["content-type"]
        assert "no-store" in resp.headers["cache-control"]
        assert "no-transform" in resp.headers["cache-control"]

        events = _parse_sse_events(resp.text)
        event_names = [name for name, _data in events]
        assert event_names[0] == "status"
        assert event_names[-1] == "done"
        done_payload = events[-1][1]
        assert done_payload["user_message"]["client_message_id"] == "sse-cmid-1"
        assert done_payload["user_message"]["mode"] == "general"
        assert done_payload["assistant_message"]["reply"]

        # Идемпотентный повтор over SSE также завершается done.
        replay = await client.post(
            f"/api/v1/projects/{pid}/dialogs/{did}/messages/stream",
            headers=headers,
            json={
                "client_message_id": "sse-cmid-1",
                "mode": "general",
                "content": "Расскажи кратко про этапы PDLC",
            },
        )
        assert replay.status_code == 200
        replay_events = _parse_sse_events(replay.text)
        assert replay_events[-1][0] == "done"
        assert (
            replay_events[-1][1]["assistant_message"]["id"]
            == done_payload["assistant_message"]["id"]
        )

        # First-message SSE endpoint.
        first_resp = await client.post(
            f"/api/v1/projects/{pid}/dialogs/first-message/stream",
            headers=headers,
            json={
                "dialog_id": "11111111-1111-4111-8111-111111111111",
                "title": "Новый SSE диалог",
                "module_type": None,
                "client_message_id": "sse-first-1",
                "mode": "general",
                "content": "С чего начать проект?",
            },
        )
        assert first_resp.status_code == 200, first_resp.text
        first_events = _parse_sse_events(first_resp.text)
        assert first_events[-1][0] == "done"


@pytest.mark.asyncio
async def test_sse_stream_returns_safe_error_event_on_provider_failure(
    app_client_factory: Callable[..., AbstractAsyncContextManager[tuple[FastAPI, AsyncClient]]],
    test_settings_factory: Callable[..., Settings],
) -> None:
    """Ошибка модели в SSE возвращается типизированным error-событием без утечки секрета."""

    class _FailingProvider:
        provider_name = "mock"
        cancel_cooldown_s = 0.0

        async def prepare_auth(self, *, deadline: float) -> None:
            _ = deadline

        async def complete(
            self,
            request: ChatCompletionRequest,
            *,
            deadline: float,
            before_physical_send: BeforePhysicalSendHook | None = None,
            on_completions_http: OnCompletionsHttpHook | None = None,
        ) -> ChatCompletionResponse:
            _ = (request, deadline, before_physical_send, on_completions_http)
            raise AppError(
                code="LLM_PROVIDER_ERROR",
                message="Сбой с ключом sk-or-v1-supersecretkey1234567890",
                status_code=502,
            )

        async def aclose(self) -> None:
            pass

    settings = test_settings_factory(db_name="sse_err.sqlite")
    async with app_client_factory(settings=settings, llm_provider=_FailingProvider()) as (
        _app,
        client,
    ):
        headers, pid, did = await _setup_project_and_dialog(client, email="sse-err@example.com")
        resp = await client.post(
            f"/api/v1/projects/{pid}/dialogs/{did}/messages/stream",
            headers=headers,
            json={
                "client_message_id": "sse-err-1",
                "mode": "general",
                "content": "Проверка ошибки",
            },
        )
        assert resp.status_code == 200
        events = _parse_sse_events(resp.text)
        assert events[-1][0] == "error"
        assert events[-1][1]["code"] == "LLM_PROVIDER_ERROR"
        assert "sk-or-v1-" not in resp.text


@pytest.mark.asyncio
async def test_byok_disabled_by_default_and_llm_config_endpoint(
    app_client_factory: Callable[..., AbstractAsyncContextManager[tuple[FastAPI, AsyncClient]]],
    test_settings_factory: Callable[..., Settings],
) -> None:
    """По умолчанию BYOK выключен (403 BYOK_DISABLED до старта потока)."""
    settings = test_settings_factory(db_name="byok_off.sqlite")
    async with app_client_factory(settings=settings) as (_app, client):
        headers, pid, did = await _setup_project_and_dialog(client, email="byok1@example.com")

        cfg = await client.get("/api/v1/llm/config", headers=headers)
        assert cfg.status_code == 200
        assert cfg.json()["byok_enabled"] is False

        resp = await client.post(
            f"/api/v1/projects/{pid}/dialogs/{did}/messages/stream",
            headers={**headers, "X-LLM-Api-Key": "sk-or-v1-testkey1234567890"},
            json={
                "client_message_id": "byok-off-1",
                "mode": "general",
                "content": "Тест",
            },
        )
        assert resp.status_code == 403
        assert resp.json()["error"]["code"] == "BYOK_DISABLED"


@pytest.mark.asyncio
async def test_byok_enabled_uses_ephemeral_transport_and_closes_client(
    app_client_factory: Callable[..., AbstractAsyncContextManager[tuple[FastAPI, AsyncClient]]],
    test_settings_factory: Callable[..., Settings],
) -> None:
    """При включённом BYOK создаётся временный транспорт, ключ не попадает в SQLite."""
    settings = test_settings_factory(
        db_name="byok_on.sqlite",
        byok_enabled=True,
        byok_allowed_hosts="openrouter.ai",
    )
    loop = asyncio.get_running_loop()
    secret_key = "sk-or-v1-ephemeralkey0987654321"
    captured_auth: list[str] = []
    client_closed = False

    class _MockAsyncTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            captured_auth.append(request.headers.get("authorization", ""))
            envelope = {
                "mode": "general",
                "reply": "Ответ через BYOK-транспорт.",
                "questions": [],
                "quick_replies": [],
                "cited_source_ids": [],
                "evidence_quotes": [],
                "draft": None,
            }
            return httpx.Response(
                200,
                json={
                    "model": "test/byok-model",
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {"content": json.dumps(envelope, ensure_ascii=False)},
                        }
                    ],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 12, "total_tokens": 22},
                },
            )

        async def aclose(self) -> None:
            nonlocal client_closed
            client_closed = True

    async def _public_dns(*_args: Any, **_kwargs: Any) -> list[Any]:
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("104.18.2.115", 443))]

    async with app_client_factory(settings=settings) as (_app, client):
        headers, pid, did = await _setup_project_and_dialog(client, email="byok2@example.com")
        with (
            patch.object(loop, "getaddrinfo", side_effect=_public_dns),
            patch("app.llm.byok._PinnedAsyncTransport", return_value=_MockAsyncTransport()),
        ):
            resp = await client.post(
                f"/api/v1/projects/{pid}/dialogs/{did}/messages",
                headers={
                    **headers,
                    "X-LLM-Api-Key": secret_key,
                    "X-LLM-Model": "test/byok-model",
                    "X-LLM-Base-Url": "https://openrouter.ai/api/v1",
                },
                json={
                    "client_message_id": "byok-ok-1",
                    "mode": "general",
                    "content": "Привет через BYOK",
                },
            )
        assert resp.status_code == 200, resp.text
        assert resp.json()["assistant_message"]["reply"] == "Ответ через BYOK-транспорт."
        assert captured_auth == [f"Bearer {secret_key}"]
        assert client_closed is True


@pytest.mark.asyncio
async def test_sse_rate_limit_returns_429_before_stream_and_cancel_cleans_up(
    app_client_factory: Callable[..., AbstractAsyncContextManager[tuple[FastAPI, AsyncClient]]],
    test_settings_factory: Callable[..., Settings],
) -> None:
    """Rate limit на SSE даёт 429 + Retry-After до HTTP 200; отмена чистит задачу."""
    from app.api.v1.dialogs import _stream_turn_sse

    settings = test_settings_factory(
        db_name="sse_rl_cancel.sqlite",
        trainer_message_rate_limit_per_min=1,
    )
    async with app_client_factory(settings=settings) as (_app, client):
        headers, pid, did = await _setup_project_and_dialog(client, email="sse-rl@example.com")
        first = await client.post(
            f"/api/v1/projects/{pid}/dialogs/{did}/messages/stream",
            headers=headers,
            json={"client_message_id": "sse-rl-1", "mode": "general", "content": "Первый запрос"},
        )
        assert first.status_code == 200
        second = await client.post(
            f"/api/v1/projects/{pid}/dialogs/{did}/messages/stream",
            headers=headers,
            json={"client_message_id": "sse-rl-2", "mode": "general", "content": "Второй запрос"},
        )
        assert second.status_code == 429
        assert "retry-after" in {k.lower() for k in second.headers}

    cancelled = asyncio.Event()

    async def _hanging_run(_on_event: Any) -> Any:
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            cancelled.set()
            raise

    gen = _stream_turn_sse(run_coro_factory=_hanging_run).__aiter__()
    first_evt = await gen.__anext__()
    assert first_evt.event == "status"
    # Даём задаче _hanging_run стартовать и войти в try/await sleep до отмены.
    await asyncio.sleep(0)
    await gen.aclose()
    assert cancelled.is_set() is True
