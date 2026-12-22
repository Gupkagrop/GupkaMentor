# Project Living State Tracker (TASK.md)

> [!NOTE]
> **Назначение файла:** Живой журнал состояния проекта для сквозной памяти между чатами ("Zero-Context-Amnesia").
> Обновляется агентом в конце каждого выполненного этапа или задачи (Stage 4 SOP).

## 1. Project Health & Stage
- **Current Phase:** Этап 2 завершён — переход к Этапу 3 (импорт/экспорт файлов)
- **Status:** Зелёный (все проверки backend, frontend, Alembic, OpenAPI, eval-контур `E01–E08, E11–E13` и adversarial-ревью пройдены)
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
- **Feature:** Завершение Этапа 2 — модульный `AgentRunner v2`, `SQLite FTS5` (`search_materials`), `project_memory`, компакция истории, SSE-стриминг и SSRF-защищённый гибридный BYOK.
- **Target Files:**
  - `backend/app/agent/{runner,policies,guardrails,repair,events,tools,memory}.py`
  - `backend/app/storage/{fts,models,database}.py`, `backend/alembic/env.py`, `backend/alembic/versions/0011_fts5_and_project_memory.py`
  - `backend/app/llm/{base,prompts,byok,openai_compat}.py`, `backend/app/api/v1/{dialogs,memory,health}.py`, `backend/app/services/trainer.py`, `backend/app/core/{logging,security_headers}.py`, `backend/app/config.py`, `backend/app/main.py`
  - `backend/scripts/run_evals.py`, `backend/tests/**`, `frontend/tests/public-pages.test.mjs`, `contracts/{openapi.json,backend-ai.md}`, `README.md`, `backend/.env.example`, `TASK.md`
- **Expected Outcome:** Модульный `AgentRunner v2`, защищённый полнотекстовый поиск `search_materials` без обхода `get_materials`, долговременная память и компакция без утечки PII, SSE-потоки с отменой и rate limit до `HTTP 200`, а также `BYOK_ENABLED=false` с полным IP pinning.
- **Last Actual Check:** 2026-12-22 — backend (`ruff format/check` 136 files OK, `mypy` 84 files OK, `alembic upgrade/check` OK, `export_openapi` OK, `run_evals.py --provider mock` 11/11 PASS включая `E13`, `pytest` 469 + 35 passed = 504); frontend (`npm run build` OK, `node --test` 197/197 passed); Codex `gpt-6.3-astra` review (0 P1, все 5 P2 + P3 URL/бюджет исправлены).
- **Still to Verify:** Живой smoke-check `> 2MB` тела запроса через Caddy на VPS при деплое (`413`, не `502`).
- **Verification Plan:** См. секцию 2 `AGENTS.md`.

## 4. Next Immediate Steps (5-Stage Roadmap)
- [x] **Этап 1 (завершение):** очистка Docker/GigaChat/Postgres, single-process serving `frontend/dist`, установка 5 локальных скилов в `.agents/skills/`, обновление документации и `contracts/openapi.json`.
- [x] **Этап 2 (`AgentRunner v2`):** модульная декомпозиция `runner.py` (`83 KB → 31 KB`: `policies.py`, `guardrails.py`, `repair.py`, `memory.py`, `events.py`, `tools.py`), миграция `0011_fts5_and_project_memory` (standalone `SQLite FTS5` с нормализацией `ё→е` и таблица `project_memory`), read-tool `search_materials` (`0 PII`, без авто-выдачи права цитирования), компакция истории с редактированием PII до обрезки, нативные FastAPI SSE-эндпоинты (`POST .../messages/stream`, `POST .../first-message/stream`), гибридный BYOK (`GET /api/v1/llm/config`, `BYOK_ENABLED=false` по умолчанию, allowlist, IP pinning с сохранением TLS SNI/Host, изолированный `ProviderChainTransport`) и eval-кейс `E13`.
- [ ] **Этап 3 (Импорт/Экспорт файлов):** импорт материалов/документов и расширенный экспорт артефактов проекта.
- [ ] **Этап 4 (Дизайн-система и лендинг):** обновление `DESIGN.md`, разработка публичного лендинга `/` по визуальным референсам и генерация per-route статических HTML-оболочек для публичных SEO-страниц (отложено до Этапа 4).
- [ ] **Этап 5 (Редизайн UI и продуктовые фичи):** редизайн рабочего пространства и новые продуктовые возможности по обновлённой дизайн-системе.

## 5. Architectural Decisions & Blockers
- **Decisions Log:**
  - `2026-12-22`: Выбран бренд `GupkaMentor`, лицензия `MIT`, публичный репозиторий `Gupkagrop/GupkaMentor`.
  - `2026-12-22`: Единым источником проектных правил закреплён корневой `AGENTS.md` ($\le 80$ строк); локальные скилы проекта хранятся реальными директориями в `.agents/skills/` с фиксацией SHA в `SOURCES.md`.
  - `2026-12-22`: Отказ от Docker и GigaChat в пользу нативного single-process FastAPI (`--workers 1`, SQLite WAL, автоматическая раздача `frontend/dist` с `SecurityHeadersMiddleware`), нативного VPS-деплоя (`systemd` + Caddy/Nginx) и OpenAI-совместимого шлюза (`mock`, `openrouter`, `cloudru`, `LLM_EXTRA_PROVIDERS_JSON`).
  - `2026-12-22`: Версия правовых документов обновлена с `pilot-2026-12` на `2026-12`, функциональный cookie — с `df_cookie_notice` на `gm_cookie_notice`, ключ отложенного маршрута приглашения — на `gm_pending_invite_route` (чистый standalone-запуск без legacy-ключа `df_`).
  - `2026-12-22`: Для `materials_fts` выбран standalone FTS5 (`material_id UNINDEXED`, `project_id UNINDEXED`) с нормализацией `ё→е` вместо `content='materials', content_rowid='rowid'` (устойчиво к `VACUUM` и UUID PK; `<=100` материалов/проект).
  - `2026-12-22`: Гибридный BYOK по умолчанию выключен (`BYOK_ENABLED=false`) и требует явного `BYOK_ALLOWED_HOSTS`; реализованы IP pinning (`_PinnedNetworkBackend` в `AsyncHTTPTransport._pool`), изолированный `ProviderChainTransport` (`Semaphore(4)`), IDNA-нормализация и 5-секундный таймаут DNS после проверки IP rate limit.
  - `2026-12-22`: В `AGENTS.md` для команды `Alembic Check` добавлена очистка `Env:ALEMBIC_DATABASE_URL`, чтобы переменная не протекала в `pytest` в рамках одной PowerShell-сессии.
- **Known Blockers / Warnings:**
  - Нет.
