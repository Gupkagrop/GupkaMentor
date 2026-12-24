"""Управление провайдерами и маршрутизацией ИИ для администратора."""

import asyncio
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Path, Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import (
    DbSessionDep,
    LLMProviderDep,
    LocksDep,
    RateLimiterDep,
    SessionFactoryDep,
    SettingsDep,
)
from app.api.v1.admin import AdminDep
from app.config import Settings
from app.core.errors import COMMON_ERROR_RESPONSES, AppError
from app.llm.base import ChatCompletionRequest, TurnTelemetry
from app.llm.byok import validate_byok_base_url
from app.llm.gateway import LLMGateway
from app.llm.limits import ModelLimits
from app.llm.site import (
    PROVIDER_ID_PATTERN,
    SITE_LLM_KEY,
    ManagedProvider,
    ManagedProviderInput,
    ModelId,
    SelectionId,
    SiteAdminOut,
    SiteConfiguration,
    SitePolicy,
    available_model,
    can_encrypt,
    default_chain,
    encrypt_key,
    open_site_chain,
    provider_catalog,
    read_site_configuration,
    validate_site_policy,
)
from app.services.admin import write_audit_event
from app.services.quotas import set_runtime_value
from app.storage.database import begin_immediate

router = APIRouter(prefix="/api/v1/admin/llm", tags=["admin"], responses=COMMON_ERROR_RESPONSES)
ProviderId = Annotated[str, Path(pattern=PROVIDER_ID_PATTERN)]


class EnvironmentModelsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    models: list[ModelId] = Field(max_length=50)


class SelectedModelInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: SelectionId


class ModelLimitsInput(SelectedModelInput):
    limits: ModelLimits


class ModelCheckOut(BaseModel):
    model: str
    duration_ms: int
    prompt_tokens: int | None
    completion_tokens: int | None


def _admin_view(config: SiteConfiguration, settings: Settings) -> SiteAdminOut:
    return SiteAdminOut(
        providers=list(provider_catalog(config, settings).values()),
        chain=config.policy.chain if config.policy else default_chain(settings),
        published=config.policy.published if config.policy else [],
        can_add_providers=can_encrypt(settings),
        model_limits=config.model_limits,
        output_hard_cap=settings.llm_max_tokens,
    )


@router.get("")
async def admin_llm_configuration(
    _admin: AdminDep, session: DbSessionDep, settings: SettingsDep
) -> SiteAdminOut:
    return _admin_view(await read_site_configuration(session), settings)


def _require_model(config: SiteConfiguration, settings: Settings, model: str) -> None:
    if not available_model(model, provider_catalog(config, settings)):
        raise AppError("LLM_MODEL_NOT_AVAILABLE", "Модель отсутствует в каталоге провайдеров", 409)


def _prune_model_limits(config: SiteConfiguration, settings: Settings, provider_id: str) -> None:
    catalog = provider_catalog(config, settings)
    config.model_limits = {
        model: limits
        for model, limits in config.model_limits.items()
        if model.partition("|")[0] != provider_id or available_model(model, catalog)
    }


@router.put("/limits")
async def update_model_limits(
    payload: ModelLimitsInput, admin: AdminDep, factory: SessionFactoryDep, settings: SettingsDep
) -> SiteAdminOut:
    output = payload.limits.max_output_tokens
    if output is not None and output > settings.llm_max_tokens:
        raise AppError(
            "LLM_OUTPUT_LIMIT_TOO_HIGH",
            f"Выходной лимит должен быть не выше серверного предела {settings.llm_max_tokens}",
            422,
        )
    async with begin_immediate(factory) as session:
        config = await read_site_configuration(session)
        _require_model(config, settings, payload.model)
        if output is None and payload.limits.max_input_tokens is None:
            config.model_limits.pop(payload.model, None)
        else:
            config.model_limits[payload.model] = payload.limits
        await set_runtime_value(session, SITE_LLM_KEY, config.model_dump(), admin.id)
        write_audit_event(
            session,
            actor_id=admin.id,
            action="llm_model_limits_updated",
            target_type="llm",
            target_id=payload.model,
            details=payload.limits.model_dump(),
        )
    return _admin_view(config, settings)


@router.post("/check")
async def check_llm_model(
    payload: SelectedModelInput,
    admin: AdminDep,
    factory: SessionFactoryDep,
    settings: SettingsDep,
    default: LLMProviderDep,
    locks: LocksDep,
    rate_limiter: RateLimiterDep,
) -> ModelCheckOut:
    """Проверяет один выбранный маршрут без резерва и данных чата или проекта."""
    rate_limiter.check_ip_limit("admin_llm_check", admin.id, 6)
    async with factory() as session:
        config = await read_site_configuration(session)
    _require_model(config, settings, payload.model)
    loop = asyncio.get_running_loop()
    start = loop.time()
    deadline = start + min(45, settings.llm_turn_deadline_s)
    request = ChatCompletionRequest(
        messages=[{"role": "user", "content": "Reply with OK."}],
        session_id=f"admin-check:{uuid4()}",
        function_call="none",
        max_tokens=min(128, settings.llm_max_tokens),
    )
    try:
        async with open_site_chain(default, config, settings, [payload.model]) as transport:
            gateway = LLMGateway(transport, locks, settings)
            await gateway.prepare_auth(deadline=deadline)
            response = await gateway.call_model(
                request, deadline=deadline, min_remaining_s=1, telemetry=TurnTelemetry()
            )
    except TimeoutError:
        raise AppError("LLM_TIMEOUT", "Модель не ответила за время проверки", 504) from None
    if not response.text or not response.text.strip():
        raise AppError("LLM_PROBE_EMPTY", "Модель вернула пустой ответ", 502)
    return ModelCheckOut(
        model=payload.model,
        duration_ms=round((loop.time() - start) * 1000),
        prompt_tokens=response.usage.prompt_tokens or None,
        completion_tokens=response.usage.completion_tokens or None,
    )


