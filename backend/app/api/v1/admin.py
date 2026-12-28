"""Закрытое API администратора: аналитика, квоты, аудит, экспорт, фидбэк и ops."""

from datetime import UTC, datetime, time, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import DbSessionDep, SessionFactoryDep, SettingsDep
from app.core.errors import COMMON_ERROR_RESPONSES, AppError
from app.core.security import CurrentUserDep
from app.llm.metrics import ProviderStats, provider_stats
from app.llm.site import primary_model, read_site_configuration
from app.services.accounts import erase_account
from app.services.admin import (
    AdminAccountOut,
    AdminAiFeedbackListOut,
    AdminExportDataset,
    AdminExportFormat,
    AdminFeedbackReportListOut,
    AdminFeedbackReportOut,
    AdminOpsOut,
    AdminOpsUpdateRequest,
    AdminTriageOut,
    AdminUserDetailOut,
    AdminUserSort,
    AdminUserStatusFilter,
    AiAnalyticsOut,
    AuditEventOut,
    FeedbackReportStatusUpdate,
    ProductAnalyticsOut,
    QuotaUpdateRequest,
    apply_admin_ops_update,
    apply_user_quota_override,
    export_admin_dataset,
    get_admin_ops,
    get_admin_triage,
    get_admin_user_detail,
    get_ai_analytics,
    get_product_analytics,
    list_admin_ai_feedback,
    list_admin_feedback_reports,
    list_admin_users,
    list_audit_events,
    write_audit_event,
)
from app.services.insights import Insights, insights
from app.services.quotas import (
    PlatformPolicy,
    PolicyStatus,
    platform_policy,
    policy_status,
    set_runtime_value,
)
from app.services.storage_health import StorageHealth, storage_health
from app.storage.database import begin_immediate
from app.storage.models import AgentRun, Project, User, UserFeedback, utc_now

router = APIRouter(prefix="/api/v1/admin", tags=["admin"], responses=COMMON_ERROR_RESPONSES)


def _require_admin(user: CurrentUserDep, settings: SettingsDep) -> User:
    if user.id not in settings.admin_user_id_set:
        raise AppError("FORBIDDEN", "Требуются права администратора", 403)
    return user


AdminDep = Annotated[User, Depends(_require_admin)]


class AdminDayUsage(BaseModel):
    day: str
    attempts: int = 0
    new_requests: int = 0
    retries: int = 0
    model_requests: int = 0
    errors: int = 0
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    measured_attempts: int = 0
    avg_response_ms: float | None = None


class AdminMetrics(BaseModel):
    storage: StorageHealth
    providers: list[ProviderStats]
    timezone: str = "Asia/Yekaterinburg"
    build_sha: str = "dev"
    llm_model: str = "mock"
    retained_projects_created: int
    retained_projects_total: int
    days: list[AdminDayUsage]
    errors_by_code: dict[str, int]


class BanRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    until: datetime
    reason: str = Field(min_length=3, max_length=300)


class AdminDeleteRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    reason: str = Field(min_length=3, max_length=300)


class RevokeSessionsRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    reason: str | None = Field(default=None, max_length=300)


@router.get("/policy")
async def read_policy(admin: AdminDep, session: DbSessionDep) -> PolicyStatus:
    return await policy_status(session, await platform_policy(session))


@router.put("/policy")
async def update_policy(
    admin: AdminDep, payload: PlatformPolicy, factory: SessionFactoryDep
) -> PolicyStatus:
    async with begin_immediate(factory) as session:
        members = {uid for group in payload.groups for uid in group.users}
        if members:
            found = set(await session.scalars(select(User.id).where(User.id.in_(members))))
            old = {uid for group in (await platform_policy(session)).groups for uid in group.users}
            if members - found - old:
                raise AppError("VALIDATION_ERROR", "В группе есть неизвестный ID пользователя", 422)
        await set_runtime_value(session, "platform_policy", payload.model_dump(), admin.id)
        write_audit_event(
            session,
            actor_id=admin.id,
            action="platform_policy",
            target_type="platform",
            details={**payload.model_dump(exclude={"groups"}), "group_count": len(payload.groups)},
        )
        return await policy_status(session, payload)


