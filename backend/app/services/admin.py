"""Сервисный слой администрирования: triage, аналитика (UTC+5), аудит, экспорт и ops."""

from __future__ import annotations

import csv
import io
import json
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, func, literal, or_, select, text, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.errors import AppError
from app.services.quotas import (
    KEY_DAILY_TURN_LIMIT_GLOBAL,
    KEY_DAILY_TURN_LIMIT_PER_USER,
    KEY_MAINTENANCE_MESSAGE,
    KEY_MAINTENANCE_MODE,
    KEY_REGISTRATION_MODE,
    UTC5_NAME,
    UTC5_TZ,
    RegistrationMode,
    get_runtime_settings_snapshot,
    set_runtime_value,
    utc5_day_bounds,
)
from app.services.storage_health import StorageHealth, storage_health
from app.storage.database import reap_stale_runs
from app.storage.models import (
    AgentRun,
    AiDraft,
    AiFeedback,
    BacklogItem,
    ChatLlmRun,
    Material,
    Message,
    ModerationEvent,
    Project,
    ProjectMember,
    Sprint,
    User,
    UserDailyActivity,
    UserFeedback,
    utc_now,
)

AdminUserStatusFilter = Literal["all", "active", "banned", "admin"]
AdminUserSort = Literal["created_desc", "created_asc", "last_active_desc", "turns_desc"]
AdminExportDataset = Literal["users", "audit", "ai_runs", "feedback_reports", "ai_feedback"]
AdminExportFormat = Literal["csv", "json"]
FeedbackReportStatus = Literal["new", "reviewed", "resolved", "dismissed"]

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_EXCLUDED_PROVIDERS = ("mock", "byok")


class AdminAccountOut(BaseModel):
    """Краткая строка аккаунта для админ-таблицы (без приватного контента)."""

    id: str
    name: str
    email: str
    is_admin: bool
    banned_until: datetime | None
    ban_reason: str | None
    turns: int
    model_requests: int
    prompt_tokens: int | None
    completion_tokens: int | None
    measured_turns: int
    created_at: datetime
    last_active_at: datetime | None = None
    projects_count: int = 0
    daily_ai_limit_override: int | None = None
    today_ai_turns: int = 0


class AdminUserDetailOut(AdminAccountOut):
    """Карточка метаданных пользователя (0 приватных текстов проектов и переписки)."""

    email_verified: bool
    active_projects_count: int
    archived_projects_count: int
    chat_threads_count: int
    chat_billable_turns: int
    chat_byok_turns: int
    feedback_reports_count: int
    effective_daily_ai_limit: int | None


class QuotaUpdateRequest(BaseModel):
    """Обновление персональной суточной квоты ИИ (null=наследовать, -1=безлимит, 1..10000)."""

    model_config = ConfigDict(extra="forbid")
    daily_ai_limit_override: int | None = None
    reason: str | None = Field(default=None, max_length=300)


class AuditEventOut(BaseModel):
    """Запись журнала административных действий."""

    id: str
    actor_id: str
    target_type: str
    target_id: str | None
    action: str
    reason: str | None
    details_json: dict[str, Any] | None = None
    created_at: datetime


class AdminTriageOut(BaseModel):
    """Сводка сигналов, требующих внимания администратора."""

    timezone: str = UTC5_NAME
    new_feedback_reports: int
    down_ai_ratings_7d: int
    ai_errors_24h: int
    stale_running_runs: int
    active_banned_users: int
    users_at_quota_today: int
    registration_mode: RegistrationMode
    maintenance_mode: bool


class DailyActivityPoint(BaseModel):
    """Точка дневной активности (UTC+5)."""

    day: str
    active_users: int


class FunnelStepOut(BaseModel):
    """Шаг продуктовой воронки."""

    step: str
    label: str
    users_count: int
    conversion_from_prev_pct: float


class RetentionMetricOut(BaseModel):
    """Когортное удержание Dn (UTC+5)."""

    period: Literal["D1", "D7", "D30"]
    cohort_size: int
    retained_users: int
    retention_pct: float


class ProductAnalyticsOut(BaseModel):
    """Продуктовая аналитика: DAU/WAU/MAU, воронка (7 шагов) и удержание D1/D7/D30."""

    timezone: str = UTC5_NAME
    window_days: int
    total_users: int
    dau: int
    wau: int
    mau: int
    daily_activity: list[DailyActivityPoint]
    funnel: list[FunnelStepOut]
    retention: list[RetentionMetricOut]


class AiTotalsOut(BaseModel):
    """Агрегированные показатели вызовов ИИ."""

    turns: int = 0
    model_requests: int = 0
    errors: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    avg_duration_ms: float | None = None


class AiDaySeriesOut(BaseModel):
    """Дневной срез ИИ (тренер + /chat) в UTC+5."""

    day: str
    billable_turns: int = 0
    mock_turns: int = 0
    byok_turns: int = 0
    errors: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    avg_duration_ms: float | None = None


class AiBreakdownRowOut(BaseModel):
    """Разбивка вызовов ИИ по источнику, провайдеру, модели и типу оплаты."""

    source: Literal["trainer", "chat"]
    provider: str
    model_id: str
    is_mock: bool
    is_byok: bool
    turns: int
    model_requests: int
    errors: int
    prompt_tokens: int
    completion_tokens: int
    avg_duration_ms: float | None = None


class AiAnalyticsOut(BaseModel):
    """Объединённая ИИ-аналитика (тренер + /chat) с разделением billable/mock/BYOK."""

    timezone: str = UTC5_NAME
    window_days: int
    billable: AiTotalsOut
    mock: AiTotalsOut
    byok: AiTotalsOut
    days: list[AiDaySeriesOut]
    breakdown: list[AiBreakdownRowOut]
    errors_by_code: dict[str, int]


class AdminFeedbackReportOut(BaseModel):
    """Обращение пользователя в админ-инбоксе."""

    id: str
    user_id: str | None
    kind: str
    message: str
    route: str | None
    app_version: str | None
    viewport: str | None
    status: str
    created_at: datetime


class AdminFeedbackReportListOut(BaseModel):
    """Страница списка обращений обратной связи."""

    items: list[AdminFeedbackReportOut]
    total: int
    limit: int
    offset: int


