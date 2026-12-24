"""Лимиты одного физического вызова модели сайта."""

import json
from collections.abc import Iterator
from contextlib import contextmanager

from pydantic import BaseModel, ConfigDict, Field

from app.core.errors import AppError
from app.llm.base import ChatCompletionRequest


class ModelLimits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_input_tokens: int | None = Field(default=None, ge=128, le=262_144)
    max_output_tokens: int | None = Field(default=None, ge=1, le=8192)


def estimate_input_tokens(request: ChatCompletionRequest) -> int:
    """Консервативная оценка для API с неизвестным токенизатором."""
    prompt = (request.messages, request.functions, request.response_format)
    encoded = json.dumps(prompt, ensure_ascii=False, separators=(",", ":"), default=str)
    return len(encoded.encode("utf-8")) + 16 * len(request.messages) + 32


@contextmanager
def enforce_model_limits(
    request: ChatCompletionRequest, limits: ModelLimits | None
) -> Iterator[None]:
    if limits is None:
        yield
        return
    if limits.max_input_tokens is not None:
        estimated = estimate_input_tokens(request)
        if estimated > limits.max_input_tokens:
            raise AppError(
                "LLM_INPUT_LIMIT_EXCEEDED",
                "Контекст превышает лимит модели. Сократите сообщение или выберите другую модель.",
                422,
                details={
                    "estimated_input_tokens": estimated,
                    "max_input_tokens": limits.max_input_tokens,
                },
            )
    saved = request.max_tokens
    try:
        if limits.max_output_tokens is not None:
            request.max_tokens = min(saved, limits.max_output_tokens)
        yield
    finally:
        request.max_tokens = saved
