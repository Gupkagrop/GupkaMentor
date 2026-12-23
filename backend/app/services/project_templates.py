"""Стартовые шаблоны проектов для быстрого запуска без вызовов LLM."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final

from app.core.errors import AppError
from app.schemas.project import OnboardingOut, ProjectTemplateOut


@dataclass(frozen=True, slots=True)
class StarterBacklogSeed:
    """Начальная задача бэклога, создаваемая вместе с проектом из шаблона."""

    title: str
    item_type: str
    priority: str
    epic: str
    executor: str
    acceptance_criteria: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ProjectTemplateSpec:
    """Полная серверная спецификация шаблона проекта."""

    id: str
    title: str
    description: str
    onboarding: dict[str, Any]
    ikr_data: dict[str, Any]
    starter_backlog: tuple[StarterBacklogSeed, ...]


_TEMPLATES: Final[tuple[ProjectTemplateSpec, ...]] = (
    ProjectTemplateSpec(
        id="saas_b2b",
        title="B2B SaaS продукт",
        description="Проверка ценности, интервью с ЛПР и первый оплачиваемый пилот.",
        onboarding={
            "idea_summary": "B2B SaaS-сервис для автоматизации повторяющегося рабочего процесса.",
            "needs_idea_help": False,
            "team_info": "Небольшая продуктовая команда (PM, разработка, дизайн).",
            "experience_level": "Средний опыт запуска цифровых продуктов.",
        },
        ikr_data={
            "level_1_self_service": (
                "Клиент сам настраивает рабочий процесс за 10 минут и получает измеримый результат."
            ),
            "level_2_no_system": (
                "Типовые операции выполняются без ручных таблиц и переписок между отделами."
            ),
            "level_3_no_need": "",
            "funnel_levels": [],
        },
        starter_backlog=(
            StarterBacklogSeed(
                title="Провести 5 проблемных интервью с целевыми командами",
                item_type="task",
                priority="critical",
                epic="Discovery",
                executor="human",
                acceptance_criteria=(
                    "Зафиксированы 5 конспектов интервью в материалах проекта",
                    "Выделены повторяющиеся боли и текущий обходной путь",
                ),
            ),
            StarterBacklogSeed(
                title="Собрать кликабельный прототип основного сценария",
                item_type="story",
                priority="high",
                epic="MVP",
                executor="human",
                acceptance_criteria=(
                    "Описан главный пользовательский путь от входа до результата",
                    "Прототип проверен минимум на 3 потенциальных клиентах",
                ),
            ),
            StarterBacklogSeed(
                title="Подготовить спецификацию первого пилотного релиза",
                item_type="task",
                priority="medium",
                epic="Delivery",
                executor="agent",
                acceptance_criteria=("Определены границы MVP и критерии приёмки пилота",),
            ),
        ),
    ),
    ProjectTemplateSpec(
        id="mobile_app",
        title="Мобильное приложение",
        description="Фокус на активации, регулярном сценарии и удержании первой недели.",
        onboarding={
            "idea_summary": "Мобильное приложение для быстрого решения повседневной задачи.",
            "needs_idea_help": False,
            "team_info": "Соло-фаундер или компактная команда 2–4 человека.",
            "experience_level": "Есть понимание целевой аудитории, нужно проверить удержание.",
        },
        ikr_data={
            "level_1_self_service": (
                "Пользователь получает первую пользу за 60 секунд после установки без обучения."
            ),
            "level_2_no_system": (
                "Привычка закрывается одним касанием или автоматически по контексту."
            ),
            "level_3_no_need": "",
            "funnel_levels": [],
        },
        starter_backlog=(
            StarterBacklogSeed(
                title="Описать ключевой сценарий первой сессии (aha-момент)",
                item_type="story",
                priority="critical",
                epic="Activation",
                executor="human",
                acceptance_criteria=(
                    "Сформулирован критерий успешной первой сессии",
                    "Убраны необязательные шаги до первого результата",
                ),
            ),
            StarterBacklogSeed(
                title="Настроить схему продуктовых событий и воронку D1/D7",
                item_type="task",
                priority="high",
                epic="Analytics",
                executor="agent",
                acceptance_criteria=("Определён список базовых событий активации и возврата",),
            ),
        ),
    ),
    ProjectTemplateSpec(
        id="edu_cohort",
        title="Образовательный продукт",
        description="Когортный курс или наставничество с измеримым прогрессом учеников.",
        onboarding={
            "idea_summary": (
                "Практическая программа обучения с проверкой доходимости до результата."
            ),
            "needs_idea_help": False,
            "team_info": "Автор программы и куратор/методолог.",
            "experience_level": "Запуск первой или обновлённой когорты.",
        },
        ikr_data={
            "level_1_self_service": (
                "Ученик проходит модули в своём темпе и сдаёт практический проект без застревания."
            ),
            "level_2_no_system": (
                "Навык закрепляется в реальной рабочей задаче без лишней теории."
            ),
            "level_3_no_need": "",
            "funnel_levels": [],
        },
        starter_backlog=(
            StarterBacklogSeed(
                title="Спроектировать карту результатов и практику по модулям",
                item_type="story",
                priority="critical",
                epic="Curriculum",
                executor="human",
                acceptance_criteria=("У каждого модуля есть измеримый практический артефакт",),
            ),
            StarterBacklogSeed(
                title="Собрать анкету входной диагностики участников",
                item_type="task",
                priority="high",
                epic="Onboarding",
                executor="agent",
                acceptance_criteria=("Вопросы позволяют сегментировать уровень опыта до старта",),
            ),
            StarterBacklogSeed(
                title="Проверить спрос через пробный воркшоп или предзапись",
                item_type="task",
                priority="medium",
                epic="Validation",
                executor="human",
                acceptance_criteria=("Зафиксирована конверсия из заявки в участие",),
            ),
        ),
    ),
    ProjectTemplateSpec(
        id="internal_tool",
        title="Внутренний инструмент",
        description="Сокращение ручных операций и ошибок внутри операционной команды.",
        onboarding={
            "idea_summary": "Внутренний сервис автоматизации для сотрудников компании.",
            "needs_idea_help": False,
            "team_info": "Владелец процесса и команда разработки.",
            "experience_level": "Операционный процесс уже существует вручную.",
        },
        ikr_data={
            "level_1_self_service": (
                "Сотрудники закрывают типовой запрос за 1–2 минуты без эскалаций в поддержку."
            ),
            "level_2_no_system": ("Рутинная обработка и сверка данных выполняются автоматически."),
            "level_3_no_need": "",
            "funnel_levels": [],
        },
        starter_backlog=(
            StarterBacklogSeed(
                title="Замерить базовое время и частоту ручной операции",
                item_type="task",
                priority="critical",
                epic="Baseline",
                executor="human",
                acceptance_criteria=(
                    "Зафиксированы среднее время выполнения и число ошибок за неделю",
                ),
            ),
            StarterBacklogSeed(
                title="Описать минимальную интеграцию с текущими источниками данных",
                item_type="story",
                priority="high",
                epic="Integration",
                executor="agent",
                acceptance_criteria=(
                    "Перечислены входные поля, правила валидации и права доступа",
                ),
            ),
        ),
    ),
)

_TEMPLATES_BY_ID: Final[dict[str, ProjectTemplateSpec]] = {tpl.id: tpl for tpl in _TEMPLATES}
PROJECT_TEMPLATE_IDS: Final[frozenset[str]] = frozenset(_TEMPLATES_BY_ID)


def list_project_templates() -> list[ProjectTemplateOut]:
    """Возвращает публичный каталог стартовых шаблонов проектов."""
    return [
        ProjectTemplateOut(
            id=tpl.id,
            title=tpl.title,
            description=tpl.description,
            onboarding=OnboardingOut.model_validate(tpl.onboarding),
            starter_artifacts_count=1,
            starter_backlog_count=len(tpl.starter_backlog),
        )
        for tpl in _TEMPLATES
    ]


def get_project_template(template_id: str) -> ProjectTemplateSpec:
    """Находит шаблон по ID или возвращает 422 VALIDATION_ERROR."""
    spec = _TEMPLATES_BY_ID.get(template_id)
    if spec is None:
        raise AppError(
            code="VALIDATION_ERROR",
            message=f"Неизвестный шаблон проекта: {template_id}",
            status_code=422,
            details={"allowed_templates": sorted(PROJECT_TEMPLATE_IDS)},
        )
    return spec