class FeedbackReportStatusUpdate(BaseModel):
    """Запрос на смену статуса обращения обратной связи."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    status: FeedbackReportStatus
    note: str | None = Field(default=None, max_length=300)


class AdminAiFeedbackItemOut(BaseModel):
    """Оценка ответа ИИ в админ-инбоксе (без текста сообщения)."""

    id: str
    user_id: str
    source: str
    message_id: str
    project_id: str | None
    rating: str
    reason: str | None
    comment: str | None
    provider: str | None
    model_id: str | None
    created_at: datetime


class AdminAiFeedbackSummaryRow(BaseModel):
    """Сводка оценок по источнику/провайдеру/модели."""

    source: str
    provider: str | None
    model_id: str | None
    up_count: int
    down_count: int


class AdminAiFeedbackListOut(BaseModel):
    """Страница оценок ответов ИИ и сводные счётчики."""

    items: list[AdminAiFeedbackItemOut]
    total: int
    limit: int
    offset: int
    summary: list[AdminAiFeedbackSummaryRow]


class AdminOpsRuntimeOut(BaseModel):
    """Эффективные runtime-настройки платформы."""

    registration_mode: RegistrationMode
    maintenance_mode: bool
    maintenance_message: str | None
    daily_turn_limit_per_user: int | None
    daily_turn_limit_global: int | None
    has_user_limit_override: bool
    has_global_limit_override: bool
    env_daily_turn_limit_per_user: int | None
    env_daily_turn_limit_global: int | None


class AdminOpsOut(BaseModel):
    """Диагностика SQLite/WAL, FTS5, зависших запусков и runtime-настроек."""

    timezone: str = UTC5_NAME
    build_sha: str
    storage: StorageHealth
    sqlite_journal_mode: str
    sqlite_foreign_keys: bool
    sqlite_quick_check: str
    db_size_bytes: int | None
    wal_size_bytes: int | None
    materials_count: int
    materials_fts_count: int | None
    fts_in_sync: bool | None
    running_agent_runs: int
    stale_agent_runs: int
    running_chat_runs: int
    stale_chat_runs: int
    runtime: AdminOpsRuntimeOut
    reaped_count: int = 0


class AdminOpsUpdateRequest(BaseModel):
    """Обновление runtime-настроек и опциональная очистка зависших запусков."""

    model_config = ConfigDict(extra="forbid")
    registration_mode: RegistrationMode | None = None
    maintenance_mode: bool | None = None
    maintenance_message: str | None = Field(default=None, max_length=300)
    daily_turn_limit_per_user: int | None = Field(default=None, ge=1, le=100000)
    daily_turn_limit_global: int | None = Field(default=None, ge=1, le=1000000)
    reap_stale_runs_now: bool = False
    reason: str | None = Field(default=None, max_length=300)


def write_audit_event(
    session: AsyncSession,
    *,
    actor_id: str,
    action: str,
    target_type: str,
    target_id: str | None = None,
    reason: str | None = None,
    details: dict[str, Any] | None = None,
) -> ModerationEvent:
    """Записывает безопасное (0 PII) событие аудита в текущую транзакцию."""
    event = ModerationEvent(
        actor_id=actor_id,
        action=action[:48],
        target_type=target_type[:32],
        target_id=target_id[:64] if target_id is not None else None,
        reason=reason[:300] if reason is not None else None,
        details_json=details,
    )
    session.add(event)
    return event


def csv_safe_cell(value: Any) -> str:
    """Форматирует ячейку CSV с защитой от formula injection (=, +, -, @, TAB, CR)."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, (dict, list)):
        text_val = json.dumps(value, ensure_ascii=False)
    else:
        text_val = str(value)
    stripped = text_val.lstrip(" ")
    if stripped.startswith(_FORMULA_PREFIXES):
        return f"'{text_val}"
    return text_val


def _validate_quota_override(value: int | None) -> int | None:
    if value is None or value == -1:
        return value
    if 1 <= value <= 10000:
        return value
    raise AppError(
        code="INVALID_QUOTA_VALUE",
        message="Квота должна быть null (наследовать), -1 (безлимит) или целым числом 1..10000",
        status_code=422,
    )


def _sqlite_file_paths(database_url: str) -> tuple[Path | None, Path | None]:
    prefix = "sqlite+aiosqlite:///"
    if not database_url.startswith(prefix):
        return None, None
    raw_path = database_url[len(prefix) :].split("?", 1)[0]
    if not raw_path or raw_path == ":memory:":
        return None, None
    db_path = Path(raw_path)
    wal_path = Path(f"{raw_path}-wal")
    return db_path, wal_path


async def _load_today_turns_by_user(
    session: AsyncSession,
    *,
    user_ids: list[str] | None = None,
) -> dict[str, int]:
    _day_str, day_start, next_day_start = utc5_day_bounds()
    agent_q = (
        select(AgentRun.owner_id, func.count())
        .where(
            AgentRun.provider.not_in(_EXCLUDED_PROVIDERS),
            or_(
                AgentRun.status.in_(("running", "succeeded")),
                AgentRun.model_requests_cnt > 0,
            ),
            AgentRun.created_at >= day_start,
            AgentRun.created_at < next_day_start,
        )
        .group_by(AgentRun.owner_id)
    )
    chat_q = (
        select(ChatLlmRun.user_id, func.count())
        .where(
            ChatLlmRun.is_byok.is_(False),
            ChatLlmRun.provider.not_in(_EXCLUDED_PROVIDERS),
            or_(
                ChatLlmRun.status.in_(("running", "succeeded")),
                ChatLlmRun.model_requests_cnt > 0,
            ),
            ChatLlmRun.created_at >= day_start,
            ChatLlmRun.created_at < next_day_start,
        )
        .group_by(ChatLlmRun.user_id)
    )
    if user_ids is not None:
        if not user_ids:
            return {}
        agent_q = agent_q.where(AgentRun.owner_id.in_(user_ids))
        chat_q = chat_q.where(ChatLlmRun.user_id.in_(user_ids))

    counts: dict[str, int] = {}
    for uid, cnt in (await session.execute(agent_q)).all():
        counts[str(uid)] = counts.get(str(uid), 0) + int(cnt or 0)
    for uid, cnt in (await session.execute(chat_q)).all():
        counts[str(uid)] = counts.get(str(uid), 0) + int(cnt or 0)
    return counts


async def get_admin_triage(
    session: AsyncSession,
    settings: Settings,
) -> AdminTriageOut:
    """Возвращает сводку операционных сигналов для стартового экрана админ-панели."""
    now = utc_now()
    cutoff_24h = now - timedelta(hours=24)
    cutoff_7d = now - timedelta(days=7)
    stale_cutoff = now - timedelta(seconds=settings.stale_run_seconds)

    new_reports = int(
        (
            await session.scalar(
                select(func.count(UserFeedback.id)).where(UserFeedback.status == "new")
            )
        )
        or 0
    )
    down_ratings = int(
        (
            await session.scalar(
                select(func.count(AiFeedback.id)).where(
                    AiFeedback.rating == "down",
                    AiFeedback.updated_at >= cutoff_7d,
                )
            )
        )
        or 0
    )
    agent_errors = int(
        (
            await session.scalar(
                select(func.count(AgentRun.turn_id)).where(
                    AgentRun.provider.not_in(_EXCLUDED_PROVIDERS),
                    AgentRun.status == "failed",
                    AgentRun.created_at >= cutoff_24h,
                )
            )
        )
        or 0
    )
    chat_errors = int(
        (
            await session.scalar(
                select(func.count(ChatLlmRun.id)).where(
                    ChatLlmRun.is_byok.is_(False),
                    ChatLlmRun.provider.not_in(_EXCLUDED_PROVIDERS),
                    ChatLlmRun.status == "failed",
                    ChatLlmRun.created_at >= cutoff_24h,
                )
            )
        )
        or 0
    )
    stale_agent = int(
        (
            await session.scalar(
                select(func.count(AgentRun.turn_id)).where(
                    AgentRun.status == "running",
                    AgentRun.created_at < stale_cutoff,
                )
            )
        )
        or 0
    )
    stale_chat = int(
        (
            await session.scalar(
                select(func.count(ChatLlmRun.id)).where(
                    ChatLlmRun.status == "running",
                    ChatLlmRun.created_at < stale_cutoff,
                )
            )
        )
        or 0
    )
    banned_cnt = int(
        (
            await session.scalar(
                select(func.count(User.id)).where(
                    User.banned_until.is_not(None),
                    User.banned_until > now,
                )
            )
        )
        or 0
    )
    snapshot = await get_runtime_settings_snapshot(session, settings)
    default_limit = snapshot[KEY_DAILY_TURN_LIMIT_PER_USER]
    today_counts = await _load_today_turns_by_user(session)
    at_quota = 0
    if today_counts:
        overrides = dict(
            (
                await session.execute(
                    select(User.id, User.daily_ai_limit_override).where(
                        User.id.in_(list(today_counts.keys()))
                    )
                )
            ).all()
        )
        for uid, used in today_counts.items():
            ov = overrides.get(uid)
            if ov == -1:
                continue
            limit = int(ov) if (ov is not None and ov > 0) else default_limit
            if limit is not None and used >= int(limit):
                at_quota += 1

    return AdminTriageOut(
        new_feedback_reports=new_reports,
        down_ai_ratings_7d=down_ratings,
        ai_errors_24h=agent_errors + chat_errors,
        stale_running_runs=stale_agent + stale_chat,
        active_banned_users=banned_cnt,
        users_at_quota_today=at_quota,
        registration_mode=snapshot[KEY_REGISTRATION_MODE],
        maintenance_mode=snapshot[KEY_MAINTENANCE_MODE],
    )


