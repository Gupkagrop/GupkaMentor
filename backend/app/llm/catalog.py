"""Загрузка списка моделей из OpenAI-совместимого API с сетевыми ограничениями."""

import asyncio
import json
import re
from typing import cast

import httpx

from app.core.errors import AppError
from app.llm.byok import MODEL_ID_PATTERN, BYOKOverride, pinned_client

_MAX_CATALOG_BYTES = 2 * 1024 * 1024
_MAX_MODELS = 1000


async def fetch_model_ids(connection: BYOKOverride) -> list[str]:
    try:
        async with (
            asyncio.timeout(12),
            pinned_client(
                connection.canonical_host, connection.port, connection.pinned_ip, 10.0
            ) as client,
            client.stream(
                "GET",
                f"{connection.base_url}/models",
                headers={
                    "Authorization": f"Bearer {connection.api_key}",
                    "Accept-Encoding": "identity",
                },
            ) as response,
        ):
            response.raise_for_status()
            content = bytearray()
            async for chunk in response.aiter_raw():
                if len(content) + len(chunk) > _MAX_CATALOG_BYTES:
                    raise ValueError("Каталог превышает допустимый размер")
                content.extend(chunk)
            return _read_model_ids(content)
    except (httpx.HTTPError, TimeoutError, ValueError):
        raise AppError(
            "LLM_CATALOG_UNAVAILABLE",
            "Не удалось загрузить список моделей. Проверьте адрес и ключ "
            "или введите ID модели вручную.",
            502,
        ) from None


def _read_model_ids(content: bytearray) -> list[str]:
    payload: object = json.loads(content)
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ValueError("Некорректный формат каталога моделей")
    models: set[str] = set()
    for item in cast(list[object], payload["data"]):
        model = item.get("id") if isinstance(item, dict) else None
        if isinstance(model, str) and re.fullmatch(MODEL_ID_PATTERN, model):
            models.add(model)
        if len(models) >= _MAX_MODELS:
            break
    return sorted(models, key=str.casefold)
