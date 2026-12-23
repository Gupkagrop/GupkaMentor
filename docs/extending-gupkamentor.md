# Как добавить новый модуль в GupkaMentor за 3 шага

> [!NOTE]
> **Назначение файла:** Практическая инструкция по расширению платформы новыми самостоятельными разделами и проектными вкладками на примере будущей интеграции с **GitHub-репозиториями** (`/github`).

## Общий принцип

Платформа разделяет верхнеуровневую оболочку (`AppShell`), реестр глобальных разделов (`appModules.ts`) и реестр вкладок внутри проекта (`toolRegistry.ts`). Новый функционал вне PDLC-маршрута подключается декларативно без правки `switch`-цепочек и без пустых кнопок-заглушек «Скоро».

### Совместимость с рабочим центром C5

Используйте стабильный ключ `module:<id>`. Названия и ссылки вычисляются из реестра с учётом роли. Избранное общее для аккаунта, а `quick` и `collapsed` разделены между `desktop` и `mobile`. При расширении списка ключей проверьте нормализацию в `platform/navigation.ts` и валидацию на сервере. Сохранение в `PUT /users/me/preferences` передаёт только `navigation` и `expected_navigation_revision`. При ответе `409 PREFERENCES_VERSION_CONFLICT` повторите пользовательскую правку поверх актуальной версии. Координаты Canvas и текст документов в меню не передаются.

Проверьте прямой вход, перезагрузку и смену роли через FastAPI. Изолируйте загрузку нового блока от `GET /projects/hub` и `GET /users/me/tasks`, чтобы его сбой не закрывал остальные разделы.

## Шаг 1. Backend-роутер (FastAPI) и OpenAPI

1. Добавьте Pydantic v2 DTO в `backend/app/schemas/github.py` и бизнес-логику в `backend/app/services/github.py`.
2. Если нужны таблицы БД, сначала проверьте текущую ревизию командой `alembic heads`, затем создайте новую ревизию Alembic с `down_revision`, указывающей на текущую вершину. Закоммиченные миграции в `backend/alembic/versions/` не изменяйте.
3. Создайте роутер `backend/app/api/v1/github.py` с префиксом `/api/v1/github` и подключите его в `backend/app/main.py` через `app.include_router(github_router)`.
4. Проверяйте доступ к данным строго по `CurrentUserDep` / `project_members`. Внешний текст (README, issues, diff) пропускайте через `redact_pii()` и оборачивайте в nonce-разделители `<<<UNTRUSTED_...>>>` перед передачей в `LLMGateway`.
5. Экспортируйте контракт и обновите снимок маршрутов:
   ```powershell
   Push-Location backend; .\.venv\Scripts\python.exe -m app.export_openapi; Pop-Location
   ```
   Синхронизируйте `_EXPECTED_ENDPOINTS` и их количество в `backend/tests/test_openapi_snapshot.py`.

## Шаг 2. Глобальный раздел в `AppShell` (напр. `/github`)

1. Добавьте маршрут `{ name: 'github' }` в `frontend/src/router.ts`, метаданные `noindex, nofollow` в `frontend/src/seo.ts` и `lazy()`-импорт страницы в `frontend/src/App.tsx` (обёрнутый в `<AppShell>`).
2. Зарегистрируйте вкладку раздела в `APP_MODULES` ([appModules.ts](../frontend/src/platform/appModules.ts)):
   ```ts
   {
     id: 'github',
     label: 'GitHub',
     href: '/github',
     icon: 'github', // добавьте иконку в NavigationFrame.tsx и ModuleIcon в AppShell.tsx
     isActive: route => route.name === 'github',
     showInDesktopNav: true,
     showInMobileBar: true,
   }
   ```
3. Для приватного SPA-маршрута добавьте `"github"` в `_PRIVATE_APP_PREFIXES` ([frontend_serving.py](../backend/app/core/frontend_serving.py)) и строки `Disallow: /github` / `Disallow: /github/` в обе секции [robots.txt](../frontend/public/robots.txt).

В C2 общая палитра объединяет доступные разделы обеих поверхностей. Флаги `showInDesktopNav` и `showInMobileBar` задают выбор быстрых кнопок для каждой раскладки. Сохраняйте стабильный `id`. Избранное хранит ключ `module:<id>`, а название и адрес берёт из актуального реестра. Для проверки запустите `node --test tests/navigation.test.mjs` в `frontend`.

## Шаг 3. Опциональная вкладка внутри проекта (`Workspace`)

Если модуль должен открываться и как инструмент конкретного проекта, добавьте запись в `WORKSPACE_TOOLS` ([toolRegistry.ts](../frontend/src/workspace/toolRegistry.ts)):

```ts
{
  id: 'github',
  label: 'GitHub',
  icon: 'github',
  group: 'integrations', // секция «Интеграции» появится в сайдбаре автоматически
  showInPicker: true,
  artifactModules: [],
}
```

Затем добавьте `'github'` в `ToolId` ([panels.ts](../frontend/src/workspace/panels.ts)) и зарегистрируйте рендерер в карте `WORKSPACE_TOOL_RENDERERS` ([WorkspacePanel.tsx](../frontend/src/workspace/WorkspacePanel.tsx)).

## Обязательные инварианты

- **Дизайн-система:** используйте токены `--gm-*`, `--surface`, `--border`, `--accent` из `DESIGN.md` и проверяйте светлую (`#f5f5f2`) и тёмную (`#151513`) темы.
- **Безопасность:** `0` обращений к браузерным хранилищам вне `frontend/src/api/client.ts`; секреты и OAuth-токены храните на backend; `ChatMarkdown` / UI не вставляют сырой HTML.
- **Адаптивность и анимации:** только композитные `transform`/`opacity` (без `transition: all` и `:hover { transform }`), тач-цели `>= 44×44 px` на `pointer: coarse`, `prefers-reduced-motion: reduce`.
- **Верификация:** перед сдачей прогоните `ruff`, `mypy`, `alembic check`, `pytest`, `npm run build` и `node --test tests/*.test.mjs`.
