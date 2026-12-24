"""Проверки каталога, прав администратора и изоляции ключей и маршрутов."""

import asyncio
import json
import socket
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from unittest.mock import AsyncMock

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from pydantic import SecretStr

from app.config import Settings
from app.llm.site import read_site_configuration

_ADMIN = "/api/v1/admin/llm"
_FIRST = "/api/v1/chat/threads/first-message"
_ROUTE = "custom|example/model"
_SITE_KEY = "test-admin-provider-key"


async def _register(client: httpx.AsyncClient, email: str) -> tuple[dict[str, str], str]:
    result = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "name": "Участник", "password": "StrongPassword123!"},
    )
    assert result.status_code == 201, result.text
    data = result.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data["user"]["id"]


def _mock_provider(
    monkeypatch: pytest.MonkeyPatch, handler: Callable[[httpx.Request], httpx.Response]
) -> None:
    dns = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("104.18.2.115", 443))]
    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", AsyncMock(return_value=dns))
    monkeypatch.setattr(
        "app.llm.byok._PinnedAsyncTransport", lambda **_: httpx.MockTransport(handler)
    )


async def _enable_custom_model(client: httpx.AsyncClient, headers: dict[str, str]) -> None:
    created = await client.put(
        f"{_ADMIN}/providers/custom",
        headers=headers,
        json={
            "name": "Example AI",
            "base_url": "https://models.example.com/v1",
            "api_key": _SITE_KEY,
            "models": ["example/model", "example/private"],
        },
    )
    assert created.status_code == 200, created.text
    assert _SITE_KEY not in created.text
    policy = await client.put(
        f"{_ADMIN}/policy",
        headers=headers,
        json={"chain": [_ROUTE, "mock|mock"], "published": [_ROUTE]},
    )
    assert policy.status_code == 200, policy.text


@pytest.mark.asyncio
async def test_admin_policy_and_chat_routing(
    monkeypatch: pytest.MonkeyPatch,
    test_settings_factory: Callable[..., Settings],
    app_client_factory: Callable[
        ..., AbstractAsyncContextManager[tuple[FastAPI, httpx.AsyncClient]]
    ],
) -> None:
    settings = test_settings_factory()
    settings.llm_credentials_key = SecretStr(Fernet.generate_key().decode())
    seen: list[tuple[str, str]] = []

    def upstream(request: httpx.Request) -> httpx.Response:
        seen.append((request.headers["Authorization"], json.loads(request.content)["model"]))
        return httpx.Response(503)

    async with app_client_factory(settings=settings) as (app, client):
        admin, settings.admin_user_ids = await _register(client, "llm-admin@example.com")
        user, _ = await _register(client, "llm-user@example.com")
        assert (await client.get(_ADMIN, headers=user)).status_code == 403
        assert (
            await client.put(f"{_ADMIN}/policy", headers=user, json={"chain": ["mock|mock"]})
        ).status_code == 403
        _mock_provider(monkeypatch, upstream)
        await _enable_custom_model(client, admin)

        config = await client.get("/api/v1/llm/config", headers=user)
        assert config.json()["default_provider"] == "custom"
        assert [item["id"] for item in config.json()["site_models"]] == [_ROUTE]
        assert "models.example.com" not in config.text
        assert _SITE_KEY not in (await client.get(_ADMIN, headers=admin)).text

        async with app.state.session_factory() as session:
            saved = await read_site_configuration(session)
            encrypted = saved.providers["custom"].encrypted_key
            assert _SITE_KEY not in encrypted
            assert (
                Fernet(settings.llm_credentials_key.get_secret_value()).decrypt(encrypted)
                == _SITE_KEY.encode()
            )

        blocked = await client.post(
            _FIRST + "/stream",
            headers={**user, "X-LLM-Site-Model": "custom|example/private"},
            json={"content": "Проверка скрытой модели"},
        )
        assert blocked.status_code == 409
        assert seen == []
        explicit = await client.post(
            _FIRST + "/stream",
            headers={**user, "X-LLM-Site-Model": _ROUTE},
            json={"content": "Проверка опубликованной модели"},
        )
        assert explicit.status_code == 200
        assert "event: error" in explicit.text
        assert "event: done" not in explicit.text

        automatic = await client.post(
            _FIRST + "/stream",
            headers=user,
            json={"content": "Проверка автоматического резерва"},
        )
        assert automatic.status_code == 200
        assert "event: done" in automatic.text
        assert set(seen) == {(f"Bearer {_SITE_KEY}", "example/model")}
        assert (await client.delete(f"{_ADMIN}/providers/custom", headers=admin)).status_code == 409


