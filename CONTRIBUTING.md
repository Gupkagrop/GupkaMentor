# Как участвовать в разработке GupkaMentor

> [!NOTE]
> Краткий гайд по локальной разработке и отправке изменений. Правила для ИИ-агентов находятся в [AGENTS.md](AGENTS.md).

## Рабочий процесс

1. Сделайте форк или создайте отдельную ветку от `main`.
2. Вносите сфокусированные изменения, сохраняя обратную совместимость контракта [`contracts/openapi.json`](contracts/openapi.json).
3. Перед открытием Pull Request в `main` убедитесь, что локальные проверки проходят без ошибок.
4. Не коммитьте секреты (`.env`, ключи, `*.sqlite`, ПДн) — подробности в [SECURITY.md](SECURITY.md).

## Локальные проверки

**Backend (`backend/`):**

```powershell
Push-Location backend
.\.venv\Scripts\ruff.exe format --check .
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\mypy.exe app scripts/load_test_3_accounts.py scripts/run_evals.py
.\.venv\Scripts\python.exe -m pytest -q -x
Pop-Location
```

**Frontend (`frontend/`):**

```powershell
Push-Location frontend
npm ci
npm run build
node --test tests/*.test.mjs
Pop-Location
```

## Сообщения коммитов

Используйте Conventional Commits на русском языке:

- `feat: ...` — новая функциональность
- `fix: ...` — исправление ошибки
- `docs: ...` — документация
- `refactor: ...` — рефакторинг без изменения поведения
- `test: ...` — тесты
- `chore: ...` — инфраструктура и зависимости
