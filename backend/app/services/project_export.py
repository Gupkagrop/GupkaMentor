"""Серверный экспорт проекта в форматах Markdown, JSON и ZIP (0 пользовательских секретов)."""

from __future__ import annotations

import io
import json
import re
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pii import redact_pii
from app.schemas.sprint import SprintOut
from app.services.membership import get_accessible_project
from app.services.sprint import build_sprint_out
from app.storage.models import (
    Artifact,
    BacklogItem,
    Material,
    Project,
    ProjectMemory,
    Sprint,
    SprintItem,
    TeamReview,
)

__all__ = [
    "ExportFormat",
    "ProjectExportBundle",
    "build_export_filename",
    "build_project_json_payload",
    "build_project_zip_bytes",
    "load_project_export_bundle",
    "render_project_agent_spec",
    "render_project_markdown",
]

ExportFormat = Literal["markdown", "json", "zip", "agent_spec"]

_ARTIFACT_ORDER = ("ikr", "research_plan", "research_analysis", "smarter", "canvas", "story_map")
_ARTIFACT_LABELS: dict[str, str] = {
    "ikr": "ИКР (Идеальный конечный результат)",
    "research_plan": "План исследования",
    "research_analysis": "Анализ исследований",
    "smarter": "Цель SMARTER",
    "canvas": "Lean Canvas",
    "story_map": "User Story Map",
}
_MEMORY_LABELS: dict[str, str] = {
    "decision": "Решение",
    "constraint": "Ограничение",
    "fact": "Факт",
    "preference": "Предпочтение",
    "summary": "Сводка",
}
_ASCII_SLUG_RE = re.compile(r"[^a-z0-9-]+")
_DETERMINISTIC_ZIP_DT = (2026, 1, 1, 0, 0, 0)


@dataclass(frozen=True, slots=True)
class ProjectExportBundle:
    """Агрегированный обезличенный снимок проекта для экспорта (без email/хешей/ключей)."""

    project: Project
    artifacts: list[Artifact]
    materials: list[Material]
    backlog_items: list[BacklogItem]
    sprints: list[Sprint]
    sprint_items: list[SprintItem]
    team_reviews: list[TeamReview]
    memory_entries: list[ProjectMemory]
    exported_at: datetime


def _safe_http_url(raw: str | None) -> str | None:
    """Возвращает URL только со схемой http/https (защита от javascript:/data: в Markdown)."""
    if not raw or not isinstance(raw, str):
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    try:
        parsed = urlsplit(cleaned)
    except ValueError:
        return None
    if parsed.scheme.lower() in {"http", "https"} and parsed.hostname:
        return cleaned
    return None


def _escape_md_cell(value: Any) -> str:
    """Экранирует символы таблицы Markdown и нейтрализует сырые HTML-теги."""
    cleaned = redact_pii(" ".join(str(value or "").split()))
    return cleaned.replace("<", "&lt;").replace(">", "&gt;").replace("|", "\\|")


def _escape_md_text(value: Any) -> str:
    """Маскирует PII и экранирует HTML-теги в пользовательском тексте для Markdown-экспорта."""
    return redact_pii(str(value or "")).replace("<", "&lt;").replace(">", "&gt;")


def _redact_json_value(value: Any) -> Any:
    """Рекурсивно маскирует возможные PII (email/телефоны) в строках JSON-экспорта."""
    if isinstance(value, str):
        return redact_pii(value)
    if isinstance(value, list):
        return [_redact_json_value(item) for item in value]
    if isinstance(value, dict):
        return {k: _redact_json_value(v) for k, v in value.items()}
    return value


def _render_value_markdown(value: Any, *, indent: int = 0) -> str:
    """Рекурсивно форматирует JSON-структуру артефакта в читаемый Markdown."""
    prefix = "  " * indent
    if value is None:
        return ""
    if isinstance(value, str):
        return _escape_md_text(value.strip())
    if isinstance(value, (int, float, bool)):
        return str(value)
    if isinstance(value, list):
        lines: list[str] = []
        for item in value:
            if isinstance(item, dict):
                text = str(item.get("text") or item.get("title") or "").strip()
                if text:
                    lines.append(f"{prefix}- {_escape_md_text(text)}")
                else:
                    compact = json.dumps(_redact_json_value(item), ensure_ascii=False)
                    lines.append(f"{prefix}- `{_escape_md_text(compact)}`")
            else:
                rendered = _render_value_markdown(item, indent=indent + 1)
                if rendered:
                    lines.append(f"{prefix}- {rendered}")
        return "\n".join(lines)
    if isinstance(value, dict):
        lines = []
        for k, v in value.items():
            rendered = _render_value_markdown(v, indent=indent + 1)
            if not rendered:
                continue
            if "\n" in rendered:
                lines.append(f"{prefix}- **{k}:**\n{rendered}")
            else:
                lines.append(f"{prefix}- **{k}:** {rendered}")
        return "\n".join(lines)
    return str(value)


