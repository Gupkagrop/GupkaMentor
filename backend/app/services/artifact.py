"""Сервис чтения и версионированного сохранения проектных артефактов."""

import copy
from collections.abc import Iterable
from typing import Any, Literal, get_args

from sqlalchemy import select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import AppError
from app.schemas.artifact import (
    ArtifactModule,
    ArtifactOut,
    ArtifactPutRequest,
    ArtifactVersionDetail,
    ArtifactVersionInfo,
    ProjectVersionEntry,
    ProjectVersionPage,
    compute_artifact_status,
    validate_artifact_data,
)
from app.schemas.project import ArtifactSnapshot, compute_needs_review_map
from app.services.membership import (
    ensure_project_not_archived,
    get_accessible_project,
    require_active_project,
)
from app.services.notifications import emit_project_notification
from app.services.timeline import record_project_event
from app.storage.database import begin_immediate
from app.storage.models import AiDraft, Artifact, ArtifactVersion, Message, User, utc_now


async def load_project_needs_review_map(
    session: AsyncSession,
    project_id: str,
) -> dict[str, bool]:
    """Возвращает текущую карту needs_review для всех артефактов проекта."""
    artifacts = (
        await session.scalars(select(Artifact).where(Artifact.project_id == project_id))
    ).all()
    return _needs_review(artifacts)


def _needs_review(artifacts: Iterable[Artifact]) -> dict[str, bool]:
    snapshots = [
        ArtifactSnapshot(
            module_type=item.module_type,
            status=item.status,
            version=item.current_version,
            updated_at=item.updated_at,
        )
        for item in artifacts
    ]
    return compute_needs_review_map(snapshots)


async def emit_newly_flagged_reviews(
    session: AsyncSession,
    *,
    project_id: str,
    actor_user_id: str,
    before_map: dict[str, bool],
    after_map: dict[str, bool],
) -> None:
    """Отправляет уведомление для модулей, впервые перешедших в needs_review."""
    for mod_key, flagged in after_map.items():
        if flagged and not before_map.get(mod_key, False):
            await emit_project_notification(
                session,
                project_id=project_id,
                event_type="needs_review",
                title=f"Требуется пересмотр модуля «{mod_key}»",
                body="Изменился связанный более ранний артефакт проекта",
                target_path=f"/projects/{project_id}?tool={mod_key}",
                actor_user_id=actor_user_id,
                dedup_key=f"needs_review:{project_id}:{mod_key}",
            )


async def _compute_module_needs_review(
    session: AsyncSession,
    project_id: str,
    module: ArtifactModule,
) -> bool:
    """Вычисляет серверный флаг needs_review для модуля по снимкам артефактов проекта."""
    return bool((await load_project_needs_review_map(session, project_id)).get(module, False))


async def get_artifact(
    session: AsyncSession,
    project_id: str,
    owner_id: str,
    module: ArtifactModule,
) -> ArtifactOut:
    """Возвращает текущий артефакт модуля или пустой снимок версии 0."""
    await get_accessible_project(session, project_id, owner_id)
    artifacts = await _project_artifacts(session, project_id)
    return _artifact_out(module, artifacts.get(module), _needs_review(artifacts.values()))


async def _project_artifacts(session: AsyncSession, project_id: str) -> dict[str, Artifact]:
    rows = await session.scalars(select(Artifact).where(Artifact.project_id == project_id))
    return {item.module_type: item for item in rows}


async def list_project_artifacts(
    session: AsyncSession, project_id: str, user_id: str
) -> dict[ArtifactModule, ArtifactOut]:
    """Возвращает шесть артефактов и общую карту пересмотра за одно чтение."""
    await get_accessible_project(session, project_id, user_id)
    artifacts = await _project_artifacts(session, project_id)
    review = _needs_review(artifacts.values())
    return {
        module: _artifact_out(module, artifacts.get(module), review)
        for module in get_args(ArtifactModule)
    }