async def _compute_retention_metric(
    session: AsyncSession,
    *,
    period: Literal["D1", "D7", "D30"],
    offset_days: int,
    today_utc5: Any,
) -> RetentionMetricOut:
    cohort_end_day = today_utc5 - timedelta(days=offset_days)
    cohort_start_day = cohort_end_day - timedelta(days=29)
    cohort_start_utc = datetime.combine(cohort_start_day, time.min, tzinfo=UTC5_TZ).astimezone(UTC)
    cohort_end_utc = datetime.combine(
        cohort_end_day + timedelta(days=1), time.min, tzinfo=UTC5_TZ
    ).astimezone(UTC)

    cohort_rows = (
        await session.execute(
            select(User.id, func.date(User.created_at, "+5 hours").label("signup_day")).where(
                User.created_at >= cohort_start_utc,
                User.created_at < cohort_end_utc,
            )
        )
    ).all()
    if not cohort_rows:
        return RetentionMetricOut(period=period, cohort_size=0, retained_users=0, retention_pct=0.0)

    target_day_by_user: dict[str, str] = {}
    min_target_day: str | None = None
    max_target_day: str | None = None
    for uid, signup_day in cohort_rows:
        signup_date = datetime.strptime(str(signup_day), "%Y-%m-%d").date()
        target_str = (signup_date + timedelta(days=offset_days)).isoformat()
        target_day_by_user[str(uid)] = target_str
        if min_target_day is None or target_str < min_target_day:
            min_target_day = target_str
        if max_target_day is None or target_str > max_target_day:
            max_target_day = target_str

    activity_pairs = set(
        (
            await session.execute(
                select(UserDailyActivity.user_id, UserDailyActivity.day_utc5).where(
                    UserDailyActivity.user_id.in_(list(target_day_by_user.keys())),
                    UserDailyActivity.day_utc5 >= min_target_day,
                    UserDailyActivity.day_utc5 <= max_target_day,
                )
            )
        ).all()
    )
    retained = sum(
        1 for uid, target_str in target_day_by_user.items() if (uid, target_str) in activity_pairs
    )
    cohort_size = len(target_day_by_user)
    pct = round((retained / cohort_size) * 100.0, 1) if cohort_size else 0.0
    return RetentionMetricOut(
        period=period,
        cohort_size=cohort_size,
        retained_users=retained,
        retention_pct=pct,
    )


async def get_product_analytics(
    session: AsyncSession,
    *,
    days: int = 30,
) -> ProductAnalyticsOut:
    """Рассчитывает DAU/WAU/MAU (UTC+5), 7-шаговую воронку и удержание D1/D7/D30."""
    today_utc5 = utc_now().astimezone(UTC5_TZ).date()
    today_str = today_utc5.isoformat()
    wau_start_str = (today_utc5 - timedelta(days=6)).isoformat()
    mau_start_str = (today_utc5 - timedelta(days=29)).isoformat()
    series_start_date = today_utc5 - timedelta(days=days - 1)
    series_start_str = series_start_date.isoformat()

    total_users = int((await session.scalar(select(func.count(User.id)))) or 0)
    dau = int(
        (
            await session.scalar(
                select(func.count(UserDailyActivity.user_id)).where(
                    UserDailyActivity.day_utc5 == today_str
                )
            )
        )
        or 0
    )
    wau = int(
        (
            await session.scalar(
                select(func.count(func.distinct(UserDailyActivity.user_id))).where(
                    UserDailyActivity.day_utc5 >= wau_start_str,
                    UserDailyActivity.day_utc5 <= today_str,
                )
            )
        )
        or 0
    )
    mau = int(
        (
            await session.scalar(
                select(func.count(func.distinct(UserDailyActivity.user_id))).where(
                    UserDailyActivity.day_utc5 >= mau_start_str,
                    UserDailyActivity.day_utc5 <= today_str,
                )
            )
        )
        or 0
    )

    series_rows = (
        await session.execute(
            select(
                UserDailyActivity.day_utc5,
                func.count(UserDailyActivity.user_id),
            )
            .where(
                UserDailyActivity.day_utc5 >= series_start_str,
                UserDailyActivity.day_utc5 <= today_str,
            )
            .group_by(UserDailyActivity.day_utc5)
        )
    ).all()
    counts_by_day = {str(day_val): int(cnt or 0) for day_val, cnt in series_rows}
    daily_activity = [
        DailyActivityPoint(day=d_str, active_users=counts_by_day.get(d_str, 0))
        for i in range(days)
        for d_str in [(series_start_date + timedelta(days=i)).isoformat()]
    ]

    # 7-шаговая воронка (по уникальным пользователям с достижением вехи).
    step_counts = [
        ("registered", "Регистрация", total_users),
        (
            "created_project",
            "Проект создан",
            int((await session.scalar(select(func.count(func.distinct(Project.owner_id))))) or 0),
        ),
        (
            "added_material",
            "Материал добавлен",
            int(
                (
                    await session.scalar(
                        select(func.count(func.distinct(ProjectMember.user_id)))
                        .select_from(Material)
                        .join(ProjectMember, ProjectMember.project_id == Material.project_id)
                    )
                )
                or 0
            ),
        ),
        (
            "messaged_trainer",
            "Диалог с ИИ-тренером",
            int(
                (
                    await session.scalar(
                        select(func.count(func.distinct(Message.author_user_id))).where(
                            Message.role == "user",
                            Message.author_user_id.is_not(None),
                        )
                    )
                )
                or 0
            ),
        ),
        (
            "applied_draft",
            "Черновик применён",
            int(
                (
                    await session.scalar(
                        select(func.count(func.distinct(ProjectMember.user_id)))
                        .select_from(AiDraft)
                        .join(ProjectMember, ProjectMember.project_id == AiDraft.project_id)
                        .where(AiDraft.status == "applied")
                    )
                )
                or 0
            ),
        ),
        (
            "created_backlog",
            "Задача в бэклоге",
            int(
                (
                    await session.scalar(
                        select(func.count(func.distinct(ProjectMember.user_id)))
                        .select_from(BacklogItem)
                        .join(ProjectMember, ProjectMember.project_id == BacklogItem.project_id)
                    )
                )
                or 0
            ),
        ),
        (
            "started_sprint",
            "Спринт запущен",
            int(
                (
                    await session.scalar(
                        select(func.count(func.distinct(ProjectMember.user_id)))
                        .select_from(Sprint)
                        .join(ProjectMember, ProjectMember.project_id == Sprint.project_id)
                        .where(Sprint.status.in_(("active", "completed")))
                    )
                )
                or 0
            ),
        ),
    ]
    funnel: list[FunnelStepOut] = []
    prev_count: int | None = None
    for code, label, cnt in step_counts:
        if prev_count is None:
            conv = 100.0 if cnt > 0 else 0.0
        elif prev_count == 0:
            conv = 0.0
        else:
            conv = round((cnt / prev_count) * 100.0, 1)
        funnel.append(
            FunnelStepOut(
                step=code,
                label=label,
                users_count=cnt,
                conversion_from_prev_pct=conv,
            )
        )
        prev_count = cnt

    retention = [
        await _compute_retention_metric(session, period="D1", offset_days=1, today_utc5=today_utc5),
        await _compute_retention_metric(session, period="D7", offset_days=7, today_utc5=today_utc5),
        await _compute_retention_metric(
            session, period="D30", offset_days=30, today_utc5=today_utc5
        ),
    ]
    return ProductAnalyticsOut(
        window_days=days,
        total_users=total_users,
        dau=dau,
        wau=wau,
        mau=mau,
        daily_activity=daily_activity,
        funnel=funnel,
        retention=retention,
    )