def _render_artifact_markdown(artifact: Artifact) -> str:
    """Рендерит один сохранённый артефакт проекта в секцию Markdown."""
    title = _ARTIFACT_LABELS.get(artifact.module_type, artifact.module_type)
    lines = [f"## {title} (v{artifact.current_version})", ""]
    body = _render_value_markdown(artifact.data_json)
    lines.append(body if body else "_Раздел не заполнен._")
    return "\n".join(lines)


def _render_material_markdown(material: Material) -> str:
    """Рендерит один материал проекта в Markdown."""
    lines = [
        f"### {material.code} — {_escape_md_text(material.title)}",
        "",
        f"- **Тип:** `{material.kind}`",
        f"- **Статус:** `{material.status}`",
    ]
    if material.conducted_at is not None:
        lines.append(f"- **Дата проведения:** {material.conducted_at.date().isoformat()}")
    safe_content = _escape_md_text(material.content.strip())
    lines.extend(["", safe_content or "_Содержимое отсутствует._"])
    return "\n".join(lines)


def build_export_filename(project: Project, export_format: ExportFormat) -> str:
    """Формирует безопасное ASCII-имя файла для заголовка Content-Disposition."""
    ascii_title = _ASCII_SLUG_RE.sub("-", project.title.lower()).strip("-")[:40]
    slug = ascii_title or f"project-{project.id[:8]}"
    if export_format == "agent_spec":
        return f"{slug}-agent-spec.md"
    ext = {"markdown": "md", "json": "json", "zip": "zip"}[export_format]
    return f"gupkamentor-{slug}.{ext}"


async def load_project_export_bundle(
    session: AsyncSession,
    project_id: str,
    owner_id: str,
) -> ProjectExportBundle:
    """Загружает полный обезличенный срез данных проекта (после проверки membership)."""
    project, _member = await get_accessible_project(session, project_id, owner_id)

    artifacts = list(
        (
            await session.scalars(
                select(Artifact)
                .where(Artifact.project_id == project_id, Artifact.current_version > 0)
                .order_by(Artifact.module_type)
            )
        ).all()
    )
    order_index = {name: idx for idx, name in enumerate(_ARTIFACT_ORDER)}
    artifacts.sort(key=lambda a: order_index.get(a.module_type, 999))

    materials = list(
        (
            await session.scalars(
                select(Material)
                .where(Material.project_id == project_id)
                .order_by(Material.created_at, Material.id)
            )
        ).all()
    )
    backlog_items = list(
        (
            await session.scalars(
                select(BacklogItem)
                .where(BacklogItem.project_id == project_id)
                .order_by(BacklogItem.created_at, BacklogItem.id)
            )
        ).all()
    )
    sprints = list(
        (
            await session.scalars(
                select(Sprint)
                .where(Sprint.project_id == project_id)
                .order_by(Sprint.created_at, Sprint.id)
            )
        ).all()
    )
    sprint_ids = [s.id for s in sprints]
    sprint_items = (
        list(
            (
                await session.scalars(
                    select(SprintItem).where(SprintItem.sprint_id.in_(sprint_ids))
                )
            ).all()
        )
        if sprint_ids
        else []
    )
    team_reviews = list(
        (
            await session.scalars(
                select(TeamReview)
                .where(TeamReview.project_id == project_id)
                .order_by(TeamReview.review_date, TeamReview.created_at)
            )
        ).all()
    )
    memory_entries = list(
        (
            await session.scalars(
                select(ProjectMemory)
                .where(ProjectMemory.project_id == project_id)
                .order_by(ProjectMemory.updated_at.desc(), ProjectMemory.id.desc())
            )
        ).all()
    )

    return ProjectExportBundle(
        project=project,
        artifacts=artifacts,
        materials=materials,
        backlog_items=backlog_items,
        sprints=sprints,
        sprint_items=sprint_items,
        team_reviews=team_reviews,
        memory_entries=memory_entries,
        exported_at=datetime.now(UTC),
    )


