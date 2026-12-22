# Backend (`backend/`)

> [!NOTE]
> Рабочая папка backend (`FastAPI`, `SQLAlchemy async`, `SQLite WAL`, `Alembic`, `AgentRunner`). Общие правила и команды — в корневом [AGENTS.md](../AGENTS.md).

- **Контракты и архитектура:** [contracts/backend-ai.md](../contracts/backend-ai.md) · [contracts/openapi.json](../contracts/openapi.json) · [ADR 0002](../docs/decisions/0002-backend-stack.md) · [ADR 0005](../docs/decisions/0005-llm-json-contract-and-providers.md) · [VPS-деплой](../deploy/README.md)

## Быстрый старт и проверки

1. Подготовьте `backend/.env` из [`.env.example`](.env.example) (`JWT_SECRET >= 32` байт, `LLM_PROVIDER=mock` или живой провайдер с ключом, `LLM_ENV=dev`).
2. Миграции, демо-данные и сервер из `backend/`:
   ```powershell
   Push-Location backend
   .\.venv\Scripts\alembic.exe upgrade head
   .\.venv\Scripts\python.exe -m app.seed
   .\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --workers 1
   Pop-Location
   ```
   Демо-аккаунт сида: `demo@gupkamentor.local` / `DemoPass123!`.
3. Основные проверки из `backend/`:
   - `.\.venv\Scripts\ruff.exe format --check .` и `.\.venv\Scripts\ruff.exe check .`
   - `.\.venv\Scripts\mypy.exe app scripts/load_test_3_accounts.py scripts/run_evals.py`
   - `.\.venv\Scripts\python.exe -m pytest -q -x`
   - `.\.venv\Scripts\python.exe scripts\run_evals.py --provider mock --cases E01,E02,E03,E04,E05,E06,E07,E08,E11,E12`
   - `.\.venv\Scripts\python.exe scripts\run_quality_passport.py --provider mock --repeats 3`