def _finalize_totals(acc: dict[str, Any]) -> AiTotalsOut:
    dur_cnt = int(acc["dur_cnt"])
    avg_dur = round(acc["dur_sum"] / dur_cnt, 1) if dur_cnt > 0 else None
    return AiTotalsOut(
        turns=int(acc["turns"]),
        model_requests=int(acc["model_requests"]),
        errors=int(acc["errors"]),
        prompt_tokens=int(acc["prompt_tokens"]),
        completion_tokens=int(acc["completion_tokens"]),
        avg_duration_ms=avg_dur,
    )


async def get_ai_analytics(
    session: AsyncSession,
    *,
    days: int = 14,
) -> AiAnalyticsOut:
    """Объединяет телеметрию тренера и /chat в UTC+5 с разделением billable/mock/BYOK."""
    today_utc5 = utc_now().astimezone(UTC5_TZ).date()
    first_date = today_utc5 - timedelta(days=days - 1)
    start_utc = datetime.combine(first_date, time.min, tzinfo=UTC5_TZ).astimezone(UTC)

    trainer_sub = select(
        literal("trainer").label("source"),
        func.date(AgentRun.created_at, "+5 hours").label("day"),
        AgentRun.provider.label("provider"),
        AgentRun.model_id.label("model_id"),
        case((AgentRun.provider == "byok", 1), else_=0).label("is_byok"),
        AgentRun.status.label("status"),
        AgentRun.model_requests_cnt.label("model_requests_cnt"),
        AgentRun.prompt_tokens.label("prompt_tokens"),
        AgentRun.completion_tokens.label("completion_tokens"),
        AgentRun.total_duration_ms.label("total_duration_ms"),
        AgentRun.error_code.label("error_code"),
    ).where(AgentRun.created_at >= start_utc)

    chat_sub = select(
        literal("chat").label("source"),
        func.date(ChatLlmRun.created_at, "+5 hours").label("day"),
        ChatLlmRun.provider.label("provider"),
        ChatLlmRun.model_id.label("model_id"),
        case((ChatLlmRun.is_byok.is_(True), 1), else_=0).label("is_byok"),
        ChatLlmRun.status.label("status"),
        ChatLlmRun.model_requests_cnt.label("model_requests_cnt"),
        ChatLlmRun.prompt_tokens.label("prompt_tokens"),
        ChatLlmRun.completion_tokens.label("completion_tokens"),
        ChatLlmRun.total_duration_ms.label("total_duration_ms"),
        ChatLlmRun.error_code.label("error_code"),
    ).where(ChatLlmRun.created_at >= start_utc)

    combined = union_all(trainer_sub, chat_sub).subquery("ai_runs_union")
    rows = (
        await session.execute(
            select(
                combined.c.source,
                combined.c.day,
                combined.c.provider,
                combined.c.model_id,
                combined.c.is_byok,
                func.count().label("turns"),
                func.coalesce(func.sum(combined.c.model_requests_cnt), 0).label("model_requests"),
                func.sum(case((combined.c.status == "failed", 1), else_=0)).label("errors"),
                func.coalesce(func.sum(combined.c.prompt_tokens), 0).label("prompt_tokens"),
                func.coalesce(func.sum(combined.c.completion_tokens), 0).label("completion_tokens"),
                func.coalesce(
                    func.sum(
                        case(
                            (combined.c.total_duration_ms > 0, combined.c.total_duration_ms),
                            else_=0,
                        )
                    ),
                    0,
                ).label("dur_sum"),
                func.sum(case((combined.c.total_duration_ms > 0, 1), else_=0)).label("dur_cnt"),
            ).group_by(
                combined.c.source,
                combined.c.day,
                combined.c.provider,
                combined.c.model_id,
                combined.c.is_byok,
            )
        )
    ).mappings()

    def _new_acc() -> dict[str, Any]:
        return {
            "turns": 0,
            "model_requests": 0,
            "errors": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "dur_sum": 0,
            "dur_cnt": 0,
        }

    buckets: dict[str, dict[str, Any]] = {
        "billable": _new_acc(),
        "mock": _new_acc(),
        "byok": _new_acc(),
    }
    by_day: dict[str, dict[str, Any]] = {}
    breakdown_map: dict[tuple[str, str, str, bool, bool], dict[str, Any]] = {}

    for row in rows:
        provider = str(row["provider"])
        is_byok = bool(row["is_byok"]) or provider == "byok"
        is_mock = (provider == "mock") and not is_byok
        bucket_key = "byok" if is_byok else ("mock" if is_mock else "billable")
        turns = int(row["turns"] or 0)
        model_requests = int(row["model_requests"] or 0)
        errors = int(row["errors"] or 0)
        prompt_tokens = int(row["prompt_tokens"] or 0)
        completion_tokens = int(row["completion_tokens"] or 0)
        dur_sum = int(row["dur_sum"] or 0)
        dur_cnt = int(row["dur_cnt"] or 0)

        target_acc = buckets[bucket_key]
        target_acc["turns"] += turns
        target_acc["model_requests"] += model_requests
        target_acc["errors"] += errors
        target_acc["prompt_tokens"] += prompt_tokens
        target_acc["completion_tokens"] += completion_tokens
        target_acc["dur_sum"] += dur_sum
        target_acc["dur_cnt"] += dur_cnt

        day_str = str(row["day"])
        day_acc = by_day.setdefault(
            day_str,
            {
                "billable_turns": 0,
                "mock_turns": 0,
                "byok_turns": 0,
                "errors": 0,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "dur_sum": 0,
                "dur_cnt": 0,
            },
        )
        day_acc[f"{bucket_key}_turns"] += turns
        day_acc["errors"] += errors
        day_acc["prompt_tokens"] += prompt_tokens
        day_acc["completion_tokens"] += completion_tokens
        day_acc["dur_sum"] += dur_sum
        day_acc["dur_cnt"] += dur_cnt

        b_key = (str(row["source"]), provider, str(row["model_id"]), is_mock, is_byok)
        b_acc = breakdown_map.setdefault(b_key, _new_acc())
        b_acc["turns"] += turns
        b_acc["model_requests"] += model_requests
        b_acc["errors"] += errors
        b_acc["prompt_tokens"] += prompt_tokens
        b_acc["completion_tokens"] += completion_tokens
        b_acc["dur_sum"] += dur_sum
        b_acc["dur_cnt"] += dur_cnt

    err_rows = (
        await session.execute(
            select(func.coalesce(combined.c.error_code, "UNKNOWN"), func.count())
            .where(combined.c.status == "failed")
            .group_by(combined.c.error_code)
        )
    ).all()

    day_series: list[AiDaySeriesOut] = []
    for i in range(days):
        d_str = (first_date + timedelta(days=i)).isoformat()
        info = by_day.get(d_str)
        if info is None:
            day_series.append(AiDaySeriesOut(day=d_str))
        else:
            avg_ms = round(info["dur_sum"] / info["dur_cnt"], 1) if info["dur_cnt"] > 0 else None
            day_series.append(
                AiDaySeriesOut(
                    day=d_str,
                    billable_turns=info["billable_turns"],
                    mock_turns=info["mock_turns"],
                    byok_turns=info["byok_turns"],
                    errors=info["errors"],
                    prompt_tokens=info["prompt_tokens"],
                    completion_tokens=info["completion_tokens"],
                    avg_duration_ms=avg_ms,
                )
            )

    breakdown = [
        AiBreakdownRowOut(
            source="chat" if src == "chat" else "trainer",
            provider=prov,
            model_id=model_id,
            is_mock=is_mock,
            is_byok=is_byok,
            turns=acc["turns"],
            model_requests=acc["model_requests"],
            errors=acc["errors"],
            prompt_tokens=acc["prompt_tokens"],
            completion_tokens=acc["completion_tokens"],
            avg_duration_ms=(
                round(acc["dur_sum"] / acc["dur_cnt"], 1) if acc["dur_cnt"] > 0 else None
            ),
        )
        for (src, prov, model_id, is_mock, is_byok), acc in sorted(
            breakdown_map.items(), key=lambda item: (-item[1]["turns"], item[0])
        )
    ]

    return AiAnalyticsOut(
        window_days=days,
        billable=_finalize_totals(buckets["billable"]),
        mock=_finalize_totals(buckets["mock"]),
        byok=_finalize_totals(buckets["byok"]),
        days=day_series,
        breakdown=breakdown,
        errors_by_code={str(code): int(cnt or 0) for code, cnt in err_rows},
    )


