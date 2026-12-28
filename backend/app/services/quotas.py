"""Квоты ИИ по суткам UTC+5, runtime-настройки платформы и трекинг активности пользователей."""

from __future__ import annotations

import contextlib
from datetime import UTC, datetime, time, timedelta, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.core.errors import AppError
from app.storage.database import begin_immediate
from app.storage.models import (
    AgentRun,
    AppRuntimeSetting,
    ChatLlmRun,
    User,
    UserDailyActivity,
    utc_now,
)

UTC5_TZ = timezone(timedelta(hours=5))
UTC5_NAME = "Asia/Yekaterinburg"

KEY_DAILY_TURN_LIMIT_PER_USER = "daily_turn_limit_per_user"
KEY_DAILY_TURN_LIMIT_GLOBAL = "daily_turn_limit_global"
KEY_REGISTRATION_MODE = "registration_mode"
KEY_MAINTENANCE_MODE = "maintenance_mode"
KEY_MAINTENANCE_MESSAGE = "maintenance_message"

RegistrationMode = Literal["env", "open", "invite_only", "closed"]
_VALID_REGISTRATION_MODES = frozenset({"env", "open", "invite_only", "closed"})
_EXCLUDED_PROVIDERS = frozenset({"mock", "byok"})
_ACTIVITY_THROTTLE = timedelta(minutes=15)


def utc5_day_bounds(now_utc: datetime | None = None) -> tuple[str, datetime, datetime]:
    """Возвращает (YYYY-MM-DD, start_utc, next_start_utc) для текущих суток UTC+5."""
    current = now_utc.astimezone(UTC) if now_utc is not None else utc_now()
    local_date = current.astimezone(UTC5_TZ).date()
    start_utc = datetime.combine(local_date, time.min, tzinfo=UTC5_TZ).astimezone(UTC)
    next_start_utc = start_utc + timedelta(days=1)
    return local_date.isoformat(), start_utc, next_start_utc


async def get_runtime_value(
    session: AsyncSession,
    key: str,
    default: Any,
) -> Any:
    """Читает runtime-значение из app_runtime_settings или возвращает default при отсутствии."""
    row = await session.get(AppRuntimeSetting, key)
    if row is None or not isinstance(row.value_json, dict) or "value" not in row.value_json:
        return default
    return row.value_json["value"]


async def set_runtime_value(
    session: AsyncSession,
    key: str,
    value: Any,
    actor_id: str | None,
) -> None:
    """Создаёт или обновляет запись в app_runtime_settings (сохраняя явный None)."""
    now = utc_now()
    row = await session.get(AppRuntimeSetting, key)
    if row is None:
        session.add(
            AppRuntimeSetting(
                key=key,
                value_json={"value": value},
                updated_by=actor_id,
                updated_at=now,
            )
        )
    else:
        row.value_json = {"value": value}
        row.updated_by = actor_id
        row.updated_at = now


async def get_runtime_settings_snapshot(
    session: AsyncSession,
    settings: Settings,
) -> dict[str, Any]:
    """Загружает эффективные runtime-настройки с fallback на .env одним SELECT."""
    keys = (
        KEY_DAILY_TURN_LIMIT_PER_USER,
        KEY_DAILY_TURN_LIMIT_GLOBAL,
        KEY_REGISTRATION_MODE,
        KEY_MAINTENANCE_MODE,
        KEY_MAINTENANCE_MESSAGE,
    )
    rows = (
        await session.scalars(select(AppRuntimeSetting).where(AppRuntimeSetting.key.in_(keys)))
    ).all()
    raw: dict[str, Any] = {}
    for row in rows:
        if isinstance(row.value_json, dict) and "value" in row.value_json:
            raw[row.key] = row.value_json["value"]

    reg_mode = raw.get(KEY_REGISTRATION_MODE, "env")
    if reg_mode not in _VALID_REGISTRATION_MODES:
        reg_mode = "env"

    maint_msg = raw.get(KEY_MAINTENANCE_MESSAGE)
    if maint_msg is not None and not isinstance(maint_msg, str):
        maint_msg = None

    return {
        KEY_DAILY_TURN_LIMIT_PER_USER: raw.get(
            KEY_DAILY_TURN_LIMIT_PER_USER, settings.daily_turn_limit_per_user
        ),
        KEY_DAILY_TURN_LIMIT_GLOBAL: raw.get(
            KEY_DAILY_TURN_LIMIT_GLOBAL, settings.daily_turn_limit_global
        ),
        KEY_REGISTRATION_MODE: reg_mode,
        KEY_MAINTENANCE_MODE: bool(raw.get(KEY_MAINTENANCE_MODE, False)),
        KEY_MAINTENANCE_MESSAGE: maint_msg,
        "has_user_limit_override": KEY_DAILY_TURN_LIMIT_PER_USER in raw,
        "has_global_limit_override": KEY_DAILY_TURN_LIMIT_GLOBAL in raw,
    }


