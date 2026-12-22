"""Сервисный слой рабочего пространства 320:3 (per project+user) и preferences (per user)."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import AppError
from app.schemas.workspace import (
    MAX_SEEN_TOOLS,
    NavigationPreferences,
    NavigationSurfaceLayout,
    UserPreferencesOut,
    UserPreferencesPutRequest,
    WorkspaceOut,
    WorkspacePutRequest,
    WorkspaceState,
)
from app.services.membership import get_accessible_project, require_active_project
from app.storage.database import begin_immediate
from app.storage.models import (
    ChatThread,
    Dialog,
    ProjectMember,
    ProjectWorkspace,
    UserPreference,
    utc_now,
)


async def get_workspace(
    session: AsyncSession,
    project_id: str,
    user_id: str,
) -> WorkspaceOut:
    """Возвращает сохранённое рабочее пространство 320:3 либо пустую ревизию 0."""
    await get_accessible_project(session, project_id, user_id)
    row = await session.scalar(
        select(ProjectWorkspace).where(
            ProjectWorkspace.project_id == project_id,
            ProjectWorkspace.user_id == user_id,
        )
    )
    if row is None:
        return WorkspaceOut(
            project_id=project_id,
            schema_version=1,
            revision=0,
            state=WorkspaceState(),
            updated_at=None,
        )
    state = WorkspaceState.model_validate(row.state_json)
    if state.active_dialog_id is not None:
        dialog_exists = await session.scalar(
            select(Dialog.id).where(
                Dialog.id == state.active_dialog_id,
                Dialog.project_id == project_id,
            )
        )
        if dialog_exists is None:
            state = state.model_copy(update={"active_dialog_id": None})
    return WorkspaceOut(
        project_id=project_id,
        schema_version=row.schema_version,
        revision=row.revision,
        state=state,
        updated_at=row.updated_at,
    )


async def put_workspace(
    session_factory: async_sessionmaker[AsyncSession],
    project_id: str,
    user_id: str,
    payload: WorkspacePutRequest,
) -> WorkspaceOut:
    """Атомарно сохраняет workspace с проверкой expected_revision и монотонным trainer_seen."""
    async with begin_immediate(session_factory) as session:
        _project, member = await require_active_project(session, project_id, user_id)

        if payload.state.active_dialog_id is not None:
            dialog_exists = await session.scalar(
                select(Dialog.id).where(
                    Dialog.id == payload.state.active_dialog_id,
                    Dialog.project_id == project_id,
                )
            )
            if dialog_exists is None:
                raise AppError(
                    code="VALIDATION_ERROR",
                    message="Выбранный active_dialog_id не принадлежит данному проекту",
                    status_code=422,
                )

        row = await session.scalar(
            select(ProjectWorkspace).where(
                ProjectWorkspace.project_id == project_id,
                ProjectWorkspace.user_id == user_id,
            )
        )
        current_revision = row.revision if row is not None else 0
        current_state = (
            WorkspaceState.model_validate(row.state_json) if row is not None else WorkspaceState()
        )
        if payload.expected_revision != current_revision:
            raise AppError(
                code="WORKSPACE_VERSION_CONFLICT",
                message="Состояние рабочего пространства устарело, обновите данные",
                status_code=409,
                details={
                    "expected_revision": payload.expected_revision,
                    "current_revision": current_revision,
                    "current_state": current_state.model_dump(mode="json"),
                },
            )

        merged_seen = sorted(
            {item.strip() for item in current_state.trainer_seen_tools if item.strip()}
            | {item.strip() for item in payload.state.trainer_seen_tools if item.strip()}
        )
        if len(merged_seen) > MAX_SEEN_TOOLS:
            raise AppError(
                code="VALIDATION_ERROR",
                message=f"Превышен лимит записей trainer_seen_tools (максимум {MAX_SEEN_TOOLS})",
                status_code=422,
            )
        state_dump = {**payload.state.model_dump(mode="json"), "trainer_seen_tools": merged_seen}
        merged_state = WorkspaceState.model_validate(state_dump)
        now = utc_now()
        new_revision = current_revision + 1

        if row is None:
            row = ProjectWorkspace(
                project_id=project_id,
                user_id=user_id,
                schema_version=payload.schema_version,
                revision=new_revision,
                state_json=state_dump,
                updated_at=now,
            )
            session.add(row)
        else:
            row.schema_version = payload.schema_version
            row.revision = new_revision
            row.state_json = state_dump
            row.updated_at = now
        member.last_opened_at = now
        await session.flush()

        return WorkspaceOut(
            project_id=project_id,
            schema_version=row.schema_version,
            revision=row.revision,
            state=merged_state,
            updated_at=row.updated_at,
        )


def _parse_stored_navigation(raw: dict[str, Any] | None) -> NavigationPreferences:
    """Нормализует сохранённый JSON навигации (обратная совместимость для пустых строк)."""
    if not raw:
        return NavigationPreferences()
    try:
        return NavigationPreferences.model_validate(raw)
    except ValueError:
        return NavigationPreferences()


def _extract_nav_target_ids(nav: NavigationPreferences) -> tuple[set[str], set[str]]:
    """Собирает project_id и chat_id из ключей избранного для пакетной проверки прав."""
    project_ids: set[str] = set()
    chat_ids: set[str] = set()
    for key in nav.favorites:
        if key.startswith("project:"):
            project_ids.add(key.split(":", 1)[1])
        elif key.startswith("tool:"):
            parts = key.split(":")
            if len(parts) == 3:
                project_ids.add(parts[1])
        elif key.startswith("chat:"):
            chat_ids.add(key.split(":", 1)[1])
    return project_ids, chat_ids


def _filter_nav_key(
    key: str,
    *,
    is_admin: bool,
    allowed_projects: set[str],
    allowed_chats: set[str],
) -> bool:
    """Проверяет доступность одного ключа навигации без раскрытия чужих сущностей."""
    if key == "module:admin":
        return is_admin
    if key.startswith("project:"):
        return key.split(":", 1)[1] in allowed_projects
    if key.startswith("tool:"):
        parts = key.split(":")
        return len(parts) == 3 and parts[1] in allowed_projects
    if key.startswith("chat:"):
        return key.split(":", 1)[1] in allowed_chats
    return True


async def _sanitize_navigation_for_user(
    session: AsyncSession,
    user_id: str,
    *,
    is_admin: bool,
    nav: NavigationPreferences,
) -> NavigationPreferences:
    """Пакетно скрывает недоступные проекты, инструменты, чаты и module:admin."""
    project_ids, chat_ids = _extract_nav_target_ids(nav)

    allowed_projects: set[str] = set()
    if project_ids:
        allowed_projects = set(
            (
                await session.scalars(
                    select(ProjectMember.project_id).where(
                        ProjectMember.user_id == user_id,
                        ProjectMember.project_id.in_(project_ids),
                    )
                )
            ).all()
        )

    allowed_chats: set[str] = set()
    if chat_ids:
        chat_rows = (
            await session.execute(
                select(ChatThread.id, ChatThread.linked_project_id).where(
                    ChatThread.user_id == user_id,
                    ChatThread.id.in_(chat_ids),
                )
            )
        ).all()
        chat_project_ids = {proj_id for _cid, proj_id in chat_rows if proj_id is not None}
        chat_member_projects: set[str] = set()
        if chat_project_ids:
            missing_projects = chat_project_ids - allowed_projects
            chat_member_projects = chat_project_ids & allowed_projects
            if missing_projects:
                chat_member_projects |= set(
                    (
                        await session.scalars(
                            select(ProjectMember.project_id).where(
                                ProjectMember.user_id == user_id,
                                ProjectMember.project_id.in_(missing_projects),
                            )
                        )
                    ).all()
                )
        for cid, proj_id in chat_rows:
            if proj_id is None or proj_id in chat_member_projects:
                allowed_chats.add(cid)

    filtered_favorites = [
        key
        for key in nav.favorites
        if _filter_nav_key(
            key,
            is_admin=is_admin,
            allowed_projects=allowed_projects,
            allowed_chats=allowed_chats,
        )
    ]
    desktop_quick = [key for key in nav.desktop.quick if is_admin or key != "module:admin"]
    mobile_quick = [key for key in nav.mobile.quick if is_admin or key != "module:admin"]
    return NavigationPreferences(
        favorites=filtered_favorites,
        desktop=NavigationSurfaceLayout(
            quick=desktop_quick,
            collapsed=list(nav.desktop.collapsed),
        ),
        mobile=NavigationSurfaceLayout(
            quick=mobile_quick,
            collapsed=list(nav.mobile.collapsed),
        ),
    )


async def get_user_preferences(
    session: AsyncSession,
    user_id: str,
    *,
    is_admin: bool = False,
) -> UserPreferencesOut:
    """Возвращает глобальные флаги показа теории и синхронизируемую навигацию."""
    row = await session.scalar(select(UserPreference).where(UserPreference.user_id == user_id))
    if row is None:
        return UserPreferencesOut(
            theory_seen_tools=[],
            navigation=NavigationPreferences(),
            navigation_revision=0,
            updated_at=None,
        )
    safe_nav = await _sanitize_navigation_for_user(
        session,
        user_id,
        is_admin=is_admin,
        nav=_parse_stored_navigation(row.navigation_json),
    )
    return UserPreferencesOut(
        theory_seen_tools=list(row.theory_seen_tools_json or []),
        navigation=safe_nav,
        navigation_revision=int(row.navigation_revision or 0),
        updated_at=row.updated_at,
    )


async def put_user_preferences(
    session_factory: async_sessionmaker[AsyncSession],
    user_id: str,
    payload: UserPreferencesPutRequest,
    *,
    is_admin: bool = False,
) -> UserPreferencesOut:
    """Независимо обновляет theory_seen_tools и navigation (с ревизией и проверкой прав)."""
    async with begin_immediate(session_factory) as session:
        row = await session.scalar(select(UserPreference).where(UserPreference.user_id == user_id))
        existing_seen = list(row.theory_seen_tools_json or []) if row is not None else []
        current_rev = int(row.navigation_revision or 0) if row is not None else 0
        current_raw_nav = _parse_stored_navigation(row.navigation_json if row is not None else None)

        if payload.navigation is not None and payload.expected_navigation_revision != current_rev:
            safe_current = await _sanitize_navigation_for_user(
                session, user_id, is_admin=is_admin, nav=current_raw_nav
            )
            raise AppError(
                code="PREFERENCES_VERSION_CONFLICT",
                message="Настройки навигации были изменены на другом устройстве",
                status_code=409,
                details={
                    "expected_revision": payload.expected_navigation_revision,
                    "current_revision": current_rev,
                    "current_navigation": safe_current.model_dump(mode="json"),
                },
            )

        if payload.theory_seen_tools is not None:
            merged_seen = sorted(
                {item.strip() for item in existing_seen if item.strip()}
                | {item.strip() for item in payload.theory_seen_tools if item.strip()}
            )
            if len(merged_seen) > MAX_SEEN_TOOLS:
                raise AppError(
                    code="VALIDATION_ERROR",
                    message=(
                        f"Превышен лимит записей theory_seen_tools (максимум {MAX_SEEN_TOOLS})"
                    ),
                    status_code=422,
                )
        else:
            merged_seen = existing_seen

        if payload.navigation is not None:
            next_nav = await _sanitize_navigation_for_user(
                session, user_id, is_admin=is_admin, nav=payload.navigation
            )
            next_rev = current_rev + 1
            next_nav_dump = next_nav.model_dump(mode="json")
        else:
            next_nav = await _sanitize_navigation_for_user(
                session, user_id, is_admin=is_admin, nav=current_raw_nav
            )
            next_rev = current_rev
            next_nav_dump = (
                dict(row.navigation_json)
                if row is not None and row.navigation_json
                else NavigationPreferences().model_dump(mode="json")
            )

        now = utc_now()
        if row is None:
            row = UserPreference(
                user_id=user_id,
                theory_seen_tools_json=merged_seen,
                navigation_json=next_nav_dump,
                navigation_revision=next_rev,
                updated_at=now,
            )
            session.add(row)
        else:
            row.theory_seen_tools_json = merged_seen
            if payload.navigation is not None:
                row.navigation_json = next_nav_dump
                row.navigation_revision = next_rev
            row.updated_at = now
        await session.flush()

        return UserPreferencesOut(
            theory_seen_tools=merged_seen,
            navigation=next_nav,
            navigation_revision=next_rev,
            updated_at=row.updated_at,
        )
