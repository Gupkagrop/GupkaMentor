"""Pydantic-схемы серверного рабочего пространства 320:3 и глобальных предпочтений."""

import re
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.ai_limits import MAX_MESSAGE_CHARS
from app.schemas.dialog import TrainerMode, TrainerStyle

WorkspaceTabKind = Literal["overview", "tool", "theory", "trainer", "materials"]

_MAX_WORKSPACE_TABS_TOTAL = 10
MAX_SEEN_TOOLS = 32
MAX_NAV_FAVORITES = 50
MAX_NAV_QUICK = 20
MAX_NAV_COLLAPSED = 32

_FAVORITE_KEY_RE = re.compile(
    r"^(?:module:[a-z0-9_-]{1,64}|project:[A-Za-z0-9_-]{1,64}"
    r"|tool:[A-Za-z0-9_-]{1,64}:[a-z0-9_-]{1,64}|chat:[A-Za-z0-9_-]{1,64})$"
)
_QUICK_KEY_RE = re.compile(r"^module:[a-z0-9_-]{1,64}$")
_COLLAPSED_KEY_RE = re.compile(r"^[a-z0-9_-]{1,64}$")


def _validate_unique_pattern_list(
    values: list[str],
    pattern: re.Pattern[str],
    *,
    field_label: str,
) -> list[str]:
    """Проверяет формат ключей навигации и удаляет дубли с сохранением порядка."""
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in values:
        item = raw.strip()
        if not pattern.fullmatch(item):
            raise ValueError(f"Некорректный ключ в {field_label}: {item}")
        if item not in seen:
            seen.add(item)
            cleaned.append(item)
    return cleaned


class WorkspaceTab(BaseModel):
    """Вкладка внутри левой или правой панели рабочего пространства."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=100)
    kind: WorkspaceTabKind
    module_key: str | None = Field(default=None, max_length=64)
    title: str | None = Field(default=None, max_length=200)


class WorkspacePanel(BaseModel):
    """Панель разделённого экрана (максимум 2 панели в workspace)."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64)
    width_ratio: float = Field(default=0.5, ge=0.1, le=1.0)
    active_tab_id: str | None = Field(default=None, max_length=100)
    tabs: list[WorkspaceTab] = Field(default_factory=list, max_length=_MAX_WORKSPACE_TABS_TOTAL)


class TheoryPosition(BaseModel):
    """Сохранённая позиция чтения статьи теории по инструменту."""

    model_config = ConfigDict(extra="forbid")

    section_id: str | None = Field(default=None, max_length=128)
    scroll_y: int = Field(default=0, ge=0, le=1_000_000)


class MaterialDraftState(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str | None = Field(default=None, max_length=64)
    title: str = Field(max_length=255)
    kind: Literal["note", "interview", "survey"]
    status: Literal["conducted", "planned"]
    conducted_at: str = Field(max_length=10)
    plan_action_ref: str = Field(max_length=255)
    content: str = Field(max_length=100_000)
    updated_at: datetime | None = None


class PersonalMaterialDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    draft: MaterialDraftState
    initial: MaterialDraftState | None = None


class WorkspaceState(BaseModel):
    """Состояние раскладки 320:3 для пары (проект, пользователь)."""

    model_config = ConfigDict(extra="forbid")

    panels: list[WorkspacePanel] = Field(default_factory=list, max_length=2)
    active_panel_id: str | None = Field(default=None, max_length=64)
    maximized_panel_id: str | None = Field(default=None, max_length=64)
    sidebar_collapsed: bool = False
    research_tab: Literal["plan", "materials", "analysis"] = "plan"
    active_dialog_id: str | None = Field(default=None, max_length=64)
    trainer_draft: str | None = Field(default=None, max_length=MAX_MESSAGE_CHARS)
    trainer_draft_mode: TrainerMode | None = None
    trainer_style: TrainerStyle = "coach"
    material_draft: PersonalMaterialDraft | None = None
    theory_positions: dict[str, TheoryPosition] = Field(default_factory=dict)
    trainer_seen_tools: list[Annotated[str, Field(min_length=1, max_length=64)]] = Field(
        default_factory=list, max_length=MAX_SEEN_TOOLS
    )

    @field_validator("theory_positions")
    @classmethod
    def validate_theory_positions(
        cls,
        value: dict[str, TheoryPosition],
    ) -> dict[str, TheoryPosition]:
        """Ограничивает число ключей и их длину в словаре позиций теории."""
        if len(value) > 20:
            raise ValueError("Слишком много записей theory_positions (максимум 20)")
        for key in value:
            if not key or len(key) > 64:
                raise ValueError("Ключ theory_positions должен содержать от 1 до 64 символов")
        return value

    @model_validator(mode="after")
    def validate_layout_invariants(self) -> Self:
        """Проверяет правила 320:3: <= 10 вкладок, уникальные ID и валидные активные ссылки."""
        panel_ids: set[str] = set()
        all_tab_ids: set[str] = set()
        non_trainer_keys: set[tuple[str, str | None]] = set()
        total_tabs = 0

        for panel in self.panels:
            if panel.id in panel_ids:
                raise ValueError(f"Дублирующийся id панели: {panel.id}")
            panel_ids.add(panel.id)

            panel_tab_ids: set[str] = set()
            for tab in panel.tabs:
                total_tabs += 1
                if total_tabs > _MAX_WORKSPACE_TABS_TOTAL:
                    raise ValueError("Суммарно может быть открыто не более 10 вкладок")
                if tab.id in all_tab_ids:
                    raise ValueError(f"Дублирующийся id вкладки: {tab.id}")
                all_tab_ids.add(tab.id)
                panel_tab_ids.add(tab.id)

                if tab.kind != "trainer":
                    dedup_key = (tab.kind, tab.module_key)
                    if dedup_key in non_trainer_keys:
                        raise ValueError(
                            f"Дублирующаяся вкладка модуля/раздела: {tab.kind}:{tab.module_key}"
                        )
                    non_trainer_keys.add(dedup_key)

            if panel.active_tab_id is not None and panel.active_tab_id not in panel_tab_ids:
                raise ValueError(f"Вкладка active_tab_id={panel.active_tab_id} не найдена в панели")

        if self.active_panel_id is not None and self.active_panel_id not in panel_ids:
            raise ValueError(f"Панель active_panel_id={self.active_panel_id} не найдена")
        if self.maximized_panel_id is not None and self.maximized_panel_id not in panel_ids:
            raise ValueError(f"Панель maximized_panel_id={self.maximized_panel_id} не найдена")
        return self


class WorkspacePutRequest(BaseModel):
    """Запрос на сохранение рабочего пространства с оптимистичной блокировкой по revision."""

    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=0)
    schema_version: int = Field(default=1, ge=1, le=10)
    state: WorkspaceState