def _sprint_plans(bundle: ProjectExportBundle) -> list[tuple[SprintOut, list[BacklogItem]]]:
    tasks = {item.id: item for item in bundle.backlog_items}
    grouped: dict[str, list[BacklogItem]] = {}
    for link in sorted(bundle.sprint_items, key=lambda row: row.position):
        if link.backlog_item_id in tasks:
            grouped.setdefault(link.sprint_id, []).append(tasks[link.backlog_item_id])
    plans = []
    for sprint in bundle.sprints:
        items = grouped.get(sprint.id, [])
        plans.append((build_sprint_out(sprint, items), items))
    return plans


def _sprint_markdown(sprint: SprintOut, items: list[BacklogItem]) -> list[str]:
    summary = sprint.capacity_summary
    unit = "ч" if sprint.capacity_unit == "hours" else "SP"
    lines = [
        f"- Доступность: {summary.raw_member_hours:g} ч"
        f" · Резерв: {summary.reserve_hours:g} ч · Доступно: {summary.available_hours:g} ч",
        f"- Лимит: {summary.capacity_limit:g} {unit}"
        f" · Запланировано: {summary.planned_total:g} {unit}",
    ]
    for index, member in enumerate(sprint.team_availability.members, 1):
        lines.append(f"- Участник {index}: {member.hours:g} ч")
    for item in items:
        estimate = item.estimate_hours if sprint.capacity_unit == "hours" else item.story_points
        value = f"{estimate:g} {unit}" if estimate is not None else "без оценки"
        lines.append(f"- {_escape_md_cell(item.title)} — {value}")
    return lines


def build_project_json_payload(bundle: ProjectExportBundle) -> dict[str, Any]:
    """Формирует структурированный JSON-снимок проекта без персональных данных пользователей."""
    plans = _sprint_plans(bundle)
    return {
        "schema_version": "1.0",
        "exported_at": bundle.exported_at.isoformat(),
        "project": {
            "id": bundle.project.id,
            "title": redact_pii(bundle.project.title),
            "description": redact_pii(bundle.project.description),
            "onboarding": _redact_json_value(bundle.project.onboarding_json),
            "onboarding_completed": bundle.project.onboarding_completed,
            "backlog_version": bundle.project.backlog_version,
            "created_at": bundle.project.created_at.isoformat(),
            "updated_at": bundle.project.updated_at.isoformat(),
        },
        "artifacts": [
            {
                "module_type": a.module_type,
                "version": a.current_version,
                "data": _redact_json_value(a.data_json),
                "updated_at": a.updated_at.isoformat(),
            }
            for a in bundle.artifacts
        ],
        "materials": [
            {
                "id": m.id,
                "code": m.code,
                "title": redact_pii(m.title),
                "kind": m.kind,
                "status": m.status,
                "conducted_at": m.conducted_at.isoformat() if m.conducted_at else None,
                "plan_action_ref": redact_pii(m.plan_action_ref) if m.plan_action_ref else None,
                "content": redact_pii(m.content),
                "created_at": m.created_at.isoformat(),
                "updated_at": m.updated_at.isoformat(),
            }
            for m in bundle.materials
        ],
        "backlog": [
            {
                "id": b.id,
                "title": b.title,
                "item_type": b.item_type,
                "priority": b.priority,
                "status": b.status,
                "epic": b.epic,
                "executor": b.executor,
                "executor_reason": b.executor_reason,
                "estimate_hours": b.estimate_hours,
                "story_points": b.story_points,
                "result_url": _safe_http_url(b.result_url),
                "version": b.version,
                "started_at": b.started_at.isoformat() if b.started_at else None,
                "completed_at": b.completed_at.isoformat() if b.completed_at else None,
            }
            for b in bundle.backlog_items
        ],
        "sprints": [
            {
                "id": s.id,
                "title": s.title,
                "goal": s.goal,
                "status": s.status,
                "start_date": s.start_date,
                "end_date": s.end_date,
                "capacity_unit": s.capacity_unit,
                "capacity_limit": s.capacity_limit,
                "capacity_summary": s.capacity_summary.model_dump(),
                "team_availability": {
                    "reserve_hours": s.team_availability.reserve_hours,
                    "members": [
                        {"label": f"Участник {i}", "hours": m.hours}
                        for i, m in enumerate(s.team_availability.members, 1)
                    ],
                },
                "backlog_item_ids": [item.id for item in items],
                "items": [
                    {
                        "id": item.id,
                        "title": item.title,
                        "estimate_hours": item.estimate_hours,
                        "story_points": item.story_points,
                    }
                    for item in items
                ],
                "implementation_plan": [
                    step.model_dump(mode="json", exclude={"assignee_user_id"})
                    for step in s.implementation_plan
                ],
                "definition_of_done": s.definition_of_done,
                "version": s.version,
            }
            for s, items in plans
        ],
        "team_reviews": [
            {
                "id": r.id,
                "sprint_id": r.sprint_id,
                "kind": r.kind,
                "review_date": r.review_date,
                "data": _redact_json_value(r.data_json),
                "version": r.version,
            }
            for r in bundle.team_reviews
        ],
        "project_memory": [
            {
                "id": mem.id,
                "kind": mem.kind,
                "content": redact_pii(mem.content),
                "source_mode": mem.source_mode,
                "updated_at": mem.updated_at.isoformat(),
            }
            for mem in bundle.memory_entries
        ],
    }


