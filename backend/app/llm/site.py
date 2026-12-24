"""Каталог моделей сайта, политика маршрутизации и серверные ключи."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import replace
from typing import Annotated

from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, Header
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import LLMProviderDep, SessionFactoryDep, SettingsDep
from app.config import Settings
from app.core.errors import AppError
from app.llm.base import (
    BeforePhysicalSendHook,
    ChatCompletionRequest,
    ChatCompletionResponse,
    ChatTransport,
    OnCompletionsHttpHook,
)
from app.llm.byok import (
    MODEL_ID_PATTERN,
    BYOKOverrideDep,
    pinned_client,
    resolve_turn_transport,
    valid_provider_key,
    validate_byok_base_url,
)
from app.llm.limits import ModelLimits
from app.llm.openai_compat import OpenAICompatibleProvider
from app.llm.registry import ProviderChainTransport, ProviderEntry, build_environment_entry
from app.services.quotas import get_runtime_value

SITE_LLM_KEY = "llm_site_configuration"
PROVIDER_ID_PATTERN = r"^[a-z0-9][a-z0-9_-]{0,31}$"
SELECTION_PATTERN = r"^[a-z0-9][a-z0-9_-]{0,31}\|[A-Za-z0-9._:/-]{1,128}$"
ModelId = Annotated[str, Field(pattern=MODEL_ID_PATTERN)]
SelectionId = Annotated[str, Field(pattern=SELECTION_PATTERN)]


class ProviderInfo(BaseModel):
    id: str
    name: str
    base_url: str = ""
    models: list[ModelId]
    managed: bool = False
    can_edit_models: bool = True


class ManagedProviderInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    base_url: str = Field(min_length=1, max_length=512)
    models: list[ModelId] = Field(min_length=1, max_length=50)
    api_key: SecretStr | None = None

    @field_validator("api_key")
    @classmethod
    def check_key(cls, key: SecretStr | None) -> SecretStr | None:
        if key is not None and not valid_provider_key(key.get_secret_value()):
            raise ValueError("Некорректный формат API-ключа")
        return key


class ManagedProvider(ProviderInfo):
    encrypted_key: str


class SitePolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chain: list[SelectionId] = Field(min_length=1, max_length=8)
    published: list[SelectionId] = Field(default_factory=list, max_length=100)


class SiteConfiguration(BaseModel):
    providers: dict[str, ManagedProvider] = Field(default_factory=dict)
    environment_models: dict[str, list[ModelId]] = Field(default_factory=dict)
    policy: SitePolicy | None = None
    model_limits: dict[SelectionId, ModelLimits] = Field(default_factory=dict)


class SiteAdminOut(BaseModel):
    providers: list[ProviderInfo]
    chain: list[str]
    published: list[str]
    can_add_providers: bool
    model_limits: dict[SelectionId, ModelLimits]
    output_hard_cap: int


class SiteModel(BaseModel):
    id: str
    provider: str
    provider_name: str
    model: str


async def read_site_configuration(session: AsyncSession) -> SiteConfiguration:
    value = await get_runtime_value(session, SITE_LLM_KEY, None)
    return SiteConfiguration() if value is None else SiteConfiguration.model_validate(value)


def _cipher(settings: Settings) -> Fernet:
    try:
        return Fernet(
            settings.llm_credentials_key.get_secret_value() if settings.llm_credentials_key else ""
        )
    except ValueError:
        raise AppError(
            "LLM_CREDENTIAL_STORAGE_UNAVAILABLE",
            "Серверное хранилище ключей не настроено",
            503,
        ) from None


def can_encrypt(settings: Settings) -> bool:
    try:
        _cipher(settings)
    except AppError:
        return False
    return True


def encrypt_key(settings: Settings, key: str) -> str:
    return _cipher(settings).encrypt(key.encode("ascii")).decode("ascii")


def _environment_providers(settings: Settings) -> dict[str, ProviderInfo]:
    result = (
        {
            "mock": ProviderInfo(id="mock", name="Mock", models=["mock"], can_edit_models=False),
        }
        if settings.llm_env == "dev"
        else {}
    )
    if settings.cloudru_api_key and settings.cloudru_api_key.get_secret_value().strip():
        result["cloudru"] = ProviderInfo(
            id="cloudru", name="Cloud.ru", models=[settings.cloudru_model]
        )
    if settings.openrouter_api_key and settings.openrouter_api_key.get_secret_value().strip():
        result["openrouter"] = ProviderInfo(
            id="openrouter", name="OpenRouter", models=[settings.openrouter_model]
        )
    for provider_id, provider in settings.extra_llm_providers.items():
        result[provider_id] = ProviderInfo(
            id=provider_id, name=provider_id, models=[provider.model]
        )
    return result


def provider_catalog(config: SiteConfiguration, settings: Settings) -> dict[str, ProviderInfo]:
    result = _environment_providers(settings)
    for provider_id, models in config.environment_models.items():
        if provider_id in result and provider_id != "mock":
            result[provider_id].models = list(dict.fromkeys([*result[provider_id].models, *models]))
    for provider in config.providers.values():
        if provider.id not in result:
            result[provider.id] = ProviderInfo.model_validate(
                provider.model_dump(exclude={"encrypted_key"})
            )
    return result


def default_chain(settings: Settings) -> list[str]:
    available = _environment_providers(settings)
    return [
        f"{provider}|{available[provider].models[0]}"
        for provider in settings.resolved_provider_chain
        if provider in available
    ]


def available_model(selection: str, providers: dict[str, ProviderInfo]) -> bool:
    provider, _, model = selection.partition("|")
    return provider in providers and model in providers[provider].models


def validate_site_policy(policy: SitePolicy, providers: dict[str, ProviderInfo]) -> None:
    if any(not available_model(model, providers) for model in policy.chain + policy.published):
        raise AppError("LLM_MODEL_NOT_AVAILABLE", "Модель отсутствует в каталоге провайдеров", 409)
    identities = [selection.partition("|")[0] for selection in policy.chain]
    if len(set(identities)) != len(identities) or len(set(policy.published)) != len(
        policy.published
    ):
        raise AppError("LLM_POLICY_DUPLICATE", "В настройках маршрутизации есть дубликаты", 422)


def public_models(config: SiteConfiguration, settings: Settings) -> list[SiteModel]:
    if config.policy is None:
        return []
    providers = provider_catalog(config, settings)
    result: list[SiteModel] = []
    for selection in config.policy.published:
        if available_model(selection, providers):
            provider, _, model = selection.partition("|")
            result.append(
                SiteModel(
                    id=selection,
                    provider=provider,
                    provider_name=providers[provider].name,
                    model=model,
                )
            )
    return result


def primary_model(config: SiteConfiguration, settings: Settings) -> tuple[str, str]:
    if config.policy is None:
        return settings.primary_llm_provider, settings.active_llm_model
    catalog = provider_catalog(config, settings)
    for selection in config.policy.chain:
        if available_model(selection, catalog):
            provider, _, model = selection.partition("|")
            return provider, model
    return settings.primary_llm_provider, settings.active_llm_model


class _ManagedTransport:
    """Проверяет DNS при каждом подключении и закрепляет публичный IP с сохранением TLS."""

    cancel_cooldown_s = 0.0

    def __init__(self, provider: ManagedProvider, model: str, settings: Settings) -> None:
        self.provider_name = provider.id
        self._provider = provider
        self._model = model
        self._settings = settings

    async def prepare_auth(self, *, deadline: float) -> None:
        """Авторизация передаётся в запросе к API."""

    async def complete(
        self,
        request: ChatCompletionRequest,
        *,
        deadline: float,
        before_physical_send: BeforePhysicalSendHook | None = None,
        on_completions_http: OnCompletionsHttpHook | None = None,
    ) -> ChatCompletionResponse:
        try:
            url, host, port, ip = await validate_byok_base_url(
                self._provider.base_url, allowed_hosts=None
            )
            key = (
                _cipher(self._settings)
                .decrypt(self._provider.encrypted_key.encode())
                .decode("ascii")
            )
        except (AppError, InvalidToken):
            raise AppError("LLM_PROVIDER_ERROR", "Провайдер сайта недоступен", 502) from None
        timeout = float(self._settings.llm_turn_deadline_s)
        async with pinned_client(host, port, ip, timeout) as client:
            transport = OpenAICompatibleProvider(
                provider_name=self.provider_name,
                base_url=url,
                api_key=key,
                model=self._model,
                timeout_s=timeout,
                client=client,
            )
            return await transport.complete(
                request,
                deadline=deadline,
                before_physical_send=before_physical_send,
                on_completions_http=on_completions_http,
            )

    async def aclose(self) -> None:
        """Клиент закрывается при завершении отдельного запроса."""


@asynccontextmanager
async def open_site_chain(
    default: ChatTransport, config: SiteConfiguration, settings: Settings, chain: list[str]
) -> AsyncIterator[ProviderChainTransport]:
    catalog = provider_catalog(config, settings)
    reusable = (
        {(entry.name, entry.model): entry for entry in default.entries}
        if isinstance(default, ProviderChainTransport)
        else {}
    )
    async with AsyncExitStack() as stack:
        entries: list[ProviderEntry] = []
        for reference in chain:
            provider_id, _, model = reference.partition("|")
            limits = config.model_limits.get(reference)
            if catalog[provider_id].managed:
                managed = _ManagedTransport(config.providers[provider_id], model, settings)
                entries.append(ProviderEntry(provider_id, managed, model, 4, limits))
                continue
            entry = reusable.get((provider_id, model))
            if entry is None:
                entry = build_environment_entry(provider_id, settings, model)
                stack.push_async_callback(entry.transport.aclose)
            entries.append(replace(entry, limits=limits))
        yield ProviderChainTransport(tuple(entries))


async def _site_turn_transport(
    default: LLMProviderDep,
    settings: SettingsDep,
    session_factory: SessionFactoryDep,
    byok: BYOKOverrideDep,
    selected: Annotated[
        str | None, Header(alias="X-LLM-Site-Model", pattern=SELECTION_PATTERN)
    ] = None,
) -> AsyncIterator[ChatTransport]:
    if byok is not None:
        if selected is not None:
            raise AppError("LLM_MODE_CONFLICT", "Выберите один режим модели ИИ", 400)
        async with resolve_turn_transport(default, byok, settings) as transport:
            yield transport
        return
    try:
        async with asyncio.timeout(settings.llm_turn_deadline_s), session_factory() as session:
            config = await read_site_configuration(session)
    except TimeoutError:
        raise AppError(
            "LLM_TIMEOUT", "Не удалось загрузить модель до истечения времени", 504
        ) from None
    chain = _turn_chain(config, settings, selected)
    if not chain:
        yield default
        return
    async with open_site_chain(default, config, settings, chain) as transport:
        yield transport


def _turn_chain(config: SiteConfiguration, settings: Settings, selected: str | None) -> list[str]:
    if config.policy is None:
        if selected is None:
            return default_chain(settings) if config.model_limits else []
    else:
        catalog = provider_catalog(config, settings)
        if selected is None:
            return [item for item in config.policy.chain if available_model(item, catalog)]
        if selected in config.policy.published and available_model(selected, catalog):
            return [selected]
    raise AppError(
        "LLM_MODEL_NOT_AVAILABLE",
        "Модель сайта больше недоступна. Выберите другую модель или «Авто».",
        409,
    )


SiteTurnTransportDep = Annotated[ChatTransport, Depends(_site_turn_transport)]