@pytest.mark.asyncio
async def test_admin_model_check_and_per_model_token_limits(
    monkeypatch: pytest.MonkeyPatch,
    test_settings_factory: Callable[..., Settings],
    app_client_factory: Callable[
        ..., AbstractAsyncContextManager[tuple[FastAPI, httpx.AsyncClient]]
    ],
) -> None:
    settings = test_settings_factory()
    settings.llm_credentials_key = SecretStr(Fernet.generate_key().decode())
    sent: list[dict] = []

    def upstream(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "model": "example/model",
                "choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 8, "completion_tokens": 1, "total_tokens": 9},
            },
        )

    async with app_client_factory(settings=settings) as (_app, client):
        admin, settings.admin_user_ids = await _register(client, "quota-admin@example.com")
        user, _ = await _register(client, "quota-user@example.com")
        _mock_provider(monkeypatch, upstream)
        await _enable_custom_model(client, admin)
        rejected = await client.post(f"{_ADMIN}/check", headers=user, json={"model": _ROUTE})
        assert rejected.status_code == 403
        limits = {"max_input_tokens": 128, "max_output_tokens": 16}
        changed = await client.put(
            f"{_ADMIN}/limits", headers=admin, json={"model": _ROUTE, "limits": limits}
        )
        assert changed.status_code == 200 and changed.json()["model_limits"][_ROUTE] == limits
        checked = await client.post(f"{_ADMIN}/check", headers=admin, json={"model": _ROUTE})
        assert checked.status_code == 200, checked.text
        assert checked.json()["completion_tokens"] == 1
        assert checked.json()["prompt_tokens"] == 8
        assert sent[0]["max_tokens"] == 16
        assert sent[0]["messages"] == [{"role": "user", "content": "Reply with OK."}]

        rejected = await client.post(
            _FIRST + "/stream",
            headers={**user, "X-LLM-Site-Model": _ROUTE},
            json={"content": "Проверка ограничения " * 25},
        )
        assert "LLM_INPUT_LIMIT_EXCEEDED" in rejected.text
        assert "event: done" not in rejected.text
        assert len(sent) == 1
        updated = await client.put(
            f"{_ADMIN}/limits",
            headers=admin,
            json={"model": _ROUTE, "limits": {"max_input_tokens": None, "max_output_tokens": 16}},
        )
        assert updated.status_code == 200
        chat = await client.post(
            _FIRST,
            headers={**user, "X-LLM-Site-Model": _ROUTE},
            json={"content": "Короткий вопрос"},
        )
        assert chat.status_code == 200, chat.text
        assert sent[1]["max_tokens"] == 16


@pytest.mark.asyncio
async def test_byok_model_catalog_and_isolated_failure(
    monkeypatch: pytest.MonkeyPatch,
    test_settings_factory: Callable[..., Settings],
    app_client_factory: Callable[
        ..., AbstractAsyncContextManager[tuple[FastAPI, httpx.AsyncClient]]
    ],
) -> None:
    settings = test_settings_factory(byok_enabled=True)
    settings.byok_allow_public_hosts = True
    seen: list[str] = []
    secret = "test-browser-provider-key"

    def upstream(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == f"Bearer {secret}"
        seen.append(request.url.path)
        if request.method == "GET":
            body = json.dumps({"data": [{"id": "test/model"}, {"id": "test/model"}]}).encode()
            return httpx.Response(200, stream=httpx.ByteStream(body))
        return httpx.Response(401)

    async with app_client_factory(settings=settings) as (_app, client):
        user, _ = await _register(client, "personal@example.com")
        _mock_provider(monkeypatch, upstream)
        headers = {
            **user,
            "X-LLM-Base-Url": "https://personal.example.com/openai/v1",
            "X-LLM-Api-Key": secret,
            "X-LLM-Model": "test/model",
        }
        catalog = await client.post("/api/v1/llm/byok/models", headers=headers)
        assert catalog.json() == ["test/model"]
        private_url = await client.post(
            "/api/v1/llm/byok/models", headers={**headers, "X-LLM-Base-Url": "https://127.0.0.1"}
        )
        assert private_url.status_code == 400
        failed = await client.post(
            _FIRST + "/stream", headers=headers, json={"content": "Проверка личного API"}
        )
        assert failed.status_code == 200
        assert "event: error" in failed.text
        assert "event: done" not in failed.text
        assert secret not in failed.text
        assert seen == ["/openai/v1/models", "/openai/v1/chat/completions"]


def test_cloudru_switches_to_openrouter_when_both_keys_are_configured(
    test_settings_factory: Callable[..., Settings],
) -> None:
    settings = test_settings_factory()
    settings.llm_provider = "cloudru"
    settings.cloudru_api_key = SecretStr("test-cloudru")
    settings.openrouter_api_key = SecretStr("test-openrouter")
    assert settings.resolved_provider_chain == ("cloudru", "openrouter")
    assert settings.active_llm_model == "GigaChat/GigaChat-4-708B-A41"