def render_project_markdown(bundle: ProjectExportBundle) -> str:
    """Рендерит полное Markdown-досье проекта GupkaMentor."""
    parts: list[str] = [
        f"# {_escape_md_text(bundle.project.title)}",
        "",
        f"> Экспортировано из GupkaMentor ({bundle.exported_at.date().isoformat()}).",
        "",
    ]
    if bundle.project.description.strip():
        parts.extend([_escape_md_text(bundle.project.description.strip()), ""])

    if bundle.memory_entries:
        parts.extend(["## Долговременная память проекта", ""])
        for mem in bundle.memory_entries:
            label = _MEMORY_LABELS.get(mem.kind, mem.kind)
            mode_suffix = f" (`{mem.source_mode}`)" if mem.source_mode else ""
            parts.append(f"- **{label}**{mode_suffix}: {_escape_md_text(mem.content.strip())}")
        parts.append("")

    for artifact in bundle.artifacts:
        parts.extend([_render_artifact_markdown(artifact), ""])

    if bundle.materials:
        parts.extend(["## Материалы исследования", ""])
        for mat in bundle.materials:
            parts.extend([_render_material_markdown(mat), ""])

    if bundle.backlog_items:
        parts.extend(
            [
                "## Бэклог",
                "",
                "| Задача | Тип | Приоритет | Статус | Исполнитель | Результат |",
                "| --- | --- | --- | --- | --- | --- |",
            ]
        )
        for item in bundle.backlog_items:
            safe_url = _safe_http_url(item.result_url)
            res_cell = f"[{safe_url}]({safe_url})" if safe_url else "—"
            parts.append(
                f"| {_escape_md_cell(item.title)} | `{item.item_type}` | `{item.priority}` "
                f"| `{item.status}` | `{item.executor}` | {res_cell} |"
            )
        parts.append("")

    if bundle.sprints:
        parts.extend(["## Спринты", ""])
        for sprint, items in _sprint_plans(bundle):
            parts.append(f"### {sprint.title} (`{sprint.status}`)")
            if sprint.goal.strip():
                parts.append(f"- **Цель:** {sprint.goal.strip()}")
            if sprint.start_date or sprint.end_date:
                parts.append(f"- **Период:** {sprint.start_date or '—'} — {sprint.end_date or '—'}")
            parts.extend(_sprint_markdown(sprint, items))
            parts.append("")

    if bundle.team_reviews:
        parts.extend(["## Встречи команды", ""])
        for review in bundle.team_reviews:
            parts.append(f"### {review.kind.upper()} — {review.review_date}")
            body = _render_value_markdown(review.data_json)
            if body:
                parts.append(body)
            parts.append("")

    return "\n".join(parts).strip() + "\n"