async def list_admin_users(
    session: AsyncSession,
    settings: Settings,
    *,
    q: str | None = None,
    status_filter: AdminUserStatusFilter = "all",
    sort: AdminUserSort = "created_desc",
    offset: int = 0,
    limit: int = 50,
) -> list[AdminAccountOut]:
    """Возвращает список аккаунтов с фильтрами, сортировкой и агрегированной статистикой."""
    admin_ids = settings.admin_user_id_set
    now = utc_now()

    stmt = select(User)
    if q and q.strip():
        needle = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(User.email).like(needle),
                func.lower(User.name).like(needle),
                User.id.like(needle),
            )
        )
    if status_filter == "banned":
        stmt = stmt.where(User.banned_until.is_not(None), User.banned_until > now)
    elif status_filter == "active":
        stmt = stmt.where(or_(User.banned_until.is_(None), User.banned_until <= now))
    elif status_filter == "admin":
        if not admin_ids:
            return []
        stmt = stmt.where(User.id.in_(admin_ids))

    if sort == "created_asc":
        stmt = stmt.order_by(User.created_at.asc(), User.id.asc())
    elif sort == "last_active_desc":
        stmt = stmt.order_by(User.last_active_at.desc().nulls_last(), User.created_at.desc())
    elif sort == "turns_desc":
        turns_sub = (
            select(AgentRun.owner_id.label("uid"), func.count().label("cnt"))
            .where(AgentRun.provider != "mock")
            .group_by(AgentRun.owner_id)
            .subquery()
        )
        stmt = stmt.outerjoin(turns_sub, turns_sub.c.uid == User.id).order_by(
            func.coalesce(turns_sub.c.cnt, 0).desc(), User.created_at.desc()
        )
    else:
        stmt = stmt.order_by(User.created_at.desc(), User.id.asc())

    users = list((await session.scalars(stmt.offset(offset).limit(limit))).all())
    if not users:
        return []

    user_ids = [user.id for user in users]
    totals = (
        await session.execute(
            select(
                AgentRun.owner_id,
                func.count(),
                func.sum(AgentRun.model_requests_cnt),
                func.sum(AgentRun.prompt_tokens),
                func.sum(AgentRun.completion_tokens),
                func.count(AgentRun.prompt_tokens),
            )
            .where(AgentRun.owner_id.in_(user_ids), AgentRun.provider != "mock")
            .group_by(AgentRun.owner_id)
        )
    ).all()
    usage = {str(row[0]): tuple(row[1:]) for row in totals}

    project_counts = dict(
        (
            await session.execute(
                select(ProjectMember.user_id, func.count(ProjectMember.id))
                .where(ProjectMember.user_id.in_(user_ids))
                .group_by(ProjectMember.user_id)
            )
        ).all()
    )
    today_counts = await _load_today_turns_by_user(session, user_ids=user_ids)

    return [
        AdminAccountOut(
            id=user.id,
            name=user.name,
            email=user.email,
            is_admin=user.id in admin_ids,
            banned_until=user.banned_until,
            ban_reason=user.ban_reason,
            turns=int(values[0] or 0),
            model_requests=int(values[1] or 0),
            prompt_tokens=values[2],
            completion_tokens=values[3],
            measured_turns=int(values[4] or 0),
            created_at=user.created_at,
            last_active_at=user.last_active_at,
            projects_count=int(project_counts.get(user.id, 0) or 0),
            daily_ai_limit_override=user.daily_ai_limit_override,
            today_ai_turns=today_counts.get(user.id, 0),
        )
        for user in users
        for values in [usage.get(user.id, (0, 0, None, None, 0))]
    ]


