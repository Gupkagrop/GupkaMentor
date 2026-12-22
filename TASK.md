# Project Living State Tracker (TASK.md)

> [!NOTE]
> **Назначение файла:** Живой журнал состояния проекта для сквозной памяти между чатами ("Zero-Context-Amnesia").
> Обновляется агентом в конце каждого выполненного этапа или задачи (Stage 4 SOP).

## 1. Project Health & Stage
- **Current Phase:** Этап 1 завершён — переход к Этапу 2 (`AgentRunner v2`)
- **Status:** Зелёный (все проверки backend, frontend, Alembic, OpenAPI и гигиенический grep пройдены)
- **Last Updated:** 2026-12-22
- **Active Branch:** `main`

## 2. Completed Milestones
- [x] Перенос ветки `main` с сохранением истории коммитов в самостоятельный репозиторий `Gupkagrop/GupkaMentor` (`Public`, `MIT`).
- [x] Полный ребрендинг в `GupkaMentor` / `gupkamentor` / `GUPKAMENTOR` (backend, frontend, UI, SEO, письма, `deploy/`, пакеты, `og-cover.png`, `contracts/openapi.json`).
- [x] Удаление командной и хакатонной инфраструктуры (`team/`, `scripts/`, `.cursor/`, `CLAUDE.md`, `GEMINI.md`, `.githooks/`, `CODEOWNERS`, `scope-guard.yml`, `pr-labeler.yml`, вложенные `AGENTS.md`).
- [x] Инициализация агентского харнесса (`AGENTS.md`, `TASK.md`, `.antigravityignore`, `.repomixignore`), обновление `README.md`, `SECURITY.md`, `LICENSE` и аудит `.gitignore`.
- [x] Удаление мёртвого кода в `frontend/src/api/` и локальная очистка регенерируемых кэш-папок (`ruff`, `mypy`, `pytest`, `frontend/dist`).
- [x] **Этап 1 (документация и фронтенд-ключи):** переименован `df_pending_invite_route` → `gm_pending_invite_route` (`client.ts` и тесты), обновлены фикстуры `admin-invites-notifications.test.mjs`, переписаны `deploy/Caddyfile` (нативный прокси на `127.0.0.1:8000` с proxy-level `handle_errors` и без глобального `flush_interval -1`), `deploy/README.md` (`systemd` + Caddy/Nginx + SQLite WAL), `README.md`, `AGENTS.md` ($\le 80$ строк), `contracts/backend-ai.md` (OpenAI-compat шлюз и целевой Этап 2).

## 3. Active Task (Current Focus)
- **Feature:** Завершение Этапа 1 — single-process FastAPI serving (`security_headers.py`, `frontend_serving.py`), удаление Docker и GigaChat, установка `.agents/skills/`, обновление документации и OpenAPI.
- **Target Files:**
  - `backend/**` (миграция на OpenAI-compat, `security_headers.py`, `frontend_serving.py`, тесты)
  - `.agents/skills/**` (5 проверенных скилов + `SOURCES.md`)
  - `frontend/src/api/client.ts`, `frontend/tests/**`
  - `deploy/Caddyfile`, `deploy/README.md`, `README.md`, `AGENTS.md`, `contracts/backend-ai.md`, `contracts/openapi.json`, `TASK.md`
- **Expected Outcome:** Единый self-hosted процесс FastAPI раздаёт API и `frontend/dist` с CSP/HSTS/`no-store`/`X-Robots-Tag`; OpenAI-compat провайдеры без GigaChat; нативный VPS-деплой без Docker и PostgreSQL; зелёные проверки.
- **Last Actual Check:** 2026-12-22 — backend (`ruff format/check` OK, `mypy` 77 files OK, `alembic upgrade/check` OK, `pytest` 476 passed); frontend (`npm run build` OK, `node --test` 197/197 passed); `export_openapi` без diff; `AGENTS.md` = 50 строк; гигиенический grep = 0 совпадений.
- **Still to Verify:** Живой smoke-check `> 2MB` тела запроса через Caddy на VPS при деплое (`413`, не `502`).
- **Verification Plan:** См. секцию 2 `AGENTS.md`.

## 4. Next Immediate Steps (5-Stage Roadmap)
- [x] **Этап 1 (завершение):** очистка Docker/GigaChat/Postgres, single-process serving `frontend/dist`, установка 5 локальных скилов в `.agents/skills/`, обновление документации и `contracts/openapi.json`.
- [ ] **Этап 2 (`AgentRunner v2`):** модульная декомпозиция харнесса, `SQLite FTS5` + `search_materials`, `project_memory`, SSE-стриминг ответов и гибридный режим **BYOK** для OpenAI-совместимых провайдеров.
- [ ] **Этап 3 (Импорт/Экспорт файлов):** импорт материалов/документов и расширенный экспорт артефактов проекта.
- [ ] **Этап 4 (Дизайн-система и лендинг):** обновление `DESIGN.md`, разработка публичного лендинга `/` по визуальным референсам и генерация per-route статических HTML-оболочек для публичных SEO-страниц (отложено до Этапа 4).
- [ ] **Этап 5 (Редизайн UI и продуктовые фичи):** редизайн рабочего пространства и новые продуктовые возможности по обновлённой дизайн-системе.

## 5. Architectural Decisions & Blockers
- **Decisions Log:**
  - `2026-12-22`: Выбран бренд `GupkaMentor`, лицензия `MIT`, публичный репозиторий `Gupkagrop/GupkaMentor`.
  - `2026-12-22`: Единым источником проектных правил закреплён корневой `AGENTS.md` ($\le 80$ строк); локальные скилы проекта хранятся реальными директориями в `.agents/skills/` с фиксацией SHA в `SOURCES.md`.
  - `2026-12-22`: Отказ от Docker и GigaChat в пользу нативного single-process FastAPI (`--workers 1`, SQLite WAL, автоматическая раздача `frontend/dist` с `SecurityHeadersMiddleware`), нативного VPS-деплоя (`systemd` + Caddy/Nginx) и OpenAI-совместимого шлюза (`mock`, `openrouter`, `cloudru`, `LLM_EXTRA_PROVIDERS_JSON`).
  - `2026-12-22`: Версия правовых документов обновлена с `pilot-2026-12` на `2026-12`, функциональный cookie — с `df_cookie_notice` на `gm_cookie_notice`, ключ отложенного маршрута приглашения — на `gm_pending_invite_route` (чистый standalone-запуск без legacy-ключа `df_`).
  - `2026-12-22`: В `AGENTS.md` для команды `Alembic Check` добавлена очистка `Env:ALEMBIC_DATABASE_URL`, чтобы переменная не протекала в `pytest` в рамках одной PowerShell-сессии.
- **Known Blockers / Warnings:**
  - Нет.
