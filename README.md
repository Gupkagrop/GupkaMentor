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
| **Сквозные функции** | ИИ-тренер (`10` режимов, `3` стиля) · Поиск · Импорт/Экспорт | Поиск `Ctrl+K`, импорт `.md/.txt/.pdf/.docx`, серверный экспорт `markdown/json/zip` и PDF, `6` read-tools (`0 PII`, `SQLite FTS5`), `project_memory`, SSE-стриминг и опциональный BYOK |
| **Модульная платформа и свободный чат** | `AppShell` · `/chat` · Адаптив и тач-эргономика | Боковое меню на десктопе и нижний бар на телефоне, личный многотредовый ИИ-чат `/chat` с безопасным Markdown, вложениями `.md/.txt/.pdf/.docx` (с маскировкой ПДн) и опциональным read-only контекстом проекта, планшетный slide-over drawer ИИ-тренера и тач-управление без мыши, декларативное подключение новых модулей по [docs/extending-gupkamentor.md](docs/extending-gupkamentor.md) |

Также доступны модерация аккаунтов (`ADMIN_USER_IDS`), подтверждение почты и сброс пароля через Resend, объявления и [руководство по развёртыванию на VPS за Caddy или Nginx](deploy/README.md).

### Рабочий центр и обновление базы

После входа открывается `/dashboard`. Здесь можно продолжить работу с последним проектом, отфильтровать назначенные задачи и изменить их статус. Избранное общее для аккаунта. Быстрые переходы и свёрнутые группы настраиваются отдельно для телефона и компьютера. Canvas автоматически показывает историю проекта. Перестановка карточек действует до перезагрузки.

В репозитории вместе хранятся клиент, сервер и [контракт OpenAPI 0.1.0](contracts/openapi.json) со 132 операциями. При обновлении с версии 0012 примените миграции 0013–0017 командой `alembic upgrade head` из каталога `backend` в окружении проекта. Текущая ревизия — `0017_registration_invitations`.

Свободный чат показывает ответ по мере поступления текста от модели. Время ожидания появляется через три секунды. Во время генерации можно нажать «Остановить». В истории остаётся только завершённый ответ. Наставник показывает этапы работы и публикует результат после проверки. При перегрузке модели кнопка показывает, сколько ждать до ручного повтора.

