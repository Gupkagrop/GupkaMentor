# Project Operational Guidelines (AGENTS.md)

> [!NOTE]
> **Назначение файла:** Компактный проектный контракт-карта ($\le 80$ строк) для всех ИИ-агентов (Antigravity и Codex): точные команды сенсоров, архитектурные границы, грабли и запретные зоны.

## 1. Project & Stack
- **Project:** GupkaMentor (AI-native PDLC-тренер и рабочее пространство для продуктовых команд)
- **Backend & Serving:** Python 3.12+ / FastAPI / Pydantic v2 / SQLAlchemy 2.x async / SQLite WAL / Alembic (single-process раздача `frontend/dist`)
- **Frontend:** React 19 / TypeScript 5.9 (`strict`) / Vite 7 / Vanilla CSS
- **Package Managers:** `uv` (Python 3.12 venv in `backend/.venv`), `npm` (`frontend/package-lock.json`)

## 2. Exact Commands (Deterministic Sensors)
- **Install Backend:** `uv venv backend\.venv --python 3.12; uv pip install --python backend\.venv\Scripts\python.exe -r backend\requirements-dev.txt`
- **Install Frontend:** `Push-Location frontend; npm ci; Pop-Location`
- **Dev Backend:** `Push-Location backend; .\.venv\Scripts\alembic.exe upgrade head; .\.venv\Scripts\python.exe -m app.seed; .\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --workers 1; Pop-Location`
- **Dev Frontend:** `Push-Location frontend; npm run dev -- --host 127.0.0.1 --port 5173; Pop-Location`
- **Single-Process Build:** `Push-Location frontend; npm run build; Pop-Location` (FastAPI автоматически раздаёт `frontend/dist` при наличии `index.html`)
- **OpenAPI Export:** `Push-Location backend; .\.venv\Scripts\python.exe -m app.export_openapi; Pop-Location`
- **Targeted Backend Test:** `Push-Location backend; .\.venv\Scripts\python.exe -m pytest tests/test_x.py -q -x; Pop-Location`
- **Full Backend Checks:** `Push-Location backend; .\.venv\Scripts\ruff.exe format --check .; .\.venv\Scripts\ruff.exe check .; .\.venv\Scripts\mypy.exe app scripts/load_test_3_accounts.py scripts/run_evals.py; .\.venv\Scripts\python.exe -m pytest -q -x; Pop-Location`
- **Alembic Check:** `Push-Location backend; $env:ALEMBIC_DATABASE_URL="sqlite:///./_ci_alembic_check.sqlite"; .\.venv\Scripts\alembic.exe upgrade head; .\.venv\Scripts\alembic.exe check; Remove-Item Env:ALEMBIC_DATABASE_URL -ErrorAction SilentlyContinue; Remove-Item _ci_alembic_check.sqlite* -ErrorAction SilentlyContinue; Pop-Location`
- **Frontend Build & Tests:** `Push-Location frontend; npm run build; node --test tests/*.test.mjs; Pop-Location`

## 3. Architecture Boundaries & Docs Map
- **Contract-first flow:** `frontend/src/api/` -> `contracts/openapi.json` -> `backend/app/api/v1/` -> `backend/app/services/` -> `backend/app/storage/`
- **Platform & Modules:** `frontend/src/platform/` (`AppShell`, `appModules.ts`, `ByokSettingsModal`), `frontend/src/workspace/toolRegistry.ts` (`'integrations'` slot), `frontend/src/chat/` + `backend/app/api/v1/chat.py` (`/chat`)
- **Single-Process Serving:** `backend/app/core/security_headers.py` (CSP, HSTS, `no-store`, `X-Robots-Tag`) + `backend/app/core/frontend_serving.py` (`frontend/dist`, `_PRIVATE_APP_PREFIXES`, SPA/SEO)
- **AI Layer:** `backend/app/agent/` (`runner.py`, `tools.py`, `0 PII` read-tools) + `backend/app/llm/` (`gateway.py`, `mock.py`, `openai_compat.py`, `registry.py`) + `backend/data/prompts/`
- **Local Skills:** `.agents/skills/` (см. `.agents/skills/SOURCES.md`)
- **Deep Specs (load on demand):**
  - `TASK.md` — живое состояние проекта и дорожная карта
  - `DESIGN.md` — обязательные правила интерфейса и дизайн-токены
  - `docs/extending-gupkamentor.md` — инструкция добавления новых разделов и вкладок за 3 шага
  - `contracts/openapi.json`, `contracts/backend-ai.md` — HTTP DTO и контракт ИИ-агента
  - `deploy/README.md`, `deploy/Caddyfile` — нативный VPS-деплой (`systemd` + Caddy/Nginx)

### UI source of truth
- The GupkaMentor landing page (`/`, `frontend/src/landing/`) is the mandatory visual baseline for every new or redesigned screen and component. Read `DESIGN.md`, `landing.css` and `interactive.css` before UI changes.
- Follow the landing page when legacy screens, external references or documentation differ. Keep documentation in sync. A change of visual direction requires explicit user approval.
- Reuse the landing tokens, typography, controls and interaction states. Keep promotional scenery on marketing pages. Verify both themes, desktop and mobile layouts, keyboard focus and reduced motion.

## 4. Session Orientation
1. Run `git status` and `git log -n 5 --oneline`.
2. Read `TASK.md` in the repository root.
3. Use targeted search (`git grep` / `rg` / `Select-String`) and sliced reads — never dump whole directories.

## 5. Gotchas, Ratchet & Do-Not-Touch
- **Python 3.12 venv:** Use `uv venv backend\.venv --python 3.12`; do not rely on system Python 3.14.
- **Windows PowerShell 5.1:** Never use `&&` / `||` (use `;` and check `$LASTEXITCODE`); write UTF-8 without BOM.
- **Local LLM mode:** Always test locally with `LLM_PROVIDER=mock` unless live keys are explicitly configured in `backend/.env`.
- **Single worker & proxy:** Keep `uvicorn --workers 1` with SQLite WAL; Vite proxy (`/api -> :8000`) uses `90s` timeout for LLM turns.
- **Do-Not-Touch:** Do not modify committed migrations under `backend/alembic/versions/` (always create a new revision) and never commit `.env`, keys, `*.sqlite`, or respondent PII.

## 6. Pre-Commit Gate
- Never weaken or delete failing test assertions; verify via backend (`ruff`, `mypy`, `alembic check`, `pytest`) and frontend (`npm run build`, `node --test`).
- Keep `contracts/openapi.json` synchronized after changing FastAPI routes or schemas.
- Update `TASK.md` and author Russian Conventional Commits (`feat: ...` / `fix: ...` / `chore: ...`).