class WorkspaceOut(BaseModel):
    """Ответ API с текущим состоянием рабочего пространства пользователя в проекте."""

    project_id: str
    schema_version: int = 1
    revision: int = 0
    state: WorkspaceState
    updated_at: datetime | None = None


class NavigationSurfaceLayout(BaseModel):
    """Локальная раскладка быстрых кнопок и свёрнутых групп для одного типа экрана."""

    model_config = ConfigDict(extra="forbid")

    quick: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(
        default_factory=list, max_length=MAX_NAV_QUICK
    )
    collapsed: list[Annotated[str, Field(min_length=1, max_length=64)]] = Field(
        default_factory=list, max_length=MAX_NAV_COLLAPSED
    )

    @field_validator("quick")
    @classmethod
    def check_quick(cls, value: list[str]) -> list[str]:
        return _validate_unique_pattern_list(value, _QUICK_KEY_RE, field_label="quick")

    @field_validator("collapsed")
    @classmethod
    def check_collapsed(cls, value: list[str]) -> list[str]:
        return _validate_unique_pattern_list(value, _COLLAPSED_KEY_RE, field_label="collapsed")


class NavigationPreferences(BaseModel):
    """Синхронизируемые настройки меню и избранного аккаунта (без координат Canvas)."""

    model_config = ConfigDict(extra="forbid")

    favorites: list[Annotated[str, Field(min_length=1, max_length=160)]] = Field(
        default_factory=list, max_length=MAX_NAV_FAVORITES
    )
    desktop: NavigationSurfaceLayout = Field(default_factory=NavigationSurfaceLayout)
    mobile: NavigationSurfaceLayout = Field(default_factory=NavigationSurfaceLayout)

    @field_validator("favorites")
    @classmethod
    def check_favorites(cls, value: list[str]) -> list[str]:
        return _validate_unique_pattern_list(value, _FAVORITE_KEY_RE, field_label="favorites")


class UserPreferencesPutRequest(BaseModel):
    """Запрос на независимое обновление theory_seen_tools и навигации пользователя."""

    model_config = ConfigDict(extra="forbid")

    theory_seen_tools: list[Annotated[str, Field(min_length=1, max_length=64)]] | None = Field(
        default=None, max_length=MAX_SEEN_TOOLS
    )
    navigation: NavigationPreferences | None = None
    expected_navigation_revision: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_navigation_revision_pair(self) -> Self:
        """Требует expected_navigation_revision ровно тогда, когда передан navigation."""
        if self.navigation is not None and self.expected_navigation_revision is None:
            raise ValueError(
                "При обновлении navigation обязательно передать expected_navigation_revision"
            )
        if self.navigation is None and self.expected_navigation_revision is not None:
            raise ValueError("Поле expected_navigation_revision нельзя передавать без navigation")
        return self


class UserPreferencesOut(BaseModel):
    """Ответ API с глобальными предпочтениями пользователя."""

    theory_seen_tools: list[str] = Field(default_factory=list)
    navigation: NavigationPreferences = Field(default_factory=NavigationPreferences)
    navigation_revision: int = 0
    updated_at: datetime | None = None