def _artifact_out(
    module: ArtifactModule, artifact: Artifact | None, review: dict[str, bool]
) -> ArtifactOut:
    if artifact is None:
        return ArtifactOut(
            id=None,
            module_type=module,
            status="not_started",
            version=0,
            data={},
            needs_review=False,
        )
    return ArtifactOut(
        id=artifact.id,
        module_type=module,
        status=artifact.status,
        version=artifact.current_version,
        data=copy.deepcopy(artifact.data_json),
        needs_review=review.get(module, False),
    )


async def persist_artifact_version(
    session: AsyncSession,
    *,
    project_id: str,
    module: ArtifactModule,
    artifact: Artifact | None,
    current_version: int,
    candidate_data: dict[str, Any],
    source: Literal["manual", "ai_draft", "restore"],
    created_by: str,
    draft_id: str | None = None,
    rationale: str | None = None,
) -> tuple[Artifact, dict[str, Any]]:
    """Валидирует данные артефакта, обновляет текущую версию и пишет снимок в историю."""
    validated_data = validate_artifact_data(module, candidate_data)
    new_status = compute_artifact_status(module, validated_data)
    new_version = current_version + 1

    if artifact is None:
        artifact = Artifact(
            project_id=project_id,
            module_type=module,
            status=new_status,
            current_version=new_version,
            data_json=validated_data,
        )
        session.add(artifact)
        await session.flush()
    else:
        artifact.status = new_status
        artifact.current_version = new_version
        # Присваиваем новый dict, чтобы SQLAlchemy гарантированно отследил изменение JSON.
        artifact.data_json = validated_data
        artifact.updated_at = utc_now()

    version_row = ArtifactVersion(
        artifact_id=artifact.id,
        version_number=new_version,
        data_json=copy.deepcopy(validated_data),
        source=source,
        rationale=rationale,
        draft_id=draft_id,
        created_by=created_by,
    )
    session.add(version_row)
    record_project_event(
        session,
        project_id=project_id,
        event_type="artifact_version_saved",
        actor_user_id=created_by,
        entity_type="artifact",
        entity_id=artifact.id,
        meta={
            "module_type": module,
            "version_number": new_version,
            "source": source,
        },
    )
    return artifact, validated_data


async def put_artifact(
    session_factory: async_sessionmaker[AsyncSession],
    project_id: str,
    owner_id: str,
    module: ArtifactModule,
    payload: ArtifactPutRequest,
) -> ArtifactOut:
    """Атомарно сохраняет артефакт при совпадении expected_version и пишет снимок версии."""
    async with begin_immediate(session_factory) as session:
        await require_active_project(session, project_id, owner_id)
        stmt = select(Artifact).where(
            Artifact.project_id == project_id,
            Artifact.module_type == module,
        )
        artifact = await session.scalar(stmt)
        current_version = artifact.current_version if artifact is not None else 0

        if payload.expected_version != current_version:
            raise AppError(
                code="ARTIFACT_VERSION_CONFLICT",
                message="Версия артефакта устарела, обновите данные перед сохранением",
                status_code=409,
                details={
                    "expected_version": payload.expected_version,
                    "current_version": current_version,
                },
            )

        before_review_map = await load_project_needs_review_map(session, project_id)
        artifact, validated_data = await persist_artifact_version(
            session,
            project_id=project_id,
            module=module,
            artifact=artifact,
            current_version=current_version,
            candidate_data=payload.data,
            source="manual",
            created_by=owner_id,
            draft_id=None,
        )

        await session.flush()
        after_review_map = await load_project_needs_review_map(session, project_id)
        await emit_newly_flagged_reviews(
            session,
            project_id=project_id,
            actor_user_id=owner_id,
            before_map=before_review_map,
            after_map=after_review_map,
        )
        needs_review = bool(after_review_map.get(module, False))
        return ArtifactOut(
            id=artifact.id,
            module_type=module,
            status=artifact.status,
            version=artifact.current_version,
            data=validated_data,
            needs_review=needs_review,
        )


def clean_optional_text(value: Any) -> str | None:
    """Обрезает строковое значение и возвращает None для пустых или нестроковых входов."""
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned or None


