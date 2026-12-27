"""Учебные данные для заполненного примера проекта."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.artifact import ARTIFACT_SCHEMA_MAP, ArtifactModule, compute_artifact_status
from app.storage.models import (
    Artifact,
    ArtifactVersion,
    BacklogItem,
    Project,
    Sprint,
    SprintItem,
    utc_now,
)


def demo_artifacts() -> dict[ArtifactModule, dict[str, Any]]:
    """Данные вымышлены и показывают связь исследования, цели и задач."""
    return {
        "ikr": {
            "level_1_self_service": (
                "Человек видит регулярные списания и проверяет подписки за пять минут."
            ),
            "level_2_no_system": "Расходы не теряются среди других операций.",
            "level_3_no_need": "Забытых списаний нет.",
        },
        "research_plan": {
            "goals": ["Понять, как студенты находят забытые подписки"],
            "research_questions": ["Как часто проверяют выписку?"],
            "target_audience": "Студенты с несколькими платными подписками",
            "hypotheses": [
                {
                    "statement": "Студентам сложно заметить мелкие регулярные списания",
                    "verification_method": "Пять интервью",
                    "success_criterion": "Трое из пяти описывают проблему",
                    "status": "unverified",
                }
            ],
            "action_plan": [
                {
                    "action": "Провести интервью",
                    "deadline": "Неделя 1",
                    "owner": "Исследователь",
                    "status": "plan",
                }
            ],
            "expected_results": "Понять привычки проверки расходов.",
        },
        "research_analysis": {
            "summary": "Учебный пример. Перед выводами нужны интервью.",
            "findings": [
                {
                    "id": "f1",
                    "text": "В примере студент вручную просматривает выписку.",
                    "cited_source_ids": ["M01"],
                }
            ],
            "next_actions": ["Провести ещё интервью и проверить гипотезу."],
        },
        "smarter": {
            "specific": "Проверить удобство поиска подписок среди студентов",
            "measurable": "Не менее 3 из 5 участников находят списания",
            "achievable": "Проверить на прототипе",
            "relevant": "Проблема связана с учётом расходов",
            "time_bound": "За две недели",
            "evaluate": "Подсчитать успешно выполненные сценарии",
            "reevaluate": "Уточнить решение после интервью",
        },
        "canvas": {
            key: [{"id": key, "text": value}]
            for key, value in {
                "problem": "Забытые подписки",
                "solution": "Поиск регулярных списаний в выписке",
                "key_metrics": "Доля успешных проверок",
                "uvp": "Понятный список подписок за пять минут",
                "unfair_advantage": "Проверяется в исследовании",
                "channels": "Студенческие сообщества",
                "customer_segments": "Студенты",
                "cost_structure": "Разработка и поддержка",
                "revenue_streams": "Гипотеза подписки",
            }.items()
        },
        "story_map": {
            "roles": [
                {
                    "id": "role-1",
                    "name": "Студент",
                    "goals": [
                        {
                            "id": "goal-1",
                            "title": "Проверить подписки",
                            "tasks": [
                                {
                                    "id": "story-1",
                                    "title": "Загрузить выписку",
                                    "short_description": "Добавить CSV",
                                    "description": "Выбрать файл банковской выписки",
                                    "expected_result": "Показан список регулярных списаний",
                                }
                            ],
                        }
                    ],
                }
            ]
        },
    }


async def fill_demo(session: AsyncSession, project: Project, user_id: str) -> None:
    """Заполняет только создаваемый учебный проект."""
    now = utc_now()
    for module, raw in demo_artifacts().items():
        data = ARTIFACT_SCHEMA_MAP[module].model_validate(raw).model_dump()
        artifact = Artifact(
            project_id=project.id,
            module_type=module,
            status=compute_artifact_status(module, data),
            current_version=1,
            data_json=data,
            updated_at=now,
        )
        session.add(artifact)
        await session.flush()
        session.add(
            ArtifactVersion(
                artifact_id=artifact.id,
                version_number=1,
                data_json=data,
                source="manual",
                rationale="Учебный пример",
                created_by=user_id,
                created_at=now,
            )
        )
    task = BacklogItem(
        project_id=project.id,
        title="Провести пять интервью",
        item_type="task",
        priority="high",
        status="todo",
        epic="Исследование",
        executor="human",
        acceptance_criteria_json=["Проведены пять интервью", "Сохранены заметки"],
        position=0,
        version=1,
        created_at=now,
        updated_at=now,
    )
    session.add(task)
    sprint = Sprint(
        project_id=project.id,
        number=1,
        title="Первое исследование",
        status="draft",
        goal="Проверить проблему студентов",
    )
    session.add(sprint)
    await session.flush()
    session.add(SprintItem(sprint_id=sprint.id, backlog_item_id=task.id, position=0))
    project.backlog_version = 1