async def count_daily_billable_turns(
    session: AsyncSession,
    *,
    day_start_utc: datetime,
    next_day_start_utc: datetime,
    owner_id: str | None = None,
) -> int:
    """Считает биллируемые ходы (тренер + /chat, без mock и BYOK) за окно суток UTC+5."""
    agent_stmt = (
        select(func.count())
        .select_from(AgentRun)
        .where(
            AgentRun.provider.not_in(_EXCLUDED_PROVIDERS),
            or_(
                AgentRun.status.in_(("running", "succeeded")),
                AgentRun.model_requests_cnt > 0,
            ),
            AgentRun.created_at >= day_start_utc,
            AgentRun.created_at < next_day_start_utc,
        )
    )
    chat_stmt = (
        select(func.count())
        .select_from(ChatLlmRun)
        .where(
            ChatLlmRun.is_byok.is_(False),
            ChatLlmRun.provider.not_in(_EXCLUDED_PROVIDERS),
            or_(
                ChatLlmRun.status.in_(("running", "succeeded")),
                ChatLlmRun.model_requests_cnt > 0,
            ),
            ChatLlmRun.created_at >= day_start_utc,
            ChatLlmRun.created_at < next_day_start_utc,
        )
    )
    if owner_id is not None:
        agent_stmt = agent_stmt.where(AgentRun.owner_id == owner_id)
        chat_stmt = chat_stmt.where(ChatLlmRun.user_id == owner_id)

    agent_cnt = int((await session.scalar(agent_stmt)) or 0)
    chat_cnt = int((await session.scalar(chat_stmt)) or 0)
    return agent_cnt + chat_cnt


async def resolve_effective_user_limit(
    session: AsyncSession,
    *,
    owner_id: str,
    settings: Settings,
    runtime_snapshot: dict[str, Any] | None = None,
) -> int | None:
    """Вычисляет эффективный лимит пользователя (None=безлимит, -1=безлимит, 1..10000)."""
    override = await session.scalar(select(User.daily_ai_limit_override).where(User.id == owner_id))
    if override == -1:
        return None
    if override is not None and override > 0:
        return int(override)
    if snapshot_policy := (await platform_policy(session)).groups:
        for group in snapshot_policy:
            if owner_id in group.users:
                return group.limit
    snapshot = runtime_snapshot or await get_runtime_settings_snapshot(session, settings)
    raw_default = snapshot[KEY_DAILY_TURN_LIMIT_PER_USER]
    return int(raw_default) if raw_default is not None else None


class ModelRate(BaseModel):
    model_config = ConfigDict(
        extra="forbid", allow_inf_nan=False, str_strip_whitespace=True, strict=True
    )
    model: str = Field(min_length=1, max_length=128)
    input_rate: float = Field(ge=0, le=1e9)
    output_rate: float = Field(ge=0, le=1e9)


class LimitGroup(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)
    name: str = Field(min_length=1, max_length=60)
    users: list[str] = Field(min_length=1, max_length=500)
    limit: int = Field(ge=1, le=10000)


class PlatformPolicy(BaseModel):
    rates: list[ModelRate] = Field(default_factory=list, max_length=100)
    groups: list[LimitGroup] = Field(default_factory=list, max_length=50)
    reserve_input: int = Field(default=16000, ge=1, le=2000000)
    reserve_output: int = Field(default=4096, ge=1, le=200000)

    def estimate(self, model: str, inputs: int, outputs: int) -> float:
        rate = next((r for r in self.rates if r.model == model), None)
        return (
            inputs * (rate.input_rate if rate else self.input_rate)
            + outputs * (rate.output_rate if rate else self.output_rate)
        ) / 1e6

    def reserve(self) -> float:
        return max(
            self.estimate(model, self.reserve_input, self.reserve_output)
            for model in ["", *(r.model for r in self.rates)]
        )

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    chat: bool = True
    mentor: bool = True
    personal: bool = True
    budget: float = Field(0, ge=0, le=1000000000)
    input_rate: float = Field(0, ge=0, le=1000000000)
    output_rate: float = Field(0, ge=0, le=1000000000)

    @model_validator(mode="after")
    def check_rates(self) -> PlatformPolicy:
        users = [u for group in self.groups for u in group.users]
        if len(users) != len(set(users)) or any(not u or len(u) > 36 for u in users):
            raise ValueError("Укажите уникальные идентификаторы участников")
        if len({r.model for r in self.rates}) != len(self.rates):
            raise ValueError("Модель встречается дважды")
        if self.budget and not (self.input_rate and self.output_rate):
            raise ValueError("Для бюджета укажите обе ставки")
        return self


class PolicyStatus(BaseModel):
    config: PlatformPolicy
    spent: float
    incomplete: int
    reserved: float = 0

    def can_start(self) -> bool:
        return (
            not self.config.budget
            or self.spent + self.reserved + self.config.reserve() <= self.config.budget
        )


async def platform_policy(session: AsyncSession) -> PlatformPolicy:
    return PlatformPolicy.model_validate(await get_runtime_value(session, "platform_policy", {}))


