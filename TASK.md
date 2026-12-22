# Project Living State Tracker (TASK.md)

> [!NOTE]
> **Назначение файла:** Живой журнал состояния проекта для сквозной памяти между чатами ("Zero-Context-Amnesia").
> Обновляется агентом в конце каждого выполненного этапа или задачи (Stage 4 SOP).

## 1. Project Health & Stage
- **Current Phase:** Базовый лендинг Этапа 4 слит в `main`. Доработки опубликованы в `codex/landing-polish`. Эталон для Этапа 5 — текущий лендинг GupkaMentor `/` в обеих темах.
- **Status:** Этап 4 проверен на локальной сборке с LLM_PROVIDER=mock.
- **Last Updated:** 2026-12-22
- **Active Branch:** `codex/landing-polish` от `main` (`524d661`)

## 2. Completed Milestones
- [x] Перенос ветки `main` с сохранением истории коммитов в самостоятельный репозиторий `Gupkagrop/GupkaMentor` (`Public`, `MIT`).
- [x] Полный ребрендинг в `GupkaMentor` / `gupkamentor` / `GUPKAMENTOR` (backend, frontend, UI, SEO, письма, `deploy/`, пакеты, `og-cover.png`, `contracts/openapi.json`).
- [x] Удаление командной и хакатонной инфраструктуры (`team/`, `scripts/`, `.cursor/`, `CLAUDE.md`, `GEMINI.md`, `.githooks/`, `CODEOWNERS`, `scope-guard.yml`, `pr-labeler.yml`, вложенные `AGENTS.md`).
- [x] Инициализация агентского харнесса (`AGENTS.md`, `TASK.md`, `.antigravityignore`, `.repomixignore`), обновление `README.md`, `SECURITY.md`, `LICENSE` и аудит `.gitignore`.
- [x] Удаление мёртвого кода в `frontend/src/api/` и локальная очистка регенерируемых кэш-папок (`ruff`, `mypy`, `pytest`, `frontend/dist`).
- [x] **Этап 1 (документация и фронтенд-ключи):** переименован `df_pending_invite_route` → `gm_pending_invite_route` (`client.ts` и тесты), обновлены фикстуры `admin-invites-notifications.test.mjs`, переписаны `deploy/Caddyfile` (нативный прокси на `127.0.0.1:8000` с proxy-level `handle_errors` и без глобального `flush_interval -1`), `deploy/README.md` (`systemd` + Caddy/Nginx + SQLite WAL), `README.md`, `AGENTS.md` ($\le 80$ строк), `contracts/backend-ai.md` (OpenAI-compat шлюз и целевой Этап 2).

## 3. Active Task (Current Focus)
- **Feature:** Доработаны навигация, уведомления, появление реплик и задач, наклон карточек и финальная панорама. Демонстрация приостанавливается вне экрана. На телефонах и планшетах панель сохраняет высоту при завершении показа. Бэклог, спринт и график используют общий набор из пяти задач на 36 часов с резервом 4 часа.
- **Target Files:** `DESIGN.md`, `TASK.md`, `frontend/src/landing/`, `frontend/tests/public-pages.test.mjs`
- **Expected Outcome:** `/` доступен гостям и авторизованным пользователям без редиректа, лендинг вынесен в lazy-чанк без внешних CDN, 7 публичных маршрутов получают отдельные HTML-оболочки, все замечания Codex и `/browser` закрыты.
- **Last Actual Check:** 2026-12-22 — сборка frontend и 201/201 тестов прошли. Ruff format/check, mypy, Alembic upgrade/check и 518/518 backend-тестов прошли, включая 13 проверок безопасности. В Chrome через FastAPI на 1440×900 и 390×844 проверены обе темы, уменьшенное движение, обе обложки и интерактивные секции. Ошибок сети и консоли, горизонтальной прокрутки страницы и нарушений по автоматическим проверкам axe WCAG A/AA не обнаружено. При прокрутке на 400 px H1 сохраняет позицию 135 / 80 px. Дополнительно проверена ширина страницы от 320 до 1920 px.
- **Still to Verify:** Живой smoke-check `> 2MB` тела через Caddy на VPS; старт Этапа 5 (редизайн Auth/Projects/Workspace под `DESIGN.md` и подключение UI для SSE, BYOK, импорта и экспорта).
- **Verification Plan:** См. секцию 2 `AGENTS.md`.

