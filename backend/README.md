# Backend (`backend/`)

> [!NOTE]
> Рабочая папка роли `backend` (@Gupkagrop) в ветке `dev/backend`. Правила для ИИ-агента — в [AGENTS.md](AGENTS.md).

- **Задачи:** [Доска Miro](https://miro.com/app/board/uXjVEHRi8WA=/)
- **Документация и контракты:** [план и архитектура](docs/backend-architecture-and-plan.md) · [пакет AI-агента](docs/ai-engineer-package-v2.md) · [contracts/backend-ai.md](../contracts/backend-ai.md) · [contracts/openapi.json](../contracts/openapi.json) (`73` операции на `55` путях) · [ADR 0002](../docs/decisions/0002-backend-stack.md) · [ADR 0005](../docs/decisions/0005-llm-json-contract-and-providers.md) · [VPS-деплой](../deploy/README.md)

## Быстрый старт (локальный контур)

1. Подготовь `backend/.env` из [`.env.example`](.env.example): `JWT_SECRET >= 32` байт (без `change-me*`), `LLM_PROVIDER=mock` (или `gigachat` + `GIGACHAT_AUTH_KEY`), `LLM_ENV=dev`. При `LLM_PROVIDER=gigachat` приложение всегда запрашивает `GigaChat-2-Pro`. Для сравнения моделей в изолированных eval используй `--models`.
2. Примени миграции, прогони идемпотентный сид («Сканер подписок» + `M01`) и запусти сервер **из папки `backend/`**:
   ```powershell
   Push-Location backend
   .\.venv\Scripts\alembic.exe upgrade head
   .\.venv\Scripts\python.exe -m app.seed
   .\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --workers 1
   ```
3. Во втором терминале из корня репозитория (пока `uvicorn` запущен) прогони сенсоры:
   - `.\backend\.venv\Scripts\ruff.exe format --check backend`
   - `.\backend\.venv\Scripts\ruff.exe check backend`
   - `.\backend\.venv\Scripts\mypy.exe --config-file backend\pyproject.toml backend\app backend\scripts\load_test_3_accounts.py backend\scripts\run_evals.py`
   - `.\backend\.venv\Scripts\pytest.exe backend\tests -q` (`250 passed`, включает периметр безопасности этапа 4, лестницу подсказок `SMARTER` с ограничением 1 вопроса на Ступенях 1–3, «Подтверждённый вклад» `ArtifactVersionInfo`, серверный `review_trigger` в `OverviewModuleOut`, персональный recap `GET /api/v1/projects/{project_id}/recap` без утечки черновиков, проектный поиск `GET /api/v1/search?project_id=...` по `sprint`/`review` с `snippet`/`field_key` и `404` изоляцией, секцию передачи внешнему агенту и приёмки в `agent-brief`, поля проверки обещаний ретроспективы `ReviewImprovementItem` с изоляцией `verified_in_review_id` внутри проекта и метаданные `build_sha`/`llm_model` в `/health` и `/admin/metrics`)
   - `.\backend\.venv\Scripts\python.exe backend\scripts\run_evals.py --provider mock --cases E01,E02,E03,E04,E05,E06,E07,E08,E11,E12`
   - `hurl --test backend\tests\smoke.hurl` (`20/20`) + `alembic upgrade head && alembic check` + `.\scripts\check-scope.ps1`
