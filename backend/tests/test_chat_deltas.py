"""Проверки потокового ответа, ошибок и лимитов."""

import asyncio
import json

import httpx
import pytest

from app.api.v1 import chat, dialogs
from app.core.errors import AppError
from app.llm.base import ChatCompletionRequest
from app.llm.openai_compat import OpenAICompatibleProvider


@pytest.mark.parametrize("route", [chat, dialogs])
def test_retry_delay(route):
    for value, expected in [("17", 17), ("800", 5), ("x", 5)]:
        error = AppError(
            code="LLM_BUSY", message="Занято", status_code=429, headers={"Retry-After": value}
        )
        assert route._make_safe_error_event(error).data["retry_after_seconds"] == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("broken", [False, True])
async def test_delta_transport(broken):
    seen = []

    async def consume(text):
        seen.append(text)

    class Stream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b": keepalive\r\n\r\n"
            for word in ("Раз", " два"):
                chunk = json.dumps(
                    {"choices": [{"delta": {"content": word, "reasoning": "hidden"}}]},
                    ensure_ascii=False,
                )
                data = f"data: {chunk}\r\n\r\n".encode()
                for byte in data:
                    yield bytes([byte])
                assert seen[-1] == word
            if not broken:
                yield b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n'

    def handler(req):
        assert json.loads(req.content)["stream"]
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=Stream())

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OpenAICompatibleProvider(
            provider_name="test",
            base_url="https://example.invalid",
            api_key="test",
            model="test",
            client=client,
        )
        request = ChatCompletionRequest(
            messages=[{"role": "user", "content": "Привет"}],
            session_id="chat:test",
            on_delta=consume,
        )
        call = provider.complete(request, deadline=asyncio.get_running_loop().time() + 5)
        if broken:
            with pytest.raises(AppError):
                await call
        else:
            assert (await call).text == "Раз два"
        assert seen == ["Раз", " два"]


@pytest.mark.asyncio
async def test_provider_metrics(monkeypatch, caplog):
    from collections import defaultdict, deque

    from app.llm import metrics

    monkeypatch.setattr(metrics, "_samples", defaultdict(lambda: deque(maxlen=200)))
    caplog.set_level("INFO", logger="gupkamentor.llm.metrics")
    request = ChatCompletionRequest(messages=[], session_id="local")
    timing = metrics.TurnTelemetry(queue_wait_ms=100)
    with metrics.observe("test", "model", request, False, telemetry=timing, fallback=True):
        timing.queue_wait_ms += 25
        request.first_delta_at = asyncio.get_running_loop().time()
    request.first_delta_at = None
    with pytest.raises(TimeoutError), metrics.observe("test", "model", request, True):
        raise TimeoutError
    with metrics.observe("byok", "private", request, False):
        pass
    (row,) = metrics.provider_stats()
    assert (row.attempts, row.errors, row.repairs) == (2, 1, 1)
    assert row.first_text_p95_ms is not None
    assert (row.queue_p95_ms, row.fallback_attempts) == (25, 1)
    assert row.last_event.failed
    assert [(e.failed, e.fallback) for e in row.incidents] == [(True, False), (False, True)]
    attempts = [
        record for record in caplog.records if getattr(record, "event", None) == "llm_attempt"
    ]
    assert [(r.queue_wait_ms, r.fallback, r.outcome) for r in attempts] == [
        (25, True, "succeeded"),
        (0, False, "failed"),
    ]
    assert attempts[0].first_text_ms >= 0
    assert attempts[1].first_text_ms is None


@pytest.mark.asyncio
async def test_partial_text_blocks_retry_and_failover():
    from app.config import Settings
    from app.core.concurrency import RuntimeLocks
    from app.llm.base import TurnTelemetry
    from app.llm.gateway import LLMGateway
    from app.llm.registry import ProviderChainTransport, ProviderEntry

    calls = []
    seen = []

    async def consume(text):
        seen.append(text)

    class Broken(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'data: {"choices":[{"delta":{"content":"partial"}}]}\n\n'
            raise httpx.ReadError("disconnect")

    def handler(req):
        calls.append(req.url.host)
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=Broken())

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        entries = tuple(
            ProviderEntry(
                name,
                OpenAICompatibleProvider(
                    provider_name=name,
                    base_url=f"https://{name}.invalid",
                    api_key="test",
                    model="test",
                    client=client,
                ),
                "test",
            )
            for name in ("first", "next")
        )
        gateway = LLMGateway(
            ProviderChainTransport(entries),
            RuntimeLocks(),
            Settings(_env_file=None, jwt_secret="a" * 40),
        )
        request = ChatCompletionRequest(
            messages=[{"role": "user", "content": "Вопрос"}],
            session_id="chat:test",
            on_delta=consume,
        )
        with pytest.raises(AppError):
            await gateway.call_model(
                request,
                deadline=asyncio.get_running_loop().time() + 45,
                min_remaining_s=1,
                telemetry=TurnTelemetry(),
            )
    assert seen == ["partial"]
    assert calls == ["first.invalid"]