def render_project_agent_spec(bundle: ProjectExportBundle) -> str:
    """Рендерит компактную спецификацию проекта SPEC.md для передачи ИИ-агенту."""
    parts: list[str] = [
        f"# Agent Spec — {_escape_md_text(bundle.project.title)}",
        "",
        f"> Сформировано из GupkaMentor ({bundle.exported_at.date().isoformat()}). "
        "Персональные данные замаскированы.",
        "",
        "## Контекст проекта",
        "",
    ]
    if bundle.project.description.strip():
        parts.extend([_escape_md_text(bundle.project.description.strip()), ""])

    onboarding = (
        bundle.project.onboarding_json if isinstance(bundle.project.onboarding_json, dict) else {}
    )
    onboarding_labels = (
        ("idea_summary", "Идея"),
        ("team_info", "Команда"),
        ("experience_level", "Опыт"),
    )
    for key, label in onboarding_labels:
        raw_val = str(onboarding.get(key) or "").strip()
        if raw_val:
            parts.append(f"- **{label}:** {_escape_md_text(raw_val)}")
    parts.append("")

    allowed_memory_kinds = {"decision", "constraint", "fact", "preference"}
    memory_lines = [
        mem for mem in bundle.memory_entries if mem.kind in allowed_memory_kinds and mem.content
    ]
    if memory_lines:
        parts.extend(["## Принятые решения и ограничения", ""])
        for mem in memory_lines:
            label = _MEMORY_LABELS.get(mem.kind, mem.kind)
            parts.append(f"- **{label}:** {_escape_md_text(mem.content.strip())}")
        parts.append("")

    spec_artifact_order = ("ikr", "smarter", "canvas", "story_map")
    artifacts_by_module = {a.module_type: a for a in bundle.artifacts}
    for module_name in spec_artifact_order:
        artifact = artifacts_by_module.get(module_name)
        if artifact is not None:
            parts.extend([_render_artifact_markdown(artifact), ""])

    parts.extend(["## Задачи и критерии приёмки", ""])
    if not bundle.backlog_items:
        parts.append("_Бэклог пока пуст._")
    else:
        for item in bundle.backlog_items:
            parts.append(
                f"### {_escape_md_text(item.title)} "
                f"(`{item.item_type}` · `{item.priority}` · `{item.status}` · `{item.executor}`)"
            )
            if item.epic.strip():
                parts.append(f"- **Эпик:** {_escape_md_text(item.epic.strip())}")
            if item.executor_reason.strip():
                parts.append(f"- **Контекст исполнителя:** {_escape_md_text(item.executor_reason)}")
            criteria = [
                str(c).strip() for c in (item.acceptance_criteria_json or []) if str(c).strip()
            ]
            if criteria:
                parts.append("- **Критерии приёмки:**")
                for criterion in criteria:
                    parts.append(f"  - {_escape_md_text(criterion)}")
            safe_url = _safe_http_url(item.result_url)
            if safe_url:
                parts.append(f"- **Ссылка на результат:** [{safe_url}]({safe_url})")
            parts.append("")

    return "\n".join(parts).strip() + "\n"


def _write_zip_text(zf: zipfile.ZipFile, arcname: str, text: str) -> None:
    """Записывает текстовый файл в ZIP с фиксированной датой для детерминированности."""
    info = zipfile.ZipInfo(filename=arcname, date_time=_DETERMINISTIC_ZIP_DT)
    info.compress_type = zipfile.ZIP_DEFLATED
    zf.writestr(info, text.encode("utf-8"))


def build_project_zip_bytes(bundle: ProjectExportBundle) -> bytes:
    """Собирает детерминированный ZIP-архив (README.md, project.json, artifacts/, materials/)."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        _write_zip_text(zf, "README.md", render_project_markdown(bundle))
        _write_zip_text(
            zf,
            "project.json",
            json.dumps(build_project_json_payload(bundle), ensure_ascii=False, indent=2) + "\n",
        )
        for artifact in bundle.artifacts:
            safe_mod = _ASCII_SLUG_RE.sub("-", artifact.module_type.lower()).strip("-") or "module"
            _write_zip_text(
                zf,
                f"artifacts/{safe_mod}.md",
                _render_artifact_markdown(artifact) + "\n",
            )
        for mat in bundle.materials:
            safe_code = _ASCII_SLUG_RE.sub("-", mat.code.lower()).strip("-") or mat.id[:8]
            _write_zip_text(
                zf,
                f"materials/{safe_code}.md",
                _render_material_markdown(mat) + "\n",
            )
    return buffer.getvalue()