## 4. Next Immediate Steps (5-Stage Roadmap)
- [x] **Этап 1 (завершение):** очистка Docker/GigaChat/Postgres, single-process serving `frontend/dist`, установка 5 локальных скилов в `.agents/skills/`, обновление документации и `contracts/openapi.json`.
- [x] **Этап 2 (`AgentRunner v2`):** модульная декомпозиция `runner.py` (`83 KB → 31 KB`: `policies.py`, `guardrails.py`, `repair.py`, `memory.py`, `events.py`, `tools.py`), миграция `0011_fts5_and_project_memory` (standalone `SQLite FTS5` с нормализацией `ё→е` и таблица `project_memory`), read-tool `search_materials` (`0 PII`, без авто-выдачи права цитирования), компакция истории с редактированием PII до обрезки, нативные FastAPI SSE-эндпоинты (`POST .../messages/stream`, `POST .../first-message/stream`), гибридный BYOK (`GET /api/v1/llm/config`, `BYOK_ENABLED=false` по умолчанию, allowlist, IP pinning с сохранением TLS SNI/Host, изолированный `ProviderChainTransport`) и eval-кейс `E13`.
- [x] **Этап 3 (Импорт/Экспорт файлов):** безопасный импорт материалов `.md/.txt/.pdf/.docx` (`POST /api/v1/projects/{id}/materials/import`, magic bytes, zip-bomb/XXE-защита, `utf-8-sig`/`cp1251`, `redact_pii`, FTS5-индексация) и серверный экспорт проекта (`GET /api/v1/projects/{id}/export?format=markdown|json|zip`, 0 пользовательских секретов).
- [x] **Этап 4 (Дизайн-система и лендинг, `redesign/cofounder`):** обновлён `DESIGN.md` (Light `#f5f5f2` + Dark `#151513`), собран публичный лендинг `/` (lazy `motion` + `lucide-react` + локальные `@fontsource` шрифты, 7 живописных сцен GupkaMentor и отдельная мобильная обложка + расширенные scroll/spring-анимации, `HeroMosaicDissolve`, `InteractiveWorkspaceDemo`, `StoryAccordion`, `BentoSection`, `DiscoveryWordGrid` 18×7, FAQ `<details>`, `FooterGrassFringe`), генерация per-route SEO HTML-оболочек в Vite (`apply: 'build'`) и раздача через `frontend_serving.py`.
- [ ] **Этап 5 (Редизайн UI и продуктовые фичи):** перенести общие токены лендинга в слой темы, оформить вход, проекты и рабочее пространство по [DESIGN.md](DESIGN.md). Принимать каждый экран после сравнения с лендингом на десктопе и телефоне в обеих темах.

## 5. Architectural Decisions & Blockers
- **Decisions Log:**
  - `2026-12-22`: Выбран бренд `GupkaMentor`, лицензия `MIT`, публичный репозиторий `Gupkagrop/GupkaMentor`.
  - `2026-12-22`: Единым источником проектных правил закреплён корневой `AGENTS.md` ($\le 80$ строк); локальные скилы проекта хранятся реальными директориями в `.agents/skills/` с фиксацией SHA в `SOURCES.md`.
  - `2026-12-22`: Отказ от Docker и GigaChat в пользу нативного single-process FastAPI (`--workers 1`, SQLite WAL, автоматическая раздача `frontend/dist` с `SecurityHeadersMiddleware`), нативного VPS-деплоя (`systemd` + Caddy/Nginx) и OpenAI-совместимого шлюза (`mock`, `openrouter`, `cloudru`, `LLM_EXTRA_PROVIDERS_JSON`).
  - `2026-12-22`: Версия правовых документов обновлена с `pilot-2026-12` на `2026-12`, функциональный cookie — с `df_cookie_notice` на `gm_cookie_notice`, ключ отложенного маршрута приглашения — на `gm_pending_invite_route` (чистый standalone-запуск без legacy-ключа `df_`).
  - `2026-12-22`: Для `materials_fts` выбран standalone FTS5 (`material_id UNINDEXED`, `project_id UNINDEXED`) с нормализацией `ё→е` вместо `content='materials', content_rowid='rowid'` (устойчиво к `VACUUM` и UUID PK; `<=100` материалов/проект).
  - `2026-12-22`: Гибридный BYOK по умолчанию выключен (`BYOK_ENABLED=false`) и требует явного `BYOK_ALLOWED_HOSTS`; реализованы IP pinning (`_PinnedNetworkBackend` в `AsyncHTTPTransport._pool`), изолированный `ProviderChainTransport` (`Semaphore(4)`), IDNA-нормализация и 5-секундный таймаут DNS после проверки IP rate limit.
  - `2026-12-22`: Для `.docx` выбран stdlib `zipfile` + `ElementTree` с лимитом 10 MiB распакованного XML и отказом на `<!DOCTYPE`/`<!ENTITY`; для `.pdf` добавлен pure-Python `pypdf==7.4.2`, для multipart — `python-multipart==0.0.37`; `MAX_IMPORT_FILE_BYTES=1572864` (1.5 MiB) вписывается в `max_size 2MB` Caddy.
  - `2026-12-22`: В `AGENTS.md` для команды `Alembic Check` добавлена очистка `Env:ALEMBIC_DATABASE_URL`, чтобы переменная не протекала в `pytest` в рамках одной PowerShell-сессии.
  - `2026-12-22`: После сравнения вариантов лендинга выбран дизайн `redesign/cofounder` и слит в `main`; экспериментальные worktree/ветки `hellosol` удалены.
  - `2026-12-22` По решению владельца продукта лендинг GupkaMentor стал обязательным визуальным эталоном всех новых и перерабатываемых экранов. При расхождениях он имеет приоритет над прежним кабинетом и внешними референсами. Правило закреплено в `AGENTS.md`, `DESIGN.md` и `README.md`.
- **Known Blockers / Warnings:**
  - Нет.