@router.put("/policy")
async def update_llm_policy(
    policy: SitePolicy, admin: AdminDep, factory: SessionFactoryDep, settings: SettingsDep
) -> SiteAdminOut:
    async with begin_immediate(factory) as session:
        config = await read_site_configuration(session)
        validate_site_policy(policy, provider_catalog(config, settings))
        config.policy = policy
        await set_runtime_value(session, SITE_LLM_KEY, config.model_dump(), admin.id)
        write_audit_event(
            session, actor_id=admin.id, action="llm_policy_updated", target_type="llm"
        )
    return _admin_view(config, settings)


@router.put("/providers/{provider_id}")
async def upsert_llm_provider(
    provider_id: ProviderId,
    payload: ManagedProviderInput,
    admin: AdminDep,
    factory: SessionFactoryDep,
    settings: SettingsDep,
) -> SiteAdminOut:
    if (
        provider_id in {"mock", "cloudru", "openrouter", "byok"}
        or provider_id in settings.extra_llm_providers
    ):
        raise AppError("LLM_PROVIDER_RESERVED", "Этот идентификатор используется сервером", 409)
    url, _, _, _ = await validate_byok_base_url(payload.base_url, allowed_hosts=None)
    async with begin_immediate(factory) as session:
        config = await read_site_configuration(session)
        previous = config.providers.get(provider_id)
        if previous is None and len(config.providers) >= 20:
            raise AppError("LLM_PROVIDER_LIMIT", "Добавлено максимальное число провайдеров", 409)
        if payload.api_key is not None:
            encrypted = encrypt_key(settings, payload.api_key.get_secret_value())
        elif previous is not None and previous.base_url == url:
            encrypted = previous.encrypted_key
        else:
            raise AppError(
                "LLM_PROVIDER_KEY_REQUIRED", "При добавлении или смене адреса нужен новый ключ", 422
            )
        config.providers[provider_id] = ManagedProvider(
            id=provider_id,
            name=payload.name,
            base_url=url,
            managed=True,
            models=list(dict.fromkeys(payload.models)),
            encrypted_key=encrypted,
        )
        if config.policy:
            validate_site_policy(config.policy, provider_catalog(config, settings))
        _prune_model_limits(config, settings, provider_id)
        await set_runtime_value(session, SITE_LLM_KEY, config.model_dump(), admin.id)
        write_audit_event(
            session,
            actor_id=admin.id,
            action="llm_provider_saved",
            target_type="llm",
            target_id=provider_id,
        )
    return _admin_view(config, settings)


@router.put("/providers/{provider_id}/models")
async def update_environment_models(
    provider_id: ProviderId,
    payload: EnvironmentModelsInput,
    admin: AdminDep,
    factory: SessionFactoryDep,
    settings: SettingsDep,
) -> SiteAdminOut:
    async with begin_immediate(factory) as session:
        config = await read_site_configuration(session)
        provider = provider_catalog(config, settings).get(provider_id)
        if provider is None or provider.managed or provider.id == "mock":
            raise AppError("LLM_PROVIDER_NOT_FOUND", "Провайдер из окружения не найден", 404)
        config.environment_models[provider_id] = list(dict.fromkeys(payload.models))
        if config.policy:
            validate_site_policy(config.policy, provider_catalog(config, settings))
        _prune_model_limits(config, settings, provider_id)
        await set_runtime_value(session, SITE_LLM_KEY, config.model_dump(), admin.id)
        write_audit_event(
            session,
            actor_id=admin.id,
            action="llm_environment_models_saved",
            target_type="llm",
            target_id=provider_id,
        )
    return _admin_view(config, settings)


@router.delete("/providers/{provider_id}", status_code=204)
async def delete_llm_provider(
    provider_id: ProviderId, admin: AdminDep, factory: SessionFactoryDep, settings: SettingsDep
) -> Response:
    async with begin_immediate(factory) as session:
        config = await read_site_configuration(session)
        if config.providers.pop(provider_id, None) is None:
            raise AppError("LLM_PROVIDER_NOT_FOUND", "Добавленный провайдер не найден", 404)
        if config.policy:
            validate_site_policy(config.policy, provider_catalog(config, settings))
        _prune_model_limits(config, settings, provider_id)
        await set_runtime_value(session, SITE_LLM_KEY, config.model_dump(), admin.id)
        write_audit_event(
            session,
            actor_id=admin.id,
            action="llm_provider_deleted",
            target_type="llm",
            target_id=provider_id,
        )
    return Response(status_code=204)
