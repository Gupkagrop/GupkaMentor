"""Маршрут проверки доступности сервиса и БД."""

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import text

from app.api.deps import DbSessionDep, SettingsDep
from app.core.errors import COMMON_ERROR_RESPONSES, AppError
from app.llm.site import primary_model, read_site_configuration

router = APIRouter(prefix="/api/v1", tags=["health"], responses=COMMON_ERROR_RESPONSES)

_REQUIRED_TABLES = frozenset(
    {
        "users",
        "projects",
        "artifacts",
        "dialogs",
        "backlog_items",
        "sprints",
        "project_memory",
        "registration_invitations",
        "backlog_trash",
        "document_approvals",
        "document_approval_events",
        "section_owners",
        "personal_project_shares",
        "chat_branches",
        "chat_messages_search_fts",
        "messages_search_fts",
        "mentor_decision_events",
        "mentor_excluded_materials",
        "email_preferences",
        "discussion_notes",
        "discussion_state",
    }
)
_REQUIRED_BACKLOG_COLUMNS = frozenset({"result_url", "started_at", "completed_at", "due_date"})
_EXPECTED_ALEMBIC_REVISION = "0024_message_search"


class HealthResponse(BaseModel):
    """Схема ответа проверки работоспособности сервиса."""

    status: str
    llm_provider: str
    llm_model: str
    build_sha: str
    db: str


@router.get("/health")
async def health_check(session: DbSessionDep, settings: SettingsDep) -> HealthResponse:
    """Проверяет соединение с SQLite, ключевые таблицы, столбцы и ревизию миграций."""
    await session.execute(text("SELECT 1"))
    found_tables = set(
        (
            await session.execute(
                text(
                    "SELECT name FROM sqlite_master "
                    "WHERE type = 'table' AND name IN "
                    "('users', 'projects', 'artifacts', 'dialogs', 'backlog_items', "
                    "'sprints', 'project_memory', 'registration_invitations', "
                    "'backlog_trash', 'email_preferences', 'discussion_notes', "
                    "'document_approval_events','section_owners', "
                    "'personal_project_shares','chat_branches', "
                    "'chat_messages_search_fts','messages_search_fts', "
                    "'document_approvals','mentor_decision_events','mentor_excluded_materials', "
                    "'discussion_state', 'alembic_version')"
                )
            )
        )
        .scalars()
        .all()
    )
    missing = sorted(_REQUIRED_TABLES - found_tables)
    if missing:
        raise AppError(
            code="DB_SCHEMA_NOT_READY",
            message="Схема базы данных не инициализирована",
            status_code=503,
            details={"missing_tables": missing},
        )

    backlog_cols = {
        str(row[1])
        for row in (await session.execute(text("PRAGMA table_info(backlog_items)"))).all()
    }
    missing_cols = sorted(_REQUIRED_BACKLOG_COLUMNS - backlog_cols)
    if missing_cols:
        raise AppError(
            code="DB_SCHEMA_NOT_READY",
            message="Схема таблицы backlog_items не обновлена",
            status_code=503,
            details={"missing_columns": missing_cols},
        )

    if "alembic_version" in found_tables or settings.llm_env == "prod":
        if "alembic_version" not in found_tables:
            raise AppError(
                code="DB_SCHEMA_NOT_READY",
                message="Таблица версий миграций alembic_version отсутствует",
                status_code=503,
            )
        revisions = list(
            (await session.execute(text("SELECT version_num FROM alembic_version"))).scalars().all()
        )
        if revisions != [_EXPECTED_ALEMBIC_REVISION]:
            raise AppError(
                code="DB_SCHEMA_NOT_READY",
                message="Версия схемы базы данных не соответствует ожидаемой ревизии",
                status_code=503,
                details={
                    "expected_revision": _EXPECTED_ALEMBIC_REVISION,
                    "current_revisions": revisions,
                },
            )
    provider, model = primary_model(await read_site_configuration(session), settings)
    return HealthResponse(
        status="ok",
        llm_provider=provider,
        llm_model=model,
        build_sha=settings.app_build_sha,
        db="ok",
    )