async def get_admin_user_detail(
    session: AsyncSession,
    settings: Settings,
    user_id: str,
) -> AdminUserDetailOut:
    """Возвращает карточку метаданных пользователя без приватного содержимого."""
    user = await session.get(User, user_id)
    if user is None:
        raise AppError("NOT_FOUND", "Аккаунт не найден", 404)

    agent_row = (
        await session.execute(
            select(
                func.count(),
                func.sum(AgentRun.model_requests_cnt),
                func.sum(AgentRun.prompt_tokens),
                func.sum(AgentRun.completion_tokens),
                func.count(AgentRun.prompt_tokens),
            ).where(AgentRun.owner_id == user_id, AgentRun.provider != "mock")
        )
    ).one()

    active_projects = int(
        (
            await session.scalar(
                select(func.count(Project.id))
                .select_from(ProjectMember)
                .join(Project, Project.id == ProjectMember.project_id)
                .where(ProjectMember.user_id == user_id, Project.archived_at.is_(None))
            )
        )
        or 0
    )
    archived_projects = int(
        (
            await session.scalar(
                select(func.count(Project.id))
                .select_from(ProjectMember)
                .join(Project, Project.id == ProjectMember.project_id)
                .where(ProjectMember.user_id == user_id, Project.archived_at.is_not(None))
            )
        )
        or 0
    )
    from app.storage.models import ChatThread

    chat_threads = int(
        (
            await session.scalar(
                select(func.count(ChatThread.id)).where(ChatThread.user_id == user_id)
            )
        )
        or 0
    )
    chat_billable = int(
        (
            await session.scalar(
                select(func.count(ChatLlmRun.id)).where(
                    ChatLlmRun.user_id == user_id,
                    ChatLlmRun.is_byok.is_(False),
                    ChatLlmRun.provider.not_in(_EXCLUDED_PROVIDERS),
                )
            )
        )
        or 0
    )
    chat_byok = int(
        (
            await session.scalar(
                select(func.count(ChatLlmRun.id)).where(
                    ChatLlmRun.user_id == user_id,
                    or_(ChatLlmRun.is_byok.is_(True), ChatLlmRun.provider == "byok"),
                )
            )
        )
        or 0
    )
    reports_cnt = int(
        (
            await session.scalar(
                select(func.count(UserFeedback.id)).where(UserFeedback.user_id == user_id)
            )
        )
        or 0
    )
    today_counts = await _load_today_turns_by_user(session, user_ids=[user_id])
    snapshot = await get_runtime_settings_snapshot(session, settings)
    if user.daily_ai_limit_override == -1:
        effective_limit: int | None = None
    elif user.daily_ai_limit_override is not None and user.daily_ai_limit_override > 0:
        effective_limit = int(user.daily_ai_limit_override)
    else:
        raw_default = snapshot[KEY_DAILY_TURN_LIMIT_PER_USER]
        effective_limit = int(raw_default) if raw_default is not None else None

    return AdminUserDetailOut(
        id=user.id,
        name=user.name,
        email=user.email,
        is_admin=user.id in settings.admin_user_id_set,
        banned_until=user.banned_until,
        ban_reason=user.ban_reason,
        turns=int(agent_row[0] or 0),
        model_requests=int(agent_row[1] or 0),
        prompt_tokens=agent_row[2],
        completion_tokens=agent_row[3],
        measured_turns=int(agent_row[4] or 0),
        created_at=user.created_at,
        last_active_at=user.last_active_at,
        projects_count=active_projects + archived_projects,
        daily_ai_limit_override=user.daily_ai_limit_override,
        today_ai_turns=today_counts.get(user_id, 0),
        email_verified=user.email_verified_at is not None,
        active_projects_count=active_projects,
        archived_projects_count=archived_projects,
        chat_threads_count=chat_threads,
        chat_billable_turns=chat_billable,
        chat_byok_turns=chat_byok,
        feedback_reports_count=reports_cnt,
        effective_daily_ai_limit=effective_limit,
    )


