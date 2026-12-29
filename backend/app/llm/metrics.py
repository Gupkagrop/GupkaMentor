"""Скользящее окно без содержимого сообщений и пользовательских идентификаторов."""

import asyncio
import logging
import math
from collections import defaultdict, deque
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import NamedTuple

from pydantic import BaseModel

from app.llm.base import ChatCompletionRequest, TurnTelemetry


class ProviderEvent(BaseModel):
    at: datetime
    failed: bool
    fallback: bool
    duration_ms: int


class ProviderStats(BaseModel):
    last_event: ProviderEvent
    incidents: list[ProviderEvent]
    provider: str
    model: str
    attempts: int
    errors: int
    repairs: int
    p95_ms: int
    queue_p95_ms: int
    fallback_attempts: int
    first_text_p95_ms: int | None


class Sample(NamedTuple):
    duration: int
    first: int | None
    failed: bool
    repair: bool
    queue_ms: int
    fallback: bool
    at: datetime


_samples: dict[tuple[str, str], deque[Sample]] = defaultdict(lambda: deque(maxlen=200))
logger = logging.getLogger("gupkamentor.llm.metrics")


@contextmanager
def observe(
    provider: str,
    model: str,
    request: ChatCompletionRequest,
    repair: bool,
    *,
    telemetry: TurnTelemetry | None = None,
    fallback: bool = False,
) -> Iterator[None]:
    if provider in ("mock", "byok"):
        yield
        return
    clock = asyncio.get_running_loop().time
    start = clock()
    queue_before = telemetry.queue_wait_ms if telemetry else 0
    failed = False
    try:
        yield
    except Exception:
        failed = True
        raise
    finally:
        task = asyncio.current_task()
        if not task or not task.cancelling():
            first = request.first_delta_at
            sample = Sample(
                round((clock() - start) * 1000),
                round((first - start) * 1000) if first is not None and first >= start else None,
                failed,
                repair,
                telemetry.queue_wait_ms - queue_before if telemetry else 0,
                fallback,
                datetime.now(UTC),
            )
            _samples[provider, model].append(sample)
            logger.info(
                "Замер попытки LLM",
                extra={
                    "event": "llm_attempt",
                    "provider": provider,
                    "duration_ms": sample.duration,
                    "queue_wait_ms": sample.queue_ms,
                    "first_text_ms": sample.first,
                    "fallback": fallback,
                    "outcome": "failed" if failed else "succeeded",
                },
            )


def _p95(values: list[int]) -> int:
    return sorted(values)[math.ceil(len(values) * 0.95) - 1]


def provider_stats() -> list[ProviderStats]:
    result = []
    for (provider, model), window in sorted(_samples.items()):
        samples = list(window)
        first = [s.first for s in samples if s.first is not None]
        events = [
            ProviderEvent(at=s.at, failed=s.failed, fallback=s.fallback, duration_ms=s.duration)
            for s in reversed(samples)
        ]
        result.append(
            ProviderStats(
                last_event=events[0],
                incidents=[ev for ev in events if ev.failed or ev.fallback][:25],
                provider=provider,
                model=model,
                attempts=len(samples),
                queue_p95_ms=_p95([s.queue_ms for s in samples]),
                fallback_attempts=sum(s.fallback for s in samples),
                errors=sum(s.failed for s in samples),
                repairs=sum(s.repair for s in samples),
                p95_ms=_p95([s.duration for s in samples]),
                first_text_p95_ms=_p95(first) if first else None,
            )
        )
    return result