В разделе метрик администратора доступны ошибки, исправления, время до первого фрагмента и общая задержка P95 по провайдерам. Окно охватывает до 200 вызовов на настроенную модель с момента запуска процесса. Подробности и ограничения описаны в [контракте ИИ](contracts/backend-ai.md#мониторинг-вызовов).

Для выделенного Linux VPS используйте [инструкцию и команды установки](deploy/README.md) и [deploy/vps.py](deploy/vps.py). Поддерживаются установка, выпуск из Git, безопасный откат при совместимой схеме, восстановление из снимка по явному запросу и ежедневная проверка копий. Состояние диска и последней копии доступно в «Администрирование → Система». Для оповещений о сбоях задайте HTTPS-вебхук на сервере.

Уведомления и обращения доступны в `/notifications`, управление системой — в `/admin` для администраторов. Публичная витрина `/share/:token` открывается без передачи токена аккаунта. Состояние обслуживания приходит вместе со счётчиком уведомлений. При повторе запроса после обрыва ответа чат сохраняет идентификатор отправки по контракту `contracts/backend-ai.md` из B5.1.

### Лимиты и модели ИИ

По умолчанию у аккаунта **50 ходов в сутки** суммарно на чат и наставника. Общий предел для всех аккаунтов — **600 ходов в сутки**. Счётчик сбрасывается в полночь по Екатеринбургу (UTC+5). Один ход наставника может потребовать нескольких запросов к модели. Запущенные генерации и ошибки после обращения к модели тоже учитываются. `mock` и персональные ключи BYOK исключены из этой квоты.

| Ограничение | Значение по умолчанию |
|---|---|
| Одно сообщение в чате или у наставника, включая автосохранение | 16 000 символов |
| Вход наставника вместе с инструкциями, историей и данными проекта | 64 000 символов |
| История чата в контексте модели | До 20 последних сообщений в пределах 64 000 символов |
| Один ответ модели, включая структурированные данные | 4096 токенов (`LLM_MAX_TOKENS`) |
| Текстовое поле ответа наставника | До 16 000 символов |

При нехватке места чат исключает старые реплики только из запроса к модели. История остаётся в базе. Файлы в чате учитываются отдельно, до трёх по 40 000 извлечённых символов. У самой модели может быть более короткое окно контекста.

В разделе «Админ → ИИ и квоты» можно изменить суточные лимиты. Как применить их на существующем сервере, описано в [инструкции развёртывания](deploy/README.md).

Сайт в режиме «Авто» начинает с Cloud.ru (`GigaChat/GigaChat-4-708B-A41`). При подходящей ошибке до начала ответа резервный маршрут использует OpenRouter (`openrouter/free`). Для локальной разработки по умолчанию используется `mock`.

В настройках аккаунта, чате и панели наставника откройте «Модель ИИ». Можно оставить режим «Авто», выбрать опубликованную модель сайта или нажать «Подключить свой API». Для личного подключения укажите HTTPS-адрес OpenAI-совместимого API и ключ, загрузите список моделей или введите ID вручную. Браузер сохраняет подключения, ключи и выбор модели для вашего аккаунта после перезагрузки и повторного входа. Сервер получает личный ключ только для выполнения запроса и его не сохраняет. Чтобы стереть данные подключения из браузера, нажмите «Удалить подключение». Удаление активного подключения возвращает режим «Авто». При сбое личного API вернитесь к модели сайта вручную.

В разделе «Админ → Провайдеры ИИ» можно добавить HTTPS-провайдера, заполнить его каталог, выбрать основную и резервные модели и открыть модели для ручного выбора. У каждой модели можно задать лимиты входа и ответа и проверить её коротким запросом. Настройки применяются со следующего запроса. Для серверных ключей добавленных провайдеров используйте [отдельный ключ шифрования](deploy/README.md#провайдеры-и-модели-ии).

## Стиль интерфейса

**[Лендинг GupkaMentor](frontend/src/landing/LandingPage.tsx) на маршруте `/` — обязательный визуальный эталон всего продукта.** Для новых и обновляемых экранов используйте его светлую и тёмную темы, типографику, кнопки и правила движения. Для рабочих панелей ориентируйтесь на [интерактивное демо](frontend/src/landing/InteractiveWorkspaceDemo.tsx).

Все экраны продукта (лендинг, вход, кабинет, рабочее пространство, `/chat`, админка и страницы ошибок) переведены на единую дизайн-систему `GupkaMentor` (`Light #f5f5f2` / `Dark #151513`, токены `--gm-*`, тема в функциональном cookie `gm_theme` без FOUC). Подробности и правила приёмки описаны в [DESIGN.md](DESIGN.md).

## Архитектура и стек

```mermaid
flowchart LR
    Client["Браузер"] --> Proxy["Caddy / Nginx (HTTPS)"]
    Proxy --> App["FastAPI (single-process: /api/v1 + frontend/dist)"]
    App --> DB[("SQLite WAL (Alembic)")]
    App --> LLM["LLM Gateway (Mock / OpenRouter / Cloud.ru / Extra OpenAI-compat)"]
```

| Слой | Технологии |
|---|---|
| **Frontend** | `React 19`, `TypeScript 5.9` (`strict`), `Vite 7`, `@fontsource/inter`, `@fontsource/eb-garamond`, `@fontsource/ibm-plex-mono`, `lucide-react`, `motion`, Vanilla CSS, модульная оболочка `AppShell` + `toolRegistry` + `/chat` ([DESIGN.md](DESIGN.md)) |
| **Backend & Serving** | `Python 3.12+`, `FastAPI`, `Pydantic v2`, `SQLAlchemy 2.x (async)`, `SQLite WAL` + `Alembic`, `JWT` + `Argon2`, раздача `frontend/dist` и security headers из одного процесса |
| **ИИ-контур** | Модульный `AgentRunner v2` (`policies`, `guardrails`, `repair`, `memory`, `tools`, `events`), `6` read-tools (`0 PII`, `SQLite FTS5`), SSE (`EventSourceResponse`), гибридный BYOK (SSRF/IP pinning), OpenAI-совместимый шлюз (`mock`, `openrouter`, `cloudru`, `LLM_EXTRA_PROVIDERS_JSON`), [contracts/backend-ai.md](contracts/backend-ai.md) |
| **Качество и деплой** | `ruff`, `mypy --strict`, `pytest`, `node --test`, нативный `systemd` + Caddy / Nginx ([deploy/](deploy/)) |

## Ветки

`main` содержит принятую версию. Новые изменения готовятся в `dev`. GitHub Actions проверяет push и pull request в обе ветки, включая браузерный тест SSE в Chrome на синтетических данных. Перед слиянием в `main` выполните проверки из раздела «Проверки и качество».

## Быстрый старт

### Режим разработки (два dev-сервера)

Скопируйте `backend/.env.example` в `backend/.env` и задайте уникальный `JWT_SECRET` (минимум 32 байта). Для локальной работы без внешних ключей оставьте `LLM_PROVIDER=mock`.

```powershell
# 1. Backend (http://127.0.0.1:8000)
uv venv backend\.venv --python 3.12
uv pip install --python backend\.venv\Scripts\python.exe -r backend\requirements-dev.txt
Push-Location backend
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m app.seed
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --workers 1
Pop-Location

# 2. Frontend (http://127.0.0.1:5173, проксирует /api -> :8000)
Push-Location frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173
Pop-Location
```

Swagger UI (в режиме `LLM_ENV=dev`): `http://127.0.0.1:8000/docs`.  
Демо-аккаунт сида: `demo@gupkamentor.local` / `DemoPass123!`.

### Single-process сборка (как в production)

Если собрана директория `frontend/dist` (или задан `FRONTEND_DIST_DIR`), FastAPI автоматически раздаёт SPA, SEO-файлы, иконки и заголовки безопасности на одном порту:

```powershell
Push-Location frontend; npm ci; npm run build; Pop-Location
Push-Location backend
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --workers 1
Pop-Location
```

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

## Структура проекта

```text
GupkaMentor/
├── .agents/skills/       # Проектные скилы агентов и реестр SOURCES.md
├── backend/              # FastAPI, SQLAlchemy async, Alembic, AgentRunner, LLM Gateway, раздача dist, тесты
│   └── data/prompts/     # Версионированные системные и режимные промпты
├── contracts/            # OpenAPI-схема (openapi.json) и контракт backend ↔ AI
├── deploy/               # Скрипты установки, обновления, отката, мониторинга и бэкапов VPS
├── docs/                 # Руководство по добавлению новых модулей (extending-gupkamentor.md)
├── frontend/             # React 19 + TypeScript + Vite SPA, публичные SEO-страницы и тесты
├── AGENTS.md             # Компактная карта команд и правил для ИИ-агентов
├── DESIGN.md             # Визуальная система и дизайн-токены
└── TASK.md               # Текущее состояние и 5-этапная дорожная карта продукта
```

## Лицензия

Проект распространяется под лицензией [MIT](LICENSE).
