"""TDD-тесты фундамента Подэтапа 3A (настройки, блокировки, логи и ChatTransport DTO)."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import pytest
from pydantic import ValidationError

from app.config import Settings, get_settings
from app.core.concurrency import RuntimeLocks
from app.core.logging import SecretRedactingFilter, configure_logging

_TEST_JWT_SECRET = "test-secret-key-with-at-least-32-bytes-for-settings"


def _make_settings(**overrides: object) -> Settings:
    """Создаёт экземпляр Settings без чтения backend/.env для изолированной проверки."""
    params: dict[str, object] = {
        "_env_file": None,
        "jwt_secret": _TEST_JWT_SECRET,
    }
    params.update(overrides)
    return Settings(**params)  # type: ignore[arg-type]


def test_llm_settings_defaults_and_no_max_model_requests() -> None:
    """Проверяет дефолты OpenAI-провайдеров/max_tokens и отсутствие llm_max_model_requests."""
    settings = _make_settings()
    assert settings.llm_max_tokens == 2200
    assert settings.llm_provider == "mock"
    assert settings.cloudru_model == "Qwen/Qwen3-235B-A22B-Instruct-2507"
    assert settings.cloudru_base_url == "https://foundation-models.api.cloud.ru/v1"
    assert settings.cloudru_api_key is None
    assert settings.openrouter_model == "openrouter/free"
    assert settings.openrouter_base_url == "https://openrouter.ai/api/v1"
    assert settings.openrouter_api_key is None
    assert settings.llm_use_json_schema is False
    assert settings.frontend_dist_dir is None
    assert "llm_max_model_requests" not in Settings.model_fields


def test_app_settings_read_env_provider_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setenv("JWT_SECRET", _TEST_JWT_SECRET)
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free")
    get_settings.cache_clear()
    try:
        resolved = get_settings()
        assert resolved.openrouter_model == "meta-llama/llama-3.3-70b-instruct:free"
        assert resolved.active_llm_model == "meta-llama/llama-3.3-70b-instruct:free"
    finally:
        get_settings.cache_clear()


def test_llm_settings_empty_str_to_none() -> None:
    """Проверяет empty_str_to_none для опциональных ключей и FRONTEND_DIST_DIR."""
    blank = _make_settings(
        cloudru_api_key="   ",
        openrouter_api_key="  \t ",
        frontend_dist_dir="   ",
    )
    assert blank.cloudru_api_key is None
    assert blank.openrouter_api_key is None
    assert blank.frontend_dist_dir is None


def test_llm_prod_security_and_dev_overrides() -> None:
    """В prod запрещены http:// URL у провайдеров; в dev локальные стенды разрешены."""
    dev_local = _make_settings(
        llm_env="dev",
        cloudru_base_url="http://127.0.0.1:8080/v1",
        openrouter_base_url="http://127.0.0.1:8081/api/v1",
    )
    assert dev_local.cloudru_base_url == "http://127.0.0.1:8080/v1"
    assert dev_local.openrouter_base_url == "http://127.0.0.1:8081/api/v1"

    with pytest.raises(ValidationError, match="https://"):
        _make_settings(
            llm_env="prod",
            llm_provider="cloudru",
            cloudru_api_key="test-cloudru-key",
            cloudru_base_url="http://foundation-models.api.cloud.ru/v1",
        )

    with pytest.raises(ValidationError, match="https://"):
        _make_settings(
            llm_env="prod",
            llm_provider="openrouter",
            openrouter_api_key="test-or-key",
            openrouter_base_url="http://openrouter.ai/api/v1",
        )


def test_api_key_hidden_in_validation_error() -> None:
    """Проверяет, что hide_input_in_errors скрывает реальные секреты при ошибке валидации."""
    leaked_jwt = "super-secret-jwt-short"
    with pytest.raises(ValidationError) as jwt_exc:
        _make_settings(jwt_secret=leaked_jwt)
    assert leaked_jwt not in str(jwt_exc.value)

    leaked_api_key = "sk-or-v1-super-secret-extra-provider-key"
    bad_extra_json = json.dumps(
        [
            {
                "id": "mock",
                "base_url": "https://openrouter.ai/api/v1",
                "api_key": leaked_api_key,
                "model": "openrouter/free",
            }
        ]
    )
    with pytest.raises(ValidationError) as extra_exc:
        _make_settings(llm_extra_providers_json=bad_extra_json)
    assert leaked_api_key not in str(extra_exc.value)


def test_llm_prod_requires_api_keys() -> None:
    with pytest.raises(ValidationError, match="CLOUDRU_API_KEY"):
        _make_settings(llm_env="prod", llm_provider="cloudru", cloudru_api_key=None)
    with pytest.raises(ValidationError, match="OPENROUTER_API_KEY"):
        _make_settings(llm_env="prod", llm_provider="openrouter", openrouter_api_key=None)
    assert _make_settings(llm_env="prod", llm_provider="mock").llm_provider == "mock"


def test_runtime_locks_llm_cooldown_until_default_and_isolation() -> None:
    """Проверяет начальное значение llm_cooldown_until и независимость экземпляров."""
    first = RuntimeLocks()
    second = RuntimeLocks()
    assert isinstance(first.llm_cooldown_until, float)
    assert first.llm_cooldown_until == 0.0
    first.llm_cooldown_until = 42.5
    assert second.llm_cooldown_until == 0.0