def extract_cited_source_ids(draft_cited: Any, message_meta: Any) -> list[str]:
    """Собирает уникальные коды источников материала из applied-черновика и meta сообщения."""
    candidates: list[Any] = []
    if isinstance(draft_cited, list):
        candidates.extend(draft_cited)
    if isinstance(message_meta, dict):
        meta_cited = message_meta.get("cited_source_ids")
        if isinstance(meta_cited, list):
            candidates.extend(meta_cited)
    result: list[str] = []
    seen: set[str] = set()
    for raw in candidates:
        if not isinstance(raw, str):
            continue
        code = raw.strip()
        if code and code not in seen:
            seen.add(code)
            result.append(code)
    return result


_clean_optional_text = clean_optional_text
_extract_cited_source_ids = extract_cited_source_ids


def _version_info(
    row: ArtifactVersion,
    author_user_id: str | None,
    author_name: str | None,
    draft_summary: str | None = None,
    draft_cited: Any = None,
    message_meta: Any = None,
) -> ArtifactVersionInfo:
    return ArtifactVersionInfo(
        version=row.version_number,
        author_user_id=author_user_id,
        author_name=clean_optional_text(author_name),
        source=row.source,
        created_at=row.created_at,
        rationale=clean_optional_text(row.rationale),
        summary=clean_optional_text(draft_summary),
        cited_source_ids=extract_cited_source_ids(draft_cited, message_meta),
    )


async def list_versions(
    session: AsyncSession, project_id: str, user_id: str, module: ArtifactModule, before: int | None
) -> list[ArtifactVersionInfo]:
    await get_accessible_project(session, project_id, user_id)
    query = (
        select(
            ArtifactVersion,
            User.id,
            User.name,
            AiDraft.summary,
            AiDraft.cited_source_ids_json,
            Message.meta_json,
        )
        .join(Artifact, Artifact.id == ArtifactVersion.artifact_id)
        .outerjoin(User, User.id == ArtifactVersion.created_by)
        .outerjoin(
            AiDraft,
            (AiDraft.id == ArtifactVersion.draft_id)
            & (AiDraft.project_id == Artifact.project_id)
            & (AiDraft.status == "applied"),
        )
        .outerjoin(
            Message,
            (Message.id == AiDraft.message_id) & (Message.dialog_id == AiDraft.dialog_id),
        )
        .where(Artifact.project_id == project_id, Artifact.module_type == module)
        .order_by(ArtifactVersion.version_number.desc())
        .limit(25)
    )
    if before is not None:
        query = query.where(ArtifactVersion.version_number < before)
    return [
        _version_info(row, uid, name, summary, draft_cited, message_meta)
        for row, uid, name, summary, draft_cited, message_meta in (
            await session.execute(query)
        ).all()
    ]


async def list_project_versions(
    session: AsyncSession, project_id: str, user_id: str, before: str | None, limit: int
) -> ProjectVersionPage:
    """Читает страницу истории всех артефактов без загрузки снимков документов."""
    await get_accessible_project(session, project_id, user_id)
    base = (
        select(ArtifactVersion.created_at, ArtifactVersion.id)
        .join(Artifact, Artifact.id == ArtifactVersion.artifact_id)
        .where(Artifact.project_id == project_id)
    )
    if before:
        anchor = (await session.execute(base.where(ArtifactVersion.id == before))).one_or_none()
        if anchor is None:
            raise AppError("ARTIFACT_VERSION_NOT_FOUND", "Версия артефакта не найдена", 404)
        base = base.where(tuple_(ArtifactVersion.created_at, ArtifactVersion.id) < tuple_(*anchor))
    query = (
        base.add_columns(
            Artifact.module_type, ArtifactVersion.version_number, User.name, AiDraft.summary
        )
        .outerjoin(User, User.id == ArtifactVersion.created_by)
        .outerjoin(
            AiDraft,
            (AiDraft.id == ArtifactVersion.draft_id)
            & (AiDraft.project_id == project_id)
            & (AiDraft.status == "applied"),
        )
        .order_by(ArtifactVersion.created_at.desc(), ArtifactVersion.id.desc())
        .limit(limit + 1)
    )
    rows = (await session.execute(query)).all()
    return ProjectVersionPage(
        items=[
            ProjectVersionEntry(
                module=module,
                version=version,
                created_at=created,
                author_name=author,
                summary=summary,
            )
            for created, _, module, version, author, summary in rows[:limit]
        ],
        next_cursor=rows[limit - 1][1] if len(rows) > limit else None,
    )