@router.get("/insights")
async def get_insights(
    admin: AdminDep, session: DbSessionDep, days: Annotated[int, Query(ge=1, le=90)] = 30
) -> Insights:
    return await insights(session, days)


@router.get("/metrics")
async def admin_metrics(
    _admin: AdminDep,
    session: DbSessionDep,
    settings: SettingsDep,
    days: Annotated[int, Query(ge=1, le=90)] = 14,
) -> AdminMetrics:
    zone = timezone(timedelta(hours=5))
    today = utc_now().astimezone(zone).date()
    first = today - timedelta(days=days - 1)
    start = datetime.combine(first, time.min, tzinfo=zone).astimezone(UTC)
    counted = (
        AgentRun.provider != "mock",
        AgentRun.created_at >= start,
        AgentRun.model_requests_cnt > 0,
    )
    day = func.date(AgentRun.created_at, "+5 hours")
    failed = AgentRun.status == "failed"
    rows = (
        await session.execute(
            select(
                day.label("day"),
                func.count().label("attempts"),
                func.sum(case((AgentRun.attempt_no == 1, 1), else_=0)).label("new_requests"),
                func.sum(case((AgentRun.attempt_no > 1, 1), else_=0)).label("retries"),
                func.sum(AgentRun.model_requests_cnt).label("model_requests"),
                func.sum(case((failed, 1), else_=0)).label("errors"),
                func.sum(AgentRun.prompt_tokens).label("prompt_tokens"),
                func.sum(AgentRun.completion_tokens).label("completion_tokens"),
                func.count(AgentRun.prompt_tokens).label("measured_attempts"),
                func.avg(case((AgentRun.total_duration_ms > 0, AgentRun.total_duration_ms))).label(
                    "avg_response_ms"
                ),
            )
            .where(*counted, AgentRun.status.in_(("succeeded", "failed")))
            .group_by(day)
        )
    ).mappings()
    by_day = {row["day"]: AdminDayUsage.model_validate(row) for row in rows}
    error_rows = (
        await session.execute(
            select(func.coalesce(AgentRun.error_code, "UNKNOWN"), func.count())
            .where(*counted, failed)
            .group_by(AgentRun.error_code)
        )
    ).all()
    return AdminMetrics(
        storage=storage_health(settings),
        providers=provider_stats(),
        build_sha=settings.app_build_sha,
        llm_model=primary_model(await read_site_configuration(session), settings)[1],
        retained_projects_created=(
            await session.scalar(select(func.count(Project.id)).where(Project.created_at >= start))
        )
        or 0,
        retained_projects_total=(await session.scalar(select(func.count(Project.id)))) or 0,
        days=[
            by_day.get(date_string, AdminDayUsage(day=date_string))
            for i in range(days)
            for date_string in [(first + timedelta(days=i)).isoformat()]
        ],
        errors_by_code={code: count for code, count in error_rows},
    )