async def list_audit_events(
    session: AsyncSession,
    *,
    action: str | None = None,
    target_type: str | None = None,
    actor_id: str | None = None,
    target_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[AuditEventOut]:
    """Возвращает записи журнала административных действий."""
    stmt = select(ModerationEvent)
    if action:
        stmt = stmt.where(ModerationEvent.action == action)
    if target_type:
        stmt = stmt.where(ModerationEvent.target_type == target_type)
    if actor_id:
        stmt = stmt.where(ModerationEvent.actor_id == actor_id)
    if target_id:
        stmt = stmt.where(ModerationEvent.target_id == target_id)
    rows = (
        await session.scalars(
            stmt.order_by(ModerationEvent.created_at.desc(), ModerationEvent.id.desc())
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return [
        AuditEventOut(
            id=row.id,
            actor_id=row.actor_id,
            target_type=row.target_type,
            target_id=row.target_id,
            action=row.action,
            reason=row.reason,
            details_json=row.details_json,
            created_at=row.created_at,
        )
        for row in rows
    ]


async def export_admin_dataset(
    session: AsyncSession,
    *,
    dataset: AdminExportDataset,
    export_format: AdminExportFormat,
    limit: int = 1000,
) -> tuple[str, str, str]:
    """Формирует безопасную выгрузку CSV/JSON (0 приватного контента, защита от формул)."""
    headers: list[str]
    records: list[dict[str, Any]]

    if dataset == "users":
        headers = [
            "id",
            "name",
            "email",
            "banned_until",
            "daily_ai_limit_override",
            "last_active_at",
            "created_at",
        ]
        rows = (
            await session.scalars(
                select(User).order_by(User.created_at.desc(), User.id.asc()).limit(limit)
            )
        ).all()
        records = [
            {
                "id": u.id,
                "name": u.name,
                "email": u.email,
                "banned_until": u.banned_until.isoformat() if u.banned_until else None,
                "daily_ai_limit_override": u.daily_ai_limit_override,
                "last_active_at": u.last_active_at.isoformat() if u.last_active_at else None,
                "created_at": u.created_at.isoformat(),
            }
            for u in rows
        ]
    elif dataset == "audit":
        headers = [
            "id",
            "actor_id",
            "target_type",
            "target_id",
            "action",
            "reason",
            "details_json",
            "created_at",
        ]
        audit_rows = (
            await session.scalars(
                select(ModerationEvent)
                .order_by(ModerationEvent.created_at.desc(), ModerationEvent.id.desc())
                .limit(limit)
            )
        ).all()
        records = [
            {
                "id": r.id,
                "actor_id": r.actor_id,
                "target_type": r.target_type,
                "target_id": r.target_id,
                "action": r.action,
                "reason": r.reason,
                "details_json": r.details_json,
                "created_at": r.created_at.isoformat(),
            }
            for r in audit_rows
        ]
    elif dataset == "ai_runs":
        headers = [
            "source",
            "id",
            "user_id",
            "provider",
            "model_id",
            "is_byok",
            "status",
            "model_requests_cnt",
            "prompt_tokens",
            "completion_tokens",
            "total_duration_ms",
            "error_code",
            "created_at",
        ]
        trainer_q = select(
            literal("trainer").label("source"),
            AgentRun.turn_id.label("id"),
            AgentRun.owner_id.label("user_id"),
            AgentRun.provider.label("provider"),
            AgentRun.model_id.label("model_id"),
            case((AgentRun.provider == "byok", 1), else_=0).label("is_byok"),
            AgentRun.status.label("status"),
            AgentRun.model_requests_cnt.label("model_requests_cnt"),
            AgentRun.prompt_tokens.label("prompt_tokens"),
            AgentRun.completion_tokens.label("completion_tokens"),
            AgentRun.total_duration_ms.label("total_duration_ms"),
            AgentRun.error_code.label("error_code"),
            AgentRun.created_at.label("created_at"),
        )
        chat_q = select(
            literal("chat").label("source"),
            ChatLlmRun.id.label("id"),
            ChatLlmRun.user_id.label("user_id"),
            ChatLlmRun.provider.label("provider"),
            ChatLlmRun.model_id.label("model_id"),
            case((ChatLlmRun.is_byok.is_(True), 1), else_=0).label("is_byok"),
            ChatLlmRun.status.label("status"),
            ChatLlmRun.model_requests_cnt.label("model_requests_cnt"),
            ChatLlmRun.prompt_tokens.label("prompt_tokens"),
            ChatLlmRun.completion_tokens.label("completion_tokens"),
            ChatLlmRun.total_duration_ms.label("total_duration_ms"),
            ChatLlmRun.error_code.label("error_code"),
            ChatLlmRun.created_at.label("created_at"),
        )
        u_sub = union_all(trainer_q, chat_q).subquery("export_ai_runs")
        ai_rows = (
            await session.execute(select(u_sub).order_by(u_sub.c.created_at.desc()).limit(limit))
        ).mappings()
        records = [
            {
                "source": r["source"],
                "id": r["id"],
                "user_id": r["user_id"],
                "provider": r["provider"],
                "model_id": r["model_id"],
                "is_byok": bool(r["is_byok"]),
                "status": r["status"],
                "model_requests_cnt": int(r["model_requests_cnt"] or 0),
                "prompt_tokens": r["prompt_tokens"],
                "completion_tokens": r["completion_tokens"],
                "total_duration_ms": int(r["total_duration_ms"] or 0),
                "error_code": r["error_code"],
                "created_at": r["created_at"].isoformat()
                if isinstance(r["created_at"], datetime)
                else str(r["created_at"]),
            }
            for r in ai_rows
        ]
    elif dataset == "feedback_reports":
        headers = [
            "id",
            "user_id",
            "kind",
            "status",
            "message",
            "route",
            "app_version",
            "viewport",
            "created_at",
        ]
        fb_rows = (
            await session.scalars(
                select(UserFeedback)
                .order_by(UserFeedback.created_at.desc(), UserFeedback.id.desc())
                .limit(limit)
            )
        ).all()
        records = [
            {
                "id": r.id,
                "user_id": r.user_id,
                "kind": r.kind,
                "status": r.status,
                "message": r.message,
                "route": r.route,
                "app_version": r.app_version,
                "viewport": r.viewport,
                "created_at": r.created_at.isoformat(),
            }
            for r in fb_rows
        ]
    else:
        headers = [
            "id",
            "user_id",
            "source",
            "message_id",
            "project_id",
            "rating",
            "reason",
            "comment",
            "provider",
            "model_id",
            "created_at",
        ]
        aif_rows = (
            await session.scalars(
                select(AiFeedback)
                .order_by(AiFeedback.created_at.desc(), AiFeedback.id.desc())
                .limit(limit)
            )
        ).all()
        records = [
            {
                "id": r.id,
                "user_id": r.user_id,
                "source": r.source,
                "message_id": r.message_id,
                "project_id": r.project_id,
                "rating": r.rating,
                "reason": r.reason,
                "comment": r.comment,
                "provider": r.provider,
                "model_id": r.model_id,
                "created_at": r.created_at.isoformat(),
            }
            for r in aif_rows
        ]

    if export_format == "json":
        body = json.dumps(records, ensure_ascii=False, indent=2)
        return body, "application/json; charset=utf-8", f"{dataset}.json"

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    for rec in records:
        writer.writerow([csv_safe_cell(rec.get(col)) for col in headers])
    return buf.getvalue(), "text/csv; charset=utf-8", f"{dataset}.csv"


async def list_admin_feedback_reports(
    session: AsyncSession,
    *,
    status_filter: str | None = None,
    kind: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> AdminFeedbackReportListOut:
    """Возвращает страницу пользовательских обращений для админ-инбокса."""
    conds = []
    if status_filter:
        conds.append(UserFeedback.status == status_filter)
    if kind:
        conds.append(UserFeedback.kind == kind)

    total = int((await session.scalar(select(func.count(UserFeedback.id)).where(*conds))) or 0)
    rows = (
        await session.scalars(
            select(UserFeedback)
            .where(*conds)
            .order_by(UserFeedback.created_at.desc(), UserFeedback.id.desc())
            .offset(offset)
            .limit(limit)
        )
    ).all()
    return AdminFeedbackReportListOut(
        items=[
            AdminFeedbackReportOut(
                id=r.id,
                user_id=r.user_id,
                kind=r.kind,
                message=r.message,
                route=r.route,
                app_version=r.app_version,
                viewport=r.viewport,
                status=r.status,
                created_at=r.created_at,
            )
            for r in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


async def list_admin_ai_feedback(
    session: AsyncSession,
    *,
    rating: str | None = None,
    source: str | None = None,
    provider: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> AdminAiFeedbackListOut:
    """Возвращает страницу оценок ответов ИИ и сводку по моделям."""
    conds = []
    if rating:
        conds.append(AiFeedback.rating == rating)
    if source:
        conds.append(AiFeedback.source == source)
    if provider:
        conds.append(AiFeedback.provider == provider)

    total = int((await session.scalar(select(func.count(AiFeedback.id)).where(*conds))) or 0)
    rows = (
        await session.scalars(
            select(AiFeedback)
            .where(*conds)
            .order_by(AiFeedback.updated_at.desc(), AiFeedback.id.desc())
            .offset(offset)
            .limit(limit)
        )
    ).all()
    summary_rows = (
        await session.execute(
            select(
                AiFeedback.source,
                AiFeedback.provider,
                AiFeedback.model_id,
                func.sum(case((AiFeedback.rating == "up", 1), else_=0)).label("up_count"),
                func.sum(case((AiFeedback.rating == "down", 1), else_=0)).label("down_count"),
            )
            .where(*conds)
            .group_by(AiFeedback.source, AiFeedback.provider, AiFeedback.model_id)
        )
    ).all()
    return AdminAiFeedbackListOut(
        items=[
            AdminAiFeedbackItemOut(
                id=r.id,
                user_id=r.user_id,
                source=r.source,
                message_id=r.message_id,
                project_id=r.project_id,
                rating=r.rating,
                reason=r.reason,
                comment=r.comment,
                provider=r.provider,
                model_id=r.model_id,
                created_at=r.created_at,
            )
            for r in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
        summary=[
            AdminAiFeedbackSummaryRow(
                source=str(s_src),
                provider=str(s_prov) if s_prov is not None else None,
                model_id=str(s_model) if s_model is not None else None,
                up_count=int(up_c or 0),
                down_count=int(down_c or 0),
            )
            for s_src, s_prov, s_model, up_c, down_c in summary_rows
        ],
    )


async def get_admin_ops(
    session: AsyncSession,
    settings: Settings,
    *,
    reaped_count: int = 0,
) -> AdminOpsOut:
    """Собирает диагностику SQLite/WAL, FTS5, зависших запусков и runtime-настроек."""
    journal_mode = str(
        (await session.execute(text("PRAGMA journal_mode"))).scalar_one_or_none() or "unknown"
    )
    fk_flag = bool((await session.execute(text("PRAGMA foreign_keys"))).scalar_one_or_none())
    quick_check = str(
        (await session.execute(text("PRAGMA quick_check"))).scalar_one_or_none() or "unknown"
    )

    db_path, wal_path = _sqlite_file_paths(settings.database_url)
    db_size = db_path.stat().st_size if db_path and db_path.exists() else None
    wal_size = wal_path.stat().st_size if wal_path and wal_path.exists() else None

    materials_count = int((await session.scalar(select(func.count(Material.id)))) or 0)
    fts_exists = (
        await session.execute(
            text("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'materials_fts'")
        )
    ).scalar_one_or_none()
    if fts_exists is not None:
        materials_fts_count: int | None = int(
            (await session.execute(text("SELECT COUNT(*) FROM materials_fts"))).scalar_one() or 0
        )
        fts_in_sync: bool | None = materials_fts_count == materials_count
    else:
        materials_fts_count = None
        fts_in_sync = None

    stale_cutoff = utc_now() - timedelta(seconds=settings.stale_run_seconds)
    running_agent = int(
        (
            await session.scalar(
                select(func.count(AgentRun.turn_id)).where(AgentRun.status == "running")
            )
        )
        or 0
    )
    stale_agent = int(
        (
            await session.scalar(
                select(func.count(AgentRun.turn_id)).where(
                    AgentRun.status == "running", AgentRun.created_at < stale_cutoff
                )
            )
        )
        or 0
    )
    running_chat = int(
        (
            await session.scalar(
                select(func.count(ChatLlmRun.id)).where(ChatLlmRun.status == "running")
            )
        )
        or 0
    )
    stale_chat = int(
        (
            await session.scalar(
                select(func.count(ChatLlmRun.id)).where(
                    ChatLlmRun.status == "running", ChatLlmRun.created_at < stale_cutoff
                )
            )
        )
        or 0
    )

    snapshot = await get_runtime_settings_snapshot(session, settings)
    return AdminOpsOut(
        storage=storage_health(settings),
        build_sha=settings.app_build_sha,
        sqlite_journal_mode=journal_mode,
        sqlite_foreign_keys=fk_flag,
        sqlite_quick_check=quick_check,
        db_size_bytes=db_size,
        wal_size_bytes=wal_size,
        materials_count=materials_count,
        materials_fts_count=materials_fts_count,
        fts_in_sync=fts_in_sync,
        running_agent_runs=running_agent,
        stale_agent_runs=stale_agent,
        running_chat_runs=running_chat,
        stale_chat_runs=stale_chat,
        runtime=AdminOpsRuntimeOut(
            registration_mode=snapshot[KEY_REGISTRATION_MODE],
            maintenance_mode=snapshot[KEY_MAINTENANCE_MODE],
            maintenance_message=snapshot[KEY_MAINTENANCE_MESSAGE],
            daily_turn_limit_per_user=snapshot[KEY_DAILY_TURN_LIMIT_PER_USER],
            daily_turn_limit_global=snapshot[KEY_DAILY_TURN_LIMIT_GLOBAL],
            has_user_limit_override=bool(snapshot["has_user_limit_override"]),
            has_global_limit_override=bool(snapshot["has_global_limit_override"]),
            env_daily_turn_limit_per_user=settings.daily_turn_limit_per_user,
            env_daily_turn_limit_global=settings.daily_turn_limit_global,
        ),
        reaped_count=reaped_count,
    )


async def apply_admin_ops_update(
    session: AsyncSession,
    *,
    payload: AdminOpsUpdateRequest,
    actor_id: str,
    settings: Settings,
) -> AdminOpsOut:
    """Применяет изменения runtime-настроек и при необходимости очищает зависшие запуски."""
    changed: dict[str, Any] = {}
    fields = payload.model_fields_set

    if "registration_mode" in fields and payload.registration_mode is not None:
        await set_runtime_value(session, KEY_REGISTRATION_MODE, payload.registration_mode, actor_id)
        changed[KEY_REGISTRATION_MODE] = payload.registration_mode

    if "maintenance_mode" in fields and payload.maintenance_mode is not None:
        await set_runtime_value(session, KEY_MAINTENANCE_MODE, payload.maintenance_mode, actor_id)
        changed[KEY_MAINTENANCE_MODE] = payload.maintenance_mode

    if "maintenance_message" in fields:
        cleaned_msg = payload.maintenance_message.strip() if payload.maintenance_message else None
        await set_runtime_value(session, KEY_MAINTENANCE_MESSAGE, cleaned_msg, actor_id)
        changed[KEY_MAINTENANCE_MESSAGE] = bool(cleaned_msg)

    if "daily_turn_limit_per_user" in fields:
        await set_runtime_value(
            session, KEY_DAILY_TURN_LIMIT_PER_USER, payload.daily_turn_limit_per_user, actor_id
        )
        changed[KEY_DAILY_TURN_LIMIT_PER_USER] = payload.daily_turn_limit_per_user

    if "daily_turn_limit_global" in fields:
        await set_runtime_value(
            session, KEY_DAILY_TURN_LIMIT_GLOBAL, payload.daily_turn_limit_global, actor_id
        )
        changed[KEY_DAILY_TURN_LIMIT_GLOBAL] = payload.daily_turn_limit_global

    reaped = 0
    if payload.reap_stale_runs_now:
        reaped = await reap_stale_runs(session, stale_seconds=settings.stale_run_seconds)
        changed["reaped_stale_runs"] = reaped

    if changed:
        write_audit_event(
            session,
            actor_id=actor_id,
            action="ops_update",
            target_type="runtime_settings",
            target_id="platform",
            reason=payload.reason,
            details=changed,
        )

    await session.flush()
    return await get_admin_ops(session, settings, reaped_count=reaped)


async def apply_user_quota_override(
    session: AsyncSession,
    *,
    user_id: str,
    payload: QuotaUpdateRequest,
    actor_id: str,
) -> AdminAccountOut | None:
    """Валидирует и обновляет персональную квоту ИИ с записью аудита."""
    validated = _validate_quota_override(payload.daily_ai_limit_override)
    target = await session.get(User, user_id)
    if target is None:
        raise AppError("NOT_FOUND", "Аккаунт не найден", 404)
    old_value = target.daily_ai_limit_override
    target.daily_ai_limit_override = validated
    write_audit_event(
        session,
        actor_id=actor_id,
        action="set_quota",
        target_type="user",
        target_id=user_id,
        reason=payload.reason,
        details={"old": old_value, "new": validated},
    )
    return None