async def _load_version(
    session: AsyncSession,
    project_id: str,
    user_id: str,
    module: ArtifactModule,
    version: int,
    *,
    for_write: bool = False,
) -> tuple[Artifact, ArtifactVersion, ArtifactVersionInfo]:
    project, _member = await get_accessible_project(session, project_id, user_id)
    if for_write:
        ensure_project_not_archived(project)
    found = (
        await session.execute(
            select(
                Artifact,
                ArtifactVersion,
                User.id,
                User.name,
                AiDraft.summary,
                AiDraft.cited_source_ids_json,
                Message.meta_json,
            )
            .join(ArtifactVersion, ArtifactVersion.artifact_id == Artifact.id)
            .outerjoin(User, User.id == ArtifactVersion.created_by)
            .outerjoin(
                AiDraft,
                (AiDraft.id == ArtifactVersion.draft_id)
                & (AiDraft.project_id == Artifact.project_id)
                & (AiDraft.status == "applied"),
            )
            .outerjoin(
                Message,
                (Message.id == AiDraft.message_id) & (Message.dialog_id == AiDraft.dialog_id),
            )
            .where(
                Artifact.project_id == project_id,
                Artifact.module_type == module,
                ArtifactVersion.version_number == version,
            )
        )
    ).one_or_none()
    if found is None:
        raise AppError("NOT_FOUND", "Версия артефакта не найдена", 404)
    artifact, row, uid, name, summary, draft_cited, message_meta = found
    return artifact, row, _version_info(row, uid, name, summary, draft_cited, message_meta)


async def get_version(
    session: AsyncSession, project_id: str, user_id: str, module: ArtifactModule, version: int
) -> ArtifactVersionDetail:
    _, row, info = await _load_version(session, project_id, user_id, module, version)
    return ArtifactVersionDetail(**info.model_dump(), data=row.data_json)


async def restore_version(
    factory: async_sessionmaker[AsyncSession],
    project_id: str,
    user_id: str,
    module: ArtifactModule,
    version: int,
    expected_version: int,
) -> ArtifactOut:
    """Восстанавливает версию >= 1 либо возвращает документ к пустому состоянию (version=0)."""
    async with begin_immediate(factory) as session:
        if version == 0:
            await require_active_project(session, project_id, user_id)
            artifact = await session.scalar(
                select(Artifact).where(
                    Artifact.project_id == project_id,
                    Artifact.module_type == module,
                )
            )
            if artifact is None:
                raise AppError("NOT_FOUND", "Версия артефакта не найдена", 404)
            candidate_data: dict[str, Any] = {}
            rationale = "Возврат к пустому документу (версия 0)"
        else:
            artifact, snapshot, _ = await _load_version(
                session, project_id, user_id, module, version, for_write=True
            )
            candidate_data = snapshot.data_json
            rationale = f"Восстановлена версия {version}"
        if expected_version != artifact.current_version:
            raise AppError(
                "ARTIFACT_VERSION_CONFLICT",
                "Артефакт изменился. Обновите историю перед восстановлением.",
                409,
                details={
                    "expected_version": expected_version,
                    "current_version": artifact.current_version,
                },
            )
        before_review_map = await load_project_needs_review_map(session, project_id)
        artifact, data = await persist_artifact_version(
            session,
            project_id=project_id,
            module=module,
            artifact=artifact,
            current_version=expected_version,
            candidate_data=candidate_data,
            source="restore",
            created_by=user_id,
            rationale=rationale,
        )
        await session.flush()
        after_review_map = await load_project_needs_review_map(session, project_id)
        await emit_newly_flagged_reviews(
            session,
            project_id=project_id,
            actor_user_id=user_id,
            before_map=before_review_map,
            after_map=after_review_map,
        )
        needs_review = bool(after_review_map.get(module, False))
        return ArtifactOut(
            id=artifact.id,
            module_type=module,
            status=artifact.status,
            version=artifact.current_version,
            data=data,
            needs_review=needs_review,
        )