@router.get("/triage")
async def admin_triage(
    _admin: AdminDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> AdminTriageOut:
    """Возвращает сводку сигналов, требующих внимания администратора."""
    return await get_admin_triage(session, settings)


@router.get("/analytics/product")
async def admin_analytics_product(
    _admin: AdminDep,
    session: DbSessionDep,
    days: Annotated[int, Query(ge=7, le=90)] = 30,
) -> ProductAnalyticsOut:
    """Возвращает DAU/WAU/MAU (UTC+5), воронку из 7 шагов и удержание D1/D7/D30."""
    return await get_product_analytics(session, days=days)


@router.get("/analytics/ai")
async def admin_analytics_ai(
    _admin: AdminDep,
    session: DbSessionDep,
    days: Annotated[int, Query(ge=1, le=90)] = 14,
) -> AiAnalyticsOut:
    """Возвращает объединённую статистику ИИ (тренер + /chat) с разделением mock/BYOK."""
    return await get_ai_analytics(session, days=days)


@router.get("/users")
async def list_accounts(
    _admin: AdminDep,
    session: DbSessionDep,
    settings: SettingsDep,
    q: Annotated[str | None, Query(max_length=120)] = None,
    status_filter: Annotated[AdminUserStatusFilter, Query(alias="status")] = "all",
    sort: Annotated[AdminUserSort, Query()] = "created_desc",
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[AdminAccountOut]:
    """Возвращает список аккаунтов с поиском, фильтрами и сортировкой."""
    return await list_admin_users(
        session,
        settings,
        q=q,
        status_filter=status_filter,
        sort=sort,
        offset=offset,
        limit=limit,
    )


@router.get("/users/{user_id}")
async def get_account_detail(
    user_id: str,
    _admin: AdminDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> AdminUserDetailOut:
    """Возвращает Zero-PII карточку метаданных пользователя без приватного контента."""
    return await get_admin_user_detail(session, settings, user_id)


async def _load_target(session: AsyncSession, user_id: str, settings: SettingsDep) -> User:
    if user_id in settings.admin_user_id_set:
        raise AppError("ADMIN_ACCOUNT_PROTECTED", "Действие над администратором запрещено", 409)
    user = await session.get(User, user_id)
    if user is None:
        raise AppError("NOT_FOUND", "Аккаунт не найден", 404)
    return user


@router.put("/users/{user_id}/ban", status_code=status.HTTP_204_NO_CONTENT)
async def ban_account(
    user_id: str,
    payload: BanRequest,
    admin: AdminDep,
    factory: SessionFactoryDep,
    settings: SettingsDep,
) -> Response:
    if payload.until.utcoffset() is None or payload.until <= utc_now():
        raise AppError(
            "INVALID_BAN_EXPIRATION", "Укажите будущие дату и время с часовым поясом", 422
        )
    async with begin_immediate(factory) as session:
        target = await _load_target(session, user_id, settings)
        target.banned_until = payload.until
        target.ban_reason = payload.reason
        target.auth_version += 1
        write_audit_event(
            session,
            actor_id=admin.id,
            action="ban",
            target_type="user",
            target_id=user_id,
            reason=payload.reason,
            details={"until": payload.until.isoformat()},
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/users/{user_id}/ban", status_code=status.HTTP_204_NO_CONTENT)
async def unban_account(
    user_id: str, admin: AdminDep, factory: SessionFactoryDep, settings: SettingsDep
) -> Response:
    async with begin_immediate(factory) as session:
        target = await _load_target(session, user_id, settings)
        target.banned_until = target.ban_reason = None
        write_audit_event(
            session,
            actor_id=admin.id,
            action="unban",
            target_type="user",
            target_id=user_id,
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/users/{user_id}/revoke-sessions", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_account_sessions(
    user_id: str,
    admin: AdminDep,
    factory: SessionFactoryDep,
    settings: SettingsDep,
    payload: RevokeSessionsRequest | None = None,
) -> Response:
    """Принудительно отзывает все активные JWT пользователя инкрементом auth_version."""
    async with begin_immediate(factory) as session:
        target = await _load_target(session, user_id, settings)
        target.auth_version += 1
        write_audit_event(
            session,
            actor_id=admin.id,
            action="revoke_sessions",
            target_type="user",
            target_id=user_id,
            reason=payload.reason if payload else None,
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/users/{user_id}/quota")
async def update_account_quota(
    user_id: str,
    payload: QuotaUpdateRequest,
    admin: AdminDep,
    factory: SessionFactoryDep,
    settings: SettingsDep,
) -> AdminUserDetailOut:
    """Устанавливает персональную суточную квоту ИИ (null, -1 или 1..10000)."""
    async with begin_immediate(factory) as session:
        await apply_user_quota_override(
            session,
            user_id=user_id,
            payload=payload,
            actor_id=admin.id,
        )
        await session.flush()
        return await get_admin_user_detail(session, settings, user_id)


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_account(
    user_id: str,
    payload: AdminDeleteRequest,
    admin: AdminDep,
    factory: SessionFactoryDep,
    settings: SettingsDep,
) -> Response:
    async with begin_immediate(factory) as session:
        target = await _load_target(session, user_id, settings)
        await erase_account(session, target, settings)
        write_audit_event(
            session,
            actor_id=admin.id,
            action="delete",
            target_type="user",
            target_id=user_id,
            reason=payload.reason,
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/audit")
async def admin_audit_log(
    _admin: AdminDep,
    session: DbSessionDep,
    action: Annotated[str | None, Query(max_length=48)] = None,
    target_type: Annotated[str | None, Query(max_length=32)] = None,
    actor_id: Annotated[str | None, Query(max_length=36)] = None,
    target_id: Annotated[str | None, Query(max_length=64)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[AuditEventOut]:
    """Возвращает журнал административных действий с фильтрами и пагинацией."""
    return await list_audit_events(
        session,
        action=action,
        target_type=target_type,
        actor_id=actor_id,
        target_id=target_id,
        limit=limit,
        offset=offset,
    )


@router.get("/exports/{dataset}")
async def admin_export_dataset(
    dataset: AdminExportDataset,
    admin: AdminDep,
    factory: SessionFactoryDep,
    export_format: Annotated[AdminExportFormat, Query(alias="format")] = "csv",
    limit: Annotated[int, Query(ge=1, le=5000)] = 1000,
) -> Response:
    """Выгружает безопасные метаданные в CSV/JSON с защитой от formula injection."""
    async with begin_immediate(factory) as session:
        body, media_type, filename = await export_admin_dataset(
            session,
            dataset=dataset,
            export_format=export_format,
            limit=limit,
        )
        write_audit_event(
            session,
            actor_id=admin.id,
            action="export_data",
            target_type="export",
            target_id=dataset,
            details={"format": export_format, "limit": limit},
        )
    return Response(
        content=body,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/feedback/reports")
async def admin_list_feedback_reports(
    _admin: AdminDep,
    session: DbSessionDep,
    status_filter: Annotated[str | None, Query(alias="status", max_length=16)] = None,
    kind: Annotated[str | None, Query(max_length=16)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AdminFeedbackReportListOut:
    """Возвращает обращения обратной связи для админ-инбокса."""
    return await list_admin_feedback_reports(
        session,
        status_filter=status_filter,
        kind=kind,
        limit=limit,
        offset=offset,
    )


@router.patch("/feedback/reports/{report_id}")
async def admin_update_feedback_report_status(
    report_id: str,
    payload: FeedbackReportStatusUpdate,
    admin: AdminDep,
    factory: SessionFactoryDep,
) -> AdminFeedbackReportOut:
    """Обновляет статус обращения обратной связи и фиксирует событие аудита."""
    async with begin_immediate(factory) as session:
        report = await session.get(UserFeedback, report_id)
        if report is None:
            raise AppError("NOT_FOUND", "Обращение не найдено", 404)
        old_status = report.status
        report.status = payload.status
        write_audit_event(
            session,
            actor_id=admin.id,
            action="feedback_report_status",
            target_type="feedback_report",
            target_id=report_id,
            reason=payload.note,
            details={"old_status": old_status, "new_status": payload.status},
        )
        await session.flush()
        return AdminFeedbackReportOut(
            id=report.id,
            user_id=report.user_id,
            kind=report.kind,
            message=report.message,
            route=report.route,
            app_version=report.app_version,
            viewport=report.viewport,
            status=report.status,
            created_at=report.created_at,
        )


@router.get("/feedback/ai")
async def admin_list_ai_feedback(
    _admin: AdminDep,
    session: DbSessionDep,
    rating: Annotated[str | None, Query(max_length=8)] = None,
    source: Annotated[str | None, Query(max_length=16)] = None,
    provider: Annotated[str | None, Query(max_length=32)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AdminAiFeedbackListOut:
    """Возвращает оценки ответов ИИ и сводку по моделям."""
    return await list_admin_ai_feedback(
        session,
        rating=rating,
        source=source,
        provider=provider,
        limit=limit,
        offset=offset,
    )


@router.get("/ops")
async def admin_ops_status(
    _admin: AdminDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> AdminOpsOut:
    """Возвращает диагностику SQLite/WAL, FTS5, зависших запусков и runtime-настроек."""
    return await get_admin_ops(session, settings)


@router.patch("/ops")
async def admin_ops_update(
    request: Request,
    payload: AdminOpsUpdateRequest,
    admin: AdminDep,
    factory: SessionFactoryDep,
    settings: SettingsDep,
) -> AdminOpsOut:
    """Обновляет runtime-режимы (регистрация, обслуживание, квоты) и чистит зависшие запуски."""
    async with begin_immediate(factory) as session:
        result = await apply_admin_ops_update(
            session,
            payload=payload,
            actor_id=admin.id,
            settings=settings,
        )
    request.app.state.maintenance_state = (
        result.runtime.maintenance_mode,
        result.runtime.maintenance_message,
    )
    return result
