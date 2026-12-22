# Frontend (`frontend/`)

> [!NOTE]
> Рабочая папка SPA (`React 19`, `TypeScript 5.9 strict`, `Vite 7`, Vanilla CSS). Общие правила и команды — в корневом [AGENTS.md](../AGENTS.md).

- **Дизайн и контракты:** [DESIGN.md](../DESIGN.md) · [ADR 0003](../docs/decisions/0003-frontend-stack.md) · [contracts/openapi.json](../contracts/openapi.json)

## Интеграция `/api/v1`

- Роутер History API ([src/router.ts](src/router.ts)), dev-proxy `/api -> http://127.0.0.1:8000` (`90 с`, [vite.config.ts](vite.config.ts)).
- HTTP-клиент [src/api/client.ts](src/api/client.ts) (`Bearer JWT` в `localStorage`) и модули `src/api/*.ts`.

## Локальный запуск и проверки

1. **Backend (`127.0.0.1:8000`, `LLM_PROVIDER=mock`, см. [backend/README.md](../backend/README.md)):**
   ```powershell
   Push-Location backend; .\.venv\Scripts\alembic.exe upgrade head; .\.venv\Scripts\python.exe -m app.seed; .\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --workers 1; Pop-Location
   ```
   Демо-аккаунт сида: `demo@gupkamentor.local` / `DemoPass123!`.
2. **Frontend (`http://127.0.0.1:5173`):**
   ```powershell
   Push-Location frontend; npm ci; npm run dev -- --host 127.0.0.1 --port 5173; Pop-Location
   ```
3. **Проверки перед коммитом:**
   ```powershell
   Push-Location frontend; npm run build; node --test tests/*.test.mjs; Pop-Location
   ```
