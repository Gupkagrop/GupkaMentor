# Project Living State Tracker (TASK.md)

> [!NOTE]
> **Назначение файла:** Живой журнал состояния проекта для сквозной памяти между чатами ("Zero-Context-Amnesia").
> Обновляется агентом в конце каждого выполненного этапа или задачи (Stage 4 SOP).

## 1. Project Health & Stage
- **Current Phase:** Самостоятельный продукт `GupkaMentor` — перенос, ребрендинг и инициализация харнесса завершены
- **Status:** Зелёный (все детерминированные проверки backend и frontend пройдены)
- **Last Updated:** 2026-12-22 12:00
- **Active Branch:** `main`

## 2. Completed Milestones
- [x] Перенос ветки `main` с сохранением истории коммитов в самостоятельный репозиторий `Gupkagrop/GupkaMentor` (`Public`, `MIT`).
- [x] Полный ребрендинг в `GupkaMentor` / `gupkamentor` / `GUPKAMENTOR` (backend, frontend, UI, SEO, письма, `deploy/`, пакеты, `og-cover.png`, `contracts/openapi.json`).
- [x] Удаление командной и хакатонной инфраструктуры (`team/`, `scripts/`, `.cursor/`, `CLAUDE.md`, `GEMINI.md`, `.githooks/`, `CODEOWNERS`, `scope-guard.yml`, `pr-labeler.yml`, вложенные `AGENTS.md`).
- [x] Удаление оставшейся командной и хакатонной документации (`CONTRIBUTING`, дублирующие `README` в `backend`/`frontend`, `ai/`, `docs/`) и обновление ссылок в `README.md`, `AGENTS.md`, `DESIGN.md`, `contracts/backend-ai.md`.
- [x] Инициализация агентского харнесса (`AGENTS.md`, `TASK.md`, `.antigravityignore`, `.repomixignore`), обновление `README.md`, `SECURITY.md`, `LICENSE` и аудит `.gitignore`.
- [x] Удаление неиспользуемых файлов, локальных хуков (`.agents/hooks.json`, `.codex/hooks.json`, `.vscode/extensions.json`, `backend/tests/smoke.hurl`, `attach.svg`, `ikr-add.svg`, `research-add.svg`) и устаревших ссылок в `.gitignore`, `.gitattributes`, `.github/dependabot.yml`, `README.md`.
- [x] Удаление мёртвого кода в `frontend/src/api/` (`artifacts.ts`, `projects.ts`, `sprints.ts`, `types.ts`) и локальная очистка регенерируемых кэш-папок (`.ruff_cache`, `backend/.ruff_cache`, `backend/.mypy_cache`, `backend/.pytest_cache`, `__pycache__`, `frontend/dist`).
- [x] Полная верификация (после очистки):
  - Backend: `ruff format --check .` (OK), `ruff check .` (OK), `mypy` (OK), `alembic upgrade head && alembic check` (OK), `pytest -q -x` (OK).
  - Frontend: `tsc --noEmit --noUnusedLocals --noUnusedParameters` (OK), `npm run build` (OK), `node --test tests/*.test.mjs` (**197/197 passed**).

## 3. Active Task (Current Focus)
- **Feature:** Удаление мёртвого кода в `frontend/src/api/` и локальная очистка кэш-папок
- **Target Files:**
  - `frontend/src/api/artifacts.ts`
  - `frontend/src/api/projects.ts`
  - `frontend/src/api/sprints.ts`
  - `frontend/src/api/types.ts`
  - `TASK.md`
- **Expected Outcome:** В репозитории и на `origin/main` удалён неиспользуемый код; локальные кэш-папки удалены; проверки зелёные.
- **Review Commit:** Синхронизируется в `main` коммитом очистки мёртвого кода.
- **Last Actual Check:** 2026-12-22 — frontend (`tsc --noUnusedLocals --noUnusedParameters`, `npm run build`, `node --test` 197/197 passed); backend без изменений (ранее `ruff`/`mypy`/`alembic`/`pytest` 489 passed).
- **Still to Verify:** Пуш в `origin/main` (`git status -sb`, `git log -n 2 --oneline`).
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