def test_logging_redacts_access_token_urlsafe_basic_and_allows_harness_fields() -> None:
    """Проверяет маскирование access_token, URL-safe Basic, фильтры httpx/httpcore и 3 JSON-поля."""
    redacted_json = SecretRedactingFilter.redact('{"access_token": "tok-123-secret", "ok": 1}')
    redacted_kv = SecretRedactingFilter.redact("access_token=tok-456-secret status=200")
    redacted_basic = SecretRedactingFilter.redact("Basic abc_def-123~+/=")
    redacted_auth_hdr = SecretRedactingFilter.redact("Authorization: Basic abc_def-123~+/=")

    assert "tok-123-secret" not in redacted_json
    assert "access_token" in redacted_json
    assert "tok-456-secret" not in redacted_kv
    assert "access_token=" in redacted_kv
    assert "abc_def-123~+/=" not in redacted_basic
    assert "abc_def-123~+/=" not in redacted_auth_hdr
    assert redacted_basic == "Basic [REDACTED]"

    try:
        logger = configure_logging(log_format="json")
        for http_name in (
            "httpx",
            "httpcore",
            "httpcore.http11",
            "httpcore.connection",
            "httpcore.proxy",
            "httpcore.http2",
        ):
            http_logger = logging.getLogger(http_name)
            assert any(isinstance(flt, SecretRedactingFilter) for flt in http_logger.filters)

        formatter = logger.handlers[0].formatter
        assert formatter is not None
        record = logger.makeRecord(
            name="gupkamentor",
            level=logging.INFO,
            fn=__file__,
            lno=1,
            msg="Turn completed",
            args=(),
            exc_info=None,
            extra={
                "precached_prompt_tokens": 1901,
                "repair_triggered": True,
                "injection_flagged": False,
                "raw_prompt": "SECRET_SYSTEM_PROMPT",
            },
        )
        parsed = json.loads(formatter.format(record))
        assert parsed["precached_prompt_tokens"] == 1901
        assert parsed["repair_triggered"] is True
        assert parsed["injection_flagged"] is False
        assert "raw_prompt" not in parsed
    finally:
        configure_logging(log_format="text")


async def test_llm_chat_transport_dtos_and_backward_compatibility() -> None:
    """Проверяет DTO/протокол ChatTransport и сохранение LLMRequest/MaterialCatalogItem."""
    from app.llm import (
        AgentTurnResult,
        BeforePhysicalSendHook,
        ChatCompletionRequest,
        ChatCompletionResponse,
        ChatToolCall,
        ChatTransport,
        InsufficientRemainingTimeError,
        LLMRequest,
        MaterialCatalogItem,
        OnCompletionsHttpHook,
        TokenUsage,
        TurnTelemetry,
    )
    from app.schemas.dialog import AIEnvelope

    req = ChatCompletionRequest(messages=[{"role": "system", "content": "hi"}], session_id="p1:d1")
    assert req.function_call == "auto"
    assert req.max_tokens == 2200
    assert req.functions == []
    req.function_call = "none"
    assert req.function_call == "none"

    tool_call_dict = ChatToolCall(
        name="get_materials", arguments={"source_ids": ["M01"]}, state_id="state-1"
    )
    tool_call_str = ChatToolCall(name="get_materials", arguments='{"source_ids": ["M01"]}')
    assert isinstance(tool_call_dict.arguments, dict)
    assert isinstance(tool_call_str.arguments, str)

    usage = TokenUsage(prompt_tokens=10, completion_tokens=5, total_tokens=15)
    assert usage.precached_prompt_tokens == 0

    telemetry = TurnTelemetry()
    assert telemetry.model_requests_cnt == 0
    assert telemetry.auth_refresh_cnt == 0
    assert telemetry.repair_triggered is False
    assert telemetry.injection_flagged is False
    assert telemetry.queue_wait_ms == 0
    assert telemetry.prompt_tokens == 0
    assert telemetry.completion_tokens == 0
    assert telemetry.precached_prompt_tokens == 0
    assert telemetry.model_id == ""
    assert telemetry.tools_called == []

    envelope = AIEnvelope(mode="general", reply="Готов помочь с разбором проекта.")
    turn_result = AgentTurnResult(
        envelope=envelope,
        model_id="openrouter/free",
        prompt_version="v2.1",
        telemetry=telemetry,
    )
    assert turn_result.envelope.mode == "general"
    assert turn_result.read_source_codes == set()
    assert turn_result.agent_steps == []
    assert issubclass(InsufficientRemainingTimeError, Exception)

    class _FakeTransport:
        provider_name = "fake"
        cancel_cooldown_s = 0.0

        async def prepare_auth(self, *, deadline: float) -> None:
            await asyncio.sleep(0)

        async def complete(
            self,
            request: ChatCompletionRequest,
            *,
            deadline: float,
            before_physical_send: BeforePhysicalSendHook | None = None,
            on_completions_http: OnCompletionsHttpHook | None = None,
        ) -> ChatCompletionResponse:
            if before_physical_send is not None:
                before_physical_send(request, False)
            if on_completions_http is not None:
                on_completions_http(True)
                on_completions_http(False)
            return ChatCompletionResponse(finish_reason="stop", model_id="fake", text="{}")

        async def aclose(self) -> None:
            return None

    def _accept_transport(transport: ChatTransport) -> ChatTransport:
        return transport

    fake: ChatTransport = _accept_transport(_FakeTransport())
    resp = await fake.complete(req, deadline=100.0)
    assert resp.finish_reason == "stop"
    assert resp.usage == TokenUsage()

    # Контекстные DTO сохраняются для сборки входа и каталога материалов.
    assert LLMRequest is not None
    assert MaterialCatalogItem is not None
    assert isinstance(dict[str, Any](), dict)