async def policy_status(session: AsyncSession, config: PlatformPolicy) -> PolicyStatus:
    _, start, end = utc5_day_bounds()
    spent = 0.0
    incomplete = active = 0
    for table in (AgentRun, ChatLlmRun):
        query = (
            select(
                table.model_id,
                table.status,
                func.count(),
                func.sum(table.prompt_tokens),
                func.sum(table.completion_tokens),
                func.count().filter(
                    or_(table.prompt_tokens.is_(None), table.completion_tokens.is_(None))
                ),
            )
            .where(
                table.created_at >= start,
                table.created_at < end,
                table.provider.not_in(_EXCLUDED_PROVIDERS),
                or_(table.status == "running", table.model_requests_cnt > 0),
            )
            .group_by(table.model_id, table.status)
        )
        if table is ChatLlmRun:
            query = query.where(ChatLlmRun.is_byok.is_(False))
        for model, status, count, inputs, outputs, missing in await session.execute(query):
            if status == "running":
                active += count
                continue
            spent += config.estimate(model, inputs or 0, outputs or 0)
            incomplete += missing
    return PolicyStatus(
        config=config, spent=spent, incomplete=incomplete, reserved=active * config.reserve()
    )


async def enforce_daily_ai_quota(
    session: AsyncSession,
    *,
    owner_id: str,
    provider_name: str,
    is_byok: bool,
    settings: Settings,
    channel: Literal["chat", "mentor"] = "mentor",
) -> None:
    """Проверяет единую суточную квоту ИИ (1 ход = тренер или /chat) в UTC+5."""
    policy = await platform_policy(session)
    if not getattr(policy, channel) or (is_byok and not policy.personal):
        raise AppError("FEATURE_DISABLED", "Этот режим временно отключён администратором", 403)
    if is_byok or provider_name.strip().lower() in _EXCLUDED_PROVIDERS:
        return

    if policy.budget and not (await policy_status(session, policy)).can_start():
        raise AppError("AI_BUDGET_EXCEEDED", "Дневной бюджет моделей сайта исчерпан", 429)
    snapshot = await get_runtime_settings_snapshot(session, settings)
    user_limit = await resolve_effective_user_limit(
        session,
        owner_id=owner_id,
        settings=settings,
        runtime_snapshot=snapshot,
    )
    global_raw = snapshot[KEY_DAILY_TURN_LIMIT_GLOBAL]
    global_limit = int(global_raw) if global_raw is not None else None

    checks: list[tuple[str, int, str | None]] = []
    if user_limit is not None:
        checks.append(("user", user_limit, owner_id))
    if global_limit is not None:
        checks.append(("global", global_limit, None))
    if not checks:
        return

    now_utc = utc_now()
    _day_str, day_start, next_day_start = utc5_day_bounds(now_utc)
    retry_after_s = max(1, min(86400, int((next_day_start - now_utc).total_seconds()) + 1))

    for scope, limit, filter_owner_id in checks:
        used = await count_daily_billable_turns(
            session,
            day_start_utc=day_start,
            next_day_start_utc=next_day_start,
            owner_id=filter_owner_id,
        )
        if used >= limit:
            raise AppError(
                code="AI_DAILY_QUOTA_EXCEEDED",
                message="Дневной лимит обращений к ИИ исчерпан",
                status_code=429,
                headers={"Retry-After": str(retry_after_s)},
                details={
                    "scope": scope,
                    "limit": limit,
                    "used": used,
                    "reset_at": next_day_start.isoformat(),
                    "timezone": UTC5_NAME,
                },
            )


async def touch_user_activity(
    session_factory: async_sessionmaker[AsyncSession],
    user_id: str,
    last_active_at: datetime | None,
    *,
    now_utc: datetime | None = None,
) -> None:
    """Обновляет last_active_at (не чаще 1 раза в 15 мин) и строку user_daily_activity (UTC+5)."""
    current = now_utc.astimezone(UTC) if now_utc is not None else utc_now()
    day_utc5 = current.astimezone(UTC5_TZ).date().isoformat()

    if last_active_at is not None:
        last_utc = (
            last_active_at.replace(tzinfo=UTC)
            if last_active_at.tzinfo is None
            else last_active_at.astimezone(UTC)
        )
        same_day = last_utc.astimezone(UTC5_TZ).date().isoformat() == day_utc5
        if same_day and (current - last_utc) < _ACTIVITY_THROTTLE:
            return

    with contextlib.suppress(OperationalError):
        async with begin_immediate(session_factory, busy_timeout_ms=1000) as session:
            user = await session.get(User, user_id)
            if user is None:
                return
            user.last_active_at = current
            activity = await session.get(UserDailyActivity, (user_id, day_utc5))
            if activity is None:
                session.add(
                    UserDailyActivity(
                        user_id=user_id,
                        day_utc5=day_utc5,
                        first_seen_at=current,
                        last_seen_at=current,
                    )
                )
            else:
                activity.last_seen_at = current
