# Project Living State Tracker (TASK.md)

> [!NOTE]
> **Назначение файла:** Живой журнал состояния проекта для сквозной памяти между чатами ("Zero-Context-Amnesia").
> Обновляется агентом в конце каждого выполненного этапа или задачи (Stage 4 SOP).

## 1. Project Health & Stage
- **Current Phase:** Самостоятельный продукт `GupkaMentor` — перенос, ребрендинг и инициализация харнесса завершены
- **Status:** Зелёный (все детерминированные проверки backend, frontend и хуков пройдены)
- **Last Updated:** 2026-12-22 12:00
- **Active Branch:** `main`

## 2. Completed Milestones
- [x] Перенос ветки `main` с сохранением истории коммитов в самостоятельный репозиторий `Gupkagrop/GupkaMentor` (`Public`, `MIT`).
- [x] Полный ребрендинг в `GupkaMentor` / `gupkamentor` / `GUPKAMENTOR` (backend, frontend, UI, SEO, письма, `deploy/`, пакеты, `og-cover.png`, `contracts/openapi.json`).
- [x] Удаление командной и хакатонной инфраструктуры (`team/`, `scripts/`, `.cursor/`, `CLAUDE.md`, `GEMINI.md`, `.githooks/`, `CODEOWNERS`, `scope-guard.yml`, `pr-labeler.yml`, вложенные `AGENTS.md`).
- [x] Удаление оставшейся командной и хакатонной документации (`CONTRIBUTING`, дублирующие `README` в `backend`/`frontend`, `ai/`, `docs/`) и обновление ссылок в `README.md`, `AGENTS.md`, `DESIGN.md`, `contracts/backend-ai.md`.
- [x] Инициализация агентского харнесса (`AGENTS.md`, `TASK.md`, `.antigravityignore`, `.repomixignore`, `.agents/hooks.json`, `.codex/hooks.json`), обновление `README.md`, `SECURITY.md`, `CONTRIBUTING.md`, `LICENSE` и аудит `.gitignore`.
- [x] Полная верификация:
  - Backend: `ruff format --check .` (127 файлов), `ruff check .` (OK), `mypy` (76 файлов, OK), `alembic upgrade head && alembic check` (OK), `pytest -q -x` (**489 passed**, 1 deprecation warning).
  - Frontend: `npm run build` (OK, 1.08s), `node --test tests/*.test.mjs` (**197/197 passed**).
  - Hooks (из корня): `npm --prefix frontend exec -- tsc -p frontend/tsconfig.json --noEmit` (`exit 0`), `uvx ruff check backend` (`exit 0`).

## 3. Active Task (Current Focus)
- **Feature:** Базовая публикация `Gupkagrop/GupkaMentor` и подготовка к дальнейшему развитию продукта в новом чате
- **Target Files:**
  - `AGENTS.md`
  - `TASK.md`
  - `README.md`
  - `.agents/hooks.json`
  - `.codex/hooks.json`
- **Expected Outcome:** Репозиторий `Gupkagrop/GupkaMentor` опубликован на GitHub с чистым деревом, лицензией MIT, описанием и 8 топиками.
- **Review Commit:** Pending commit (будет зафиксирован коммитом публикации в `main`)
- **Last Actual Check:** 2026-12-22 — `pytest` 489 passed, `node --test` 197/197 passed, `ruff`/`mypy`/`alembic`/`vite build`/hooks OK.
- **Still to Verify:** Публикация и метаданные на GitHub (`gh repo view`, `git remote -v`, `git status -sb`).
- **Verification Plan:** См. секцию 2 `AGENTS.md`.

## 4. Next Immediate Steps (Backlog)
- [ ] Обсудить в новом чате продуктовую дорожную карту и приоритетные доработки `GupkaMentor`.
- [ ] Определить стратегию хостинга, домена и LLM-провайдеров для самостоятельного развёртывания.
- [ ] Провести ревизию UX/UI и правовых текстов под финальную модель продукта.

## 5. Architectural Decisions & Blockers
- **Decisions Log:**
  - `2026-12-22`: Выбран бренд `GupkaMentor`, лицензия `MIT`, публичный репозиторий `Gupkagrop/GupkaMentor`.
  - `2026-12-22`: Единым источником проектных правил закреплён корневой `AGENTS.md` (48 строк, $\le 80$); вложенные командные `AGENTS.md` удалены.
  - `2026-12-22`: Версия правовых документов обновлена с `pilot-2026-12` на `2026-12`, функциональный cookie — с `df_cookie_notice` на `gm_cookie_notice`.
  - `2026-12-22`: В `AGENTS.md` для команды `Alembic Check` добавлена очистка `Env:ALEMBIC_DATABASE_URL`, чтобы переменная не протекала в `pytest` в рамках одной PowerShell-сессии.
- **Known Blockers / Warnings:**
  - Нет.
