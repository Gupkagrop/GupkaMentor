<div align="center">

# 🎓 GupkaMentor

**AI-native PDLC-тренер и рабочее пространство для продуктовых команд: от ИКР и исследований до бэклога и спринтов с ИИ-агентами.**

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?style=flat-square&logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?style=flat-square&logo=react&logoColor=111827)
![TypeScript](https://img.shields.io/badge/TypeScript-5.9_strict-3178C6?style=flat-square&logo=typescript&logoColor=white)
![Vite](https://img.shields.io/badge/Vite-7-646CFF?style=flat-square&logo=vite&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green?style=flat-square)

</div>

---

## О проекте

**GupkaMentor** объединяет структурированный маршрут разработки продукта (PDLC) и встроенного ИИ-наставника по принципу **Human-in-the-Loop (HITL)**: агент опирается на загруженные материалы с дословным цитированием, задаёт наводящие вопросы и предлагает черновики правок, которые команда подтверждает вручную (`409 DRAFT_STALE` при конфликте версий).

## Возможности и маршрут PDLC

| Этап | Модули и инструменты | Ключевые возможности |
|---|---|---|
| **Старт и обзор** | Аккаунты · Команды `5–7` чел. · Онбординг · Обзор | Приглашения по ссылке, демопроект, `needs_review`, персональный `recap` |
| **Исследование** | ИКР · План (`6` секций) · Проведение и синтез | Эвристика ИКР, `materials`, `research_analysis` с дословными цитатами |
| **Проектирование** | SMARTER · Lean Canvas (`9` блоков) · USM | 4-ступенчатая лестница, сборка Canvas с ИИ, `ImpactMap` |
| **Разработка** | Бэклог (`AgentBrief`) · Спринты · Daily / Demo / Retro | `result_url` + медиана `cycle_time`, ёмкость спринта, проверка обещаний Retro |
| **Сквозные функции** | ИИ-тренер (`10` режимов, `3` стиля) · Поиск · Экспорт | Поиск `Ctrl+K`, `DecisionTrail`, экспорт решения `.md` и PDF, `5` read-tools (`0 PII`) |

Дополнительно встроены: модерация аккаунтов (`ADMIN_USER_IDS`), подтверждение почты и сброс пароля через Resend, объявления, светлая дизайн-система ([DESIGN.md](DESIGN.md)) и конфигурация production-деплоя в Docker + Caddy ([deploy/README.md](deploy/README.md)).

## Архитектура и стек

```mermaid
flowchart LR
    UI["React 19 + TypeScript (Vite SPA)"] -->|"REST API /api/v1 (JSON + JWT)"| API["FastAPI Backend"]
    API --> DB[("SQLite WAL (Alembic)")]
    API --> LLM["LLM Gateway (Mock / GigaChat / Cloud.ru / OpenRouter)"]
```

| Слой | Технологии |
|---|---|
| **Frontend** | `React 19`, `TypeScript 5.9` (`strict`), `Vite 7`, `@fontsource/inter`, Vanilla CSS ([DESIGN.md](DESIGN.md)) |
| **Backend** | `Python 3.12+`, `FastAPI`, `Pydantic v2`, `SQLAlchemy 2.x (async)`, `SQLite WAL` + `Alembic`, `JWT` + `Argon2` |
| **ИИ-контур** | `AgentRunner`, `5` read-tools (`0 PII`), цепочка провайдеров (`mock`, `GigaChat`, `Cloud.ru`, `OpenRouter`), [contracts/backend-ai.md](contracts/backend-ai.md) |
| **Качество и деплой** | `ruff`, `mypy --strict`, `pytest`, `node --test`, `Hurl`, Docker + Caddy ([deploy/](deploy/)) |

## Быстрый старт

### 1. Backend (`http://127.0.0.1:8000`)

Скопируйте `backend/.env.example` в `backend/.env` и задайте уникальный `JWT_SECRET` (минимум 32 байта). Для локального запуска без внешних API-ключей используйте `LLM_PROVIDER=mock`.

```powershell
uv venv backend\.venv --python 3.12
uv pip install --python backend\.venv\Scripts\python.exe -r backend\requirements-dev.txt
Push-Location backend
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m app.seed
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --workers 1
Pop-Location
```

Swagger UI (в режиме `LLM_ENV=dev`): `http://127.0.0.1:8000/docs`.  
Демо-аккаунт сида: `demo@gupkamentor.local` / `DemoPass123!`.

### 2. Frontend (`http://127.0.0.1:5173`)

```powershell
Push-Location frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173
Pop-Location
```

Vite проксирует `/api` на `http://127.0.0.1:8000` (таймаут 90 с).

## Проверки и качество

```powershell
# Backend
Push-Location backend
.\.venv\Scripts\ruff.exe format --check .
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\mypy.exe app scripts/load_test_3_accounts.py scripts/run_evals.py
.\.venv\Scripts\python.exe -m pytest -q -x
Pop-Location

# Frontend
Push-Location frontend
npm run build
node --test tests/*.test.mjs
Pop-Location
```

Оценка качества ИИ-тренера и рубрики `R1–R5` находятся в [ai/rubrics-r1-r5.md](ai/rubrics-r1-r5.md) и [docs/product/trainer-quality-passport.md](docs/product/trainer-quality-passport.md).

## Структура проекта

```text
GupkaMentor/
├── ai/                   # Рубрики оценки ИИ-тренера (R1–R5)
├── backend/              # FastAPI, SQLAlchemy async, Alembic, AgentRunner, LLM Gateway, тесты
│   └── data/prompts/     # Версионированные системные и режимные промпты
├── contracts/            # OpenAPI-схема (openapi.json) и контракт backend ↔ AI
├── deploy/               # Dockerfile, docker-compose.yml, Caddyfile и гайд по VPS-деплою
├── docs/                 # Архитектурные решения (ADR) и паспорт качества тренера
├── frontend/             # React 19 + TypeScript + Vite SPA, публичные SEO-страницы и тесты
├── AGENTS.md             # Компактная карта команд и правил для ИИ-агентов
├── DESIGN.md             # Визуальная система и дизайн-токены
└── TASK.md               # Текущее состояние и бэклог развития продукта
```

## Лицензия

Проект распространяется под лицензией [MIT](LICENSE).
