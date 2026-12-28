# Контракт: сервер ↔ ИИ-тренер

> [!NOTE]
> Единый контракт взаимодействия модульного `AgentRunner v2` (`policies`, `guardrails`, `repair`, `memory`, `tools`, `events`) с OpenAI-совместимыми ИИ-провайдерами (`mock`, `openrouter`, `cloudru`, `LLM_EXTRA_PROVIDERS_JSON`, гибридный BYOK), 10 режимов PDLC, 3 стилей работы тренера, 6 read-tools (`0 PII`, включая `SQLite FTS5` `search_materials`), `project_memory`, SSE-стриминга, JSON-конверта, HITL и eval-реестра `E01–E13`.

## 1. Провайдеры и подключение к модели

В режиме SMARTER для явной просьбы сформировать семь полей с числовыми условиями без выбранного поля и прикреплённых материалов возможен прямой синтез. При упоминании материалов, исследования, файла или кода источника сохраняется путь с инструментами чтения. Валидация, исправление результата, ограничения по времени, подтверждение и проверка версии артефакта остаются общими. [Регрессионные сценарии](../docs/qa-retest.md).

Окружение задаёт доступных серверных провайдеров при запуске. `LLM_PROVIDER_CHAIN` задаёт порядок по умолчанию, а сохранённая политика из админки определяет порядок `Авто` для следующих запросов.

1. **`openrouter` (OpenAI-совместимый REST `https://openrouter.ai/api/v1`):**
   - Модель по умолчанию: `OPENROUTER_MODEL=openrouter/free`; ключ: `OPENROUTER_API_KEY`; лимит параллельности: `OPENROUTER_MAX_CONCURRENCY` (дефолт `4`).
   - Поддерживает опциональные заголовки `OPENROUTER_SITE_URL` и `OPENROUTER_APP_TITLE` (`GupkaMentor`).
2. **`cloudru` (OpenAI-совместимый REST `https://foundation-models.api.cloud.ru/v1`):**
   - Модель по умолчанию: `CLOUDRU_MODEL=GigaChat/GigaChat-4-708B-A41`; ключ: `CLOUDRU_API_KEY`; лимит параллельности: `CLOUDRU_MAX_CONCURRENCY` (дефолт `4`).
3. **`LLM_EXTRA_PROVIDERS_JSON` (расширение без правки кода):**
   - JSON-массив объектов `{id, base_url, api_key, model, max_concurrency, headers}` для подключения любых дополнительных OpenAI-совместимых endpoint'ов.
   - Идентификаторы встроенных провайдеров (`mock`, `cloudru`, `openrouter`) зарезервированы и не могут быть перезаписаны.
4. **`mock`:** детерминированный сценарный адаптер для локальной разработки, `pytest`, `run_evals.py` и `run_quality_passport.py`.

Общие параметры адаптера `OpenAICompatibleProvider` (`backend/app/llm/openai_compat.py`):
- Изолированный `asyncio.Semaphore` на каждый провайдер (БД/валидация выполняются вне семафора); опциональный флаг `LLM_USE_JSON_SCHEMA=false`.
- Нативный tool calling: Шаг 1 (`function_call="auto"`, неизменный `messages[0]`), Шаг 2 (результаты инструментов в nonce-обёртке, `function_call="none"`), при ошибке — шаги ремонта.
- Единый таймаут хода `LLM_TURN_DEADLINE_S = 60` и ожидание в очереди `LLM_QUEUE_WAIT_CAP_S = 10.0`.

## 2. Промпты (SSOT) и входной контекст на ход

- **SSOT промптов v2.1:** [backend/data/prompts/](../backend/data/prompts/) (загружаются `app/llm/prompts.py`). `messages[0]` (`system-v2.1.txt`) строго неизменен для кэша префикса; динамические инструкции, стиль и данные передаются вне `messages[0]` внутри nonce-разделителей `<<<UNTRUSTED_DATA_<nonce> ...>>>`.
- **Общие диалоги проекта:** видны всем участникам `project_members` (`author_user_id` у каждого сообщения); «Новый диалог» создаётся лениво через `POST /projects/{id}/dialogs/first-message` (`BEGIN IMMEDIATE`); контекст принадлежит ходу (`mode`, `style`, `active_field?`, `target_id?`, `material_ids?`), завершённые сообщения в истории помечаются `[mode=...]`.
- **Стили тренера (`style`):** `"autonomous" | "coach" | "consultant"` (дефолт `"coach"`, сохраняется в `WorkspaceState.trainer_style`). `consultant` детерминированно обнуляет `draft = null`; `autonomous` сразу собирает черновик (пропускает 4-ступенчатую лестницу `SMARTER`, поддерживает полную сборку `Canvas` и `Story Map`).
- **Контекст хода:** `project`, `current_artifact`/`target_state` (`version`), `related_artifacts_summary`, лёгкий каталог `available_materials` (`code`, `title`, `kind`, `status`, `chars` — **без полных текстов**), до `12` сообщений `history` и `user_message` (`<= 16 000` символов, входной бюджет `MAX_INPUT_BUDGET_CHARS = 64_000`).
- **5 read-tools (`0 PII`, nonce-обёртка):** `get_materials(source_ids, max_chars_per_source)` (с фиксацией точного текстового среза `slice`), `get_artifact(stage)`, `get_project_overview()`, `list_backlog()`, `get_sprint(sprint_id?)`.
- **Дополнительный FTS5 read-tool (`0 PII`):** `search_materials(query, limit?, kind?, status?)` — полнотекстовый поиск в standalone `SQLite FTS5` (`materials_fts` с нормализацией `ё→е` и защищённым префиксным `MATCH`), изолирован по `project_id`, в `research_analysis` ограничен `status='conducted'`; **не** добавляет коды в `read_source_codes`/`read_source_slices` (для цитирования модель вызывает `get_materials`, и `AgentRunner` оставляет `function_call='auto'` на шаг после первого успешного `search_materials`).
- **Долговременная память и компакция:** таблица `project_memory` (`GET/POST/DELETE /api/v1/projects/{id}/memory`) и детерминированное сжатие ходов старше последних `6` пар (`compact_older_history`, до `30` пар в выборке); оба блока передаются внутри nonce-обёртки, сканируются `scan_untrusted_inputs` и усекаются в `enforce_input_budget` до `read_source_slices`.

## 3. Единый JSON-конверт и правила валидации

Модель возвращает ровно один JSON-объект вида:

```json
{
  "mode": "smarter",
  "reply": "Предлагаю два показателя: точность и скорость обработки.",
  "questions": ["На скольких тестовых выписках проверите точность до защиты?"],
  "quick_replies": ["Уточнить значения", "Перейти к критерию A"],
  "cited_source_ids": [],
  "evidence_quotes": [],
  "draft": {
    "artifact_type": "smarter",
    "target_kind": "artifact",
    "target_id": null,
    "scope": "field",
    "target_field": "measurable",
    "target_label": "M — Измеримость",
    "summary": "Два измеримых показателя качества MVP",
    "patch": { "measurable": "Точность >= 90%, обработка <= 1 мин." }
  }
}
```

- **Инварианты ответа:** `mode` совпадает с запросом (`general` всегда `draft: null`); `questions <= 3`, `quick_replies <= 3`; внешние невалидированные поля/URL/утечки `turn_nonce` или `functions_state_id` блокируются Output Guard (`422 LLM_REFUSED` / `502 OUTPUT_SECURITY_VIOLATION`), включая битые/trailing/многоблочные ответы в `parser.py`.
- **Цитаты и источники (`slice`):** каждый `cited_source_id` обязан быть прочитан в этом ходе (`400 SOURCE_NOT_IN_PROJECT` иначе); `evidence_quotes[].quote` проверяется строго как подстрока фактически переданного модели текстового среза (Unicode NFC + нормализация пробелов/переносов, **без** нечёткого матчинга и `ё↔е`).
- **Парсер и мягкое лечение (`parser.py`):** извлекает единый корневой JSON, убирает висячие запятые вне строк, дозакрывает `1–2` пропущенных `}` на EOF и перед запятой при сбое `Expecting property name` (`_decode_with_healing`), а для `research_analysis` узко нормализует `hypothesis_verdicts[].evidence` (`[]` → `""`, `list`/`dict`) и `next_actions` из простого `dict` без ослабления схемы и slice-проверок.
- **Multi-target HITL (`POST /drafts/{id}/apply`):**
  - `artifact`: `base_revisions_json = {"artifact": N}`; diff-гард сохранности соседних элементов в списках; канон `story_map` = `roles -> goals -> tasks`; `scope="full"` задаёт `target_field/target_label = null` (исключения: `canvas` с `target_label="Lean Canvas (все 9 блоков)"`, `story_map` с `target_label="User Story Map"`). После применения `DraftOut.applied_version` возвращает подтверждённый номер созданной версии из `applied_ref_json.artifact_version` (работает и при повторном чтении диалога). Для отмены первого применения (`base == 0`) `POST /api/v1/projects/{id}/artifacts/{module}/versions/0/restore` (с `expected_version`) безопасно создаёт новую пустую версию `not_started` (`source="restore"`) без удаления истории; при несовпадении версии возвращает `409 ARTIFACT_VERSION_CONFLICT`. `GET .../versions/{version}` по-прежнему принимает только `version >= 1`.
  - `backlog`: `scope="full"`, `operation="upsert_items"`, `base_revisions_json = {"backlog_version": V, "items": {id: ver}}`, предупреждения о дублях `title`, `executor: "human"|"agent"`.
  - `sprint`: `base_revisions_json = {"sprint": V, "backlog_version": B}`, проверка ёмкости `SPRINT_CAPACITY_EXCEEDED`. Пустой список участников от модели сохраняет ранее назначенные часы. При обновлении спринта с участниками заметка модели не заменяет сохранённый текст. Для сводки используются числовые поля итогового спринта.
  - Метрики провайдеров в админке включают `queue_p95_ms` (время в очереди за отдельную попытку), `fallback_attempts` (попытки перехода на следующую модель), `first_text_p95_ms` и `p95_ms` в окне до 200 вызовов на пару провайдер/модель.
  - `team_review`: `base_revisions_json = {"team_review": V}` (`daily | demo | retro`, улучшения с `status`/`outcome_note`/`verified_in_review_id`).
  - Конфликты версий на любом типе черновика возвращают унифицированный `409 DRAFT_STALE` (`details: {base_revisions, current_revisions}`) в транзакции `BEGIN IMMEDIATE` с повторной проверкой `project_members`.
- **Наблюдаемость:** `agent_runs` и безопасные `agent_steps` (`label_ru`, `tool_name`, `source_codes`, `duration_ms`, `status`, `draft_id`) в `messages.meta_json`.

## 4. 10 режимов тренера (`mode`)

| Режим | Назначение |
|---|---|
| `general` | Стартовый чат: идея, PDLC, ответы по методикам (`draft: null`) |
| `ikr` | 3 уровня ИКР + воронка ИКР |
| `research_plan` | 6 секций плана исследования (`confirmed_ikr` передаётся с сервера) |
| `research_analysis` | Материалы (`Mxx`/`Rxx`) + синтез выводов, вердиктов гипотез и следующих шагов |
| `smarter` | 7 критериев `S, M, A, R, T, E, R` + `final_statement` |
| `canvas` | 9 блоков Lean Canvas как списки `{id, text}` |
| `story_map` | User Story Map: `roles -> goals -> tasks` |
| `backlog` | Бэклог: задачи `human|agent`, `AgentBrief`, `upsert_items` |
| `sprint` | Спринты: цели, доступность команды, `sprint_items`, план с ИИ-агентами, DoD |
| `team_review` | Daily, Demo, Retro: прогресс, блокеры, обратная связь, шаги улучшения |

## 5. Таймауты, лимиты и eval-контур

- **Таймауты и бюджет:** `LLM_TURN_DEADLINE_S = 60`, `LLM_MAX_TOKENS = 4096`, `MAX_MODEL_REQUESTS = 4` (первый успешный вызов `search_materials` и полный `canvas` допускают `+1` шаг до `5`), `MAX_JSON_REPAIR_ATTEMPTS = 2` (`MIN_NEXT_CALL_REMAINING_S = 20.0` для tool-вызова, `MIN_REPAIR_REMAINING_S = 10.0` для ремонта; в ремонте выводятся `loc (err_type)` и подсказки `string_type`/`extra_forbidden`; при нехватке бюджета в первую очередь сжимаются длинные прошлые ответы ассистента до усечения срезов цитат). Клиент `frontend` ждёт `>= 75 с`, Caddy/Nginx `>= 90 с`.
- **Дневные квоты ИИ (UTC+5, B3):** единица квоты — **1 ход** (1 запуск тренера `agent_runs` или 1 сообщение `/chat` в `chat_llm_runs`); сброс по суткам **UTC+5** (`Asia/Yekaterinburg`). Провайдер `mock` и персональные ключи `BYOK` исключены из общей квоты. По умолчанию действуют 50 ходов на аккаунт и 600 на весь сервис в сутки. Ограничение `LLM_MAX_TOKENS` применяется к каждому запросу модели в чате и наставнике. В квоту входят также незавершённые ходы и ошибки после начала вызовов модели. Персональный и глобальный пределы по умолчанию переопределяются через `app_runtime_settings` с fallback на `.env` (`daily_turn_limit_per_user`, `daily_turn_limit_global`); персональный override администратора в `users.daily_ai_limit_override` поддерживает `null` (наследует общий лимит), `-1` (безлимит) и `1..10000`. При превышении возвращается унифицированный код **`AI_DAILY_QUOTA_EXCEEDED`** (HTTP `429` и SSE `event: error` в обоих allowlist'ах `_SAFE_SSE_STATUS_CODES` и `_SAFE_SSE_CODES`; прежний код `LLM_BUDGET_EXCEEDED` заменён).
- **Защита от гонок:** ключ идемпотентности `(dialog_id, author_user_id, client_message_id)` (`409 CLIENT_MESSAGE_ID_CONFLICT`); не более `1 running` на `dialog_id` (`409 GENERATION_IN_PROGRESS` → polling 2 с; конкурирующий ход → `429 LLM_BUSY` с `Retry-After`).
- **Отмена при разрыве (B5):** общая утилита `backend/app/api/disconnect.py` (`DISCONNECT_POLL_INTERVAL_S = 0.25`). На non-stream POST тренера и `/chat` разрыв соединения отменяет активную задачу и возвращает `499 LLM_CANCELLED`. На SSE-потоках тренера и `/chat` проверка `is_disconnected` выполняется **до** запуска LLM-задачи (при раннем обрыве модель не вызывается) и периодически во время ожидания очереди (при обрыве задача отменяется, событие `done` не отправляется).
- **Оценка качества:** [backend/scripts/run_evals.py](../backend/scripts/run_evals.py) (`E01–E08, E11–E33`: все 10 режимов, переключение контекста, конкурентность команды, `project_memory`, FTS5 `search_materials` и SSE-стриминг) и [backend/scripts/run_quality_passport.py](../backend/scripts/run_quality_passport.py).
- **SSE-стриминг и гибридный BYOK (реализовано на Этапе 2):**
  - Эндпоинты `POST /api/v1/projects/{id}/dialogs/{dialog_id}/messages/stream` и `POST /api/v1/projects/{id}/dialogs/first-message/stream` на базе нативного `fastapi.sse.EventSourceResponse` (`Cache-Control: no-cache, no-store, no-transform`, `X-Accel-Buffering: no`, keepalive-ping `15s`). Стримят только очищенные события `status` (`thinking | tool_call | synthesizing | repairing`) и `step` (`step_started | tool_result` только для зарегистрированных инструментов), терминальный `done` с полным `SendMessageResponse` отправляется **строго после** валидации Output Guard и сохранения в БД; ошибки идут безопасным `event: error`.
  - `GET /api/v1/llm/config` возвращает активный маршрут «Авто», опубликованные модели и режим доступа BYOK. Чтобы выбрать конкретную опубликованную модель, передайте её `id` в `X-LLM-Site-Model`. Без заголовка используется «Авто». Явный выбор и личный провайдер выполняются без автоматического резерва; при удалении опубликованной модели API отвечает `409 LLM_MODEL_NOT_AVAILABLE`.
  - Для BYOK используются заголовки `X-LLM-Api-Key`, `X-LLM-Model`, `X-LLM-Base-Url`. `POST /api/v1/llm/byok/models` загружает модельный каталог провайдера по этим реквизитам без генерации. Режим включает `BYOK_ENABLED`, доступ к публичным доменам включает `BYOK_ALLOW_PUBLIC_HOSTS`. Иначе применяется `BYOK_ALLOWED_HOSTS`. Сайт не сохраняет личные ключи. Для HTTPS на порту 443 действуют отключение редиректов и прокси, запрет IP-литералов и неглобальных адресов, закрепление проверенного IP с сохранением SNI/TLS. Личные генерации изолированы от серверных провайдеров.
  - Админ управляет каталогом и политикой через `/api/v1/admin/llm`. Добавленные серверные ключи шифруются Fernet с отдельным `LLM_CREDENTIALS_KEY`. DTO не возвращают ключи. Настройки сохраняются в `app_runtime_settings`, изменения записываются в журнал аудита и применяются к новым ходам, включая SSE.
  - `PUT /api/v1/admin/llm/limits` задаёт лимиты выбранной модели. Вход проверяется до обращения к провайдеру по консервативной оценке сериализованного контекста, с инструментами и схемой ответа. При превышении возвращается `LLM_INPUT_LIMIT_EXCEEDED` (HTTP 422), а «Авто» может попробовать резерв. Выход ограничивается меньшим из лимита модели и `LLM_MAX_TOKENS`. `POST /api/v1/admin/llm/check` проверяет один выбранный маршрут без резерва служебным запросом с этими же настройками. Ответ содержит задержку и счётчики токенов, если они доступны.

## 6. Автономный личный ИИ-чат (`/api/v1/chat`)

- **Назначение и маршруты:** изолированные от PDLC-диалогов таблицы `chat_threads` и `chat_messages` (миграция `0012_standalone_chat`), телеметрия `chat_llm_runs` (миграция `0015_admin_analytics_quotas_ops`) и пользовательские оценки `ai_feedback` (`my_rating`, миграция `0014_notifications_shares_feedback`). Десять маршрутов чата описаны в `backend/app/api/v1/chat.py` и `contracts/openapi.json`.
- **Сообщение и история.** До 16 000 символов в одном сообщении. В запрос передаются до 20 последних сообщений истории общим объёмом до 64 000 символов. Начальный ответ без вопроса исключается. Вложения и сводка проекта учитываются отдельно. Для наставника поле `reply` и автосохраняемый `trainer_draft` также ограничены 16 000 символов каждый.
- **Режим вызова модели:** прямой вызов `LLMGateway` с `function_call="none"` (свободный Markdown-ответ без PDLC JSON-конверта), общим `BYOK`, дневными квотами UTC+5 (`429 AI_DAILY_QUOTA_EXCEEDED`) и блокировкой параллельной генерации (`chat_thread_inflight` / `chat_first_message_inflight`, `409 GENERATION_IN_PROGRESS`). При ошибке или отмене первого сообщения созданный пустой тред откатывается под `asyncio.shield`.
- **Паритет устойчивости и идемпотентность (B5):**
  - `POST /threads/first-message` и `POST /threads/{thread_id}/messages` поддерживают отмену при разрыве клиента через `run_with_disconnect_cancel` (`499 LLM_CANCELLED`, статус `ChatLlmRun.status = "cancelled"`, очистка `chat_thread_inflight`).
  - В SSE свободного чата между статусами и `done` возможны события `delta` с данными `{"type":"delta","text":"фрагмент"}`. Клиент соединяет их по порядку и до завершения показывает обычный текст. Каноническое сообщение приходит в `done` после записи в БД. При отмене, ошибке и смене чата предварительный текст скрывается. После первого фрагмента автоматический повтор и переключение провайдера запрещены.
  - Адаптер запрашивает `stream=true` только для потокового чата. Читает `choices[0].delta.content`, игнорирует внутренние рассуждения, принимает финальный `finish_reason` или `[DONE]`. Максимальный размер текста 128 КиБ, служебного потока вместе с текстом 8 МиБ. Провайдер может вернуть обычный JSON или отдать весь ответ одним фрагментом. В таком случае видимый эффект посимвольной печати не гарантирован. Без переданного провайдером `usage` замер токенов может отсутствовать.
  - При `LLM_BUSY` в SSE чата и наставника событие `error` содержит `status_code=429` и `retry_after_seconds` от 1 до 60, по умолчанию 5. Интерфейс показывает обратный отсчёт. Повтор того же сообщения выполняется вручную с тем же `client_message_id`. Дневная квота и ограничение по IP обрабатываются отдельно. HTTP 200 означает открытие потока, успешный результат подтверждает только `done`.
  - `POST /threads/first-message/stream` и `POST /threads/{thread_id}/messages/stream` проверяют `is_client_disconnected` **до** старта LLM-задачи и каждые `0.25 с` в цикле ожидания SSE; allowlist ошибок `_SAFE_SSE_CODES` включает `LLM_CANCELLED` и `AI_DAILY_QUOTA_EXCEEDED`.
  - Повторный запрос с тем же `client_message_id` (и для `first-message`, и для последующих ходов) детерминированно возвращает ту же пару `(user_message, assistant_message)` без повторного вызова LLM и без создания дубликата треда (привязка хранится во внутреннем маркере `_internal` и скрывается из публичного `attachments_meta`; fallback на `created_at >= user_msg.created_at` сохранён для legacy-строк). При несовпадении `content` возвращается `409 CLIENT_MESSAGE_ID_CONFLICT`; при незавершённом ходе — `409 GENERATION_IN_PROGRESS`.
  - Поле `assistant_message.my_rating` заполняется из `ai_feedback` (`PUT /api/v1/feedback/ai`, `DELETE /api/v1/feedback/ai/chat/{message_id}`).
  - При отмене во время записи в БД (Фаза 2) `ChatLlmRun` финализируется под `asyncio.shield` как `cancelled` / `LLM_CANCELLED` (без зависания в `running`).
- **Вложения и PII:** `POST /api/v1/chat/extract` переиспользует `extract_text_from_upload` (`.md/.txt/.pdf/.docx` до `1,5 МБ`) и `redact_pii`; текст вложений передаётся в nonce-разделителях `<<<UNTRUSTED_ATTACHMENT_...>>>`.
- **Опциональный read-only контекст проекта (`linked_project_id`):** проверка членства в `project_members`; сводка `<= 12 000` символов (`redact_pii`, `<<<UNTRUSTED_PROJECT_CONTEXT_...>>>`). При отзыве доступа контекст безопасно отключается с флагом `project_access_lost: true`.

## Мониторинг вызовов

`GET /api/v1/admin/metrics` возвращает администраторам массив `providers`. По каждой паре провайдера и настроенной модели хранятся последние 200 вызовов шлюза в текущем процессе. Смена провайдера создаёт отдельный замер. Внутренние сетевые повторы одного адаптера входят в один замер. Для маршрутизатора `openrouter/free` выборка общая для маршрута. Данные не зависят от фильтра дней, сбрасываются при перезапуске и исключают mock, BYOK и отменённые вызовы.

- `attempts` и `errors` учитывают обращения и исключения шлюза. Проверка бизнес-правил и запись результата выполняются позднее.
- `repairs` учитывает обращения с активным флагом исправления ответа наставника.
- `p95_ms` включает ожидание места в очереди и работу адаптера. `first_text_p95_ms` учитывает только вызовы, где появился первый текстовый фрагмент, до передачи по сети в браузер. Без таких вызовов возвращается `null`.
- Содержимое сообщений, ключи и идентификаторы пользователя в окно не попадают.

## Проверка потока

После сборки клиента запустите в `backend` команду `python -m scripts.browser_sse` в окружении проекта с установленным Chrome и доступным через `NODE_PATH` пакетом `playwright-core` версии из `.github/workflows/ci.yml`. Скрипт создаёт временную БД и запускает локальный сервер. Тест проверяет задержку и ручной повтор, видимость начального фрагмента до разрешения завершить ответ, сохранение после перезагрузки и отмену следующего сообщения. Ключи внешних провайдеров не требуются.

## Контракт выпуска 0020

- GET и PUT `/api/v1/admin/policy` доступны администратору. Отключённый режим возвращает `FEATURE_DISABLED` (403), превышение оценочного бюджета — `AI_BUDGET_EXCEEDED` (429). Оба кода передаются и через SSE. Лимиты по числу ходов сохраняются.
- PATCH `/api/v1/projects/{project_id}/memory/{memory_id}` принимает `kind`, `content` и `expected_updated_at`. При конфликте версии возвращается 409.
- Ответ наставника содержит `model_id` при наличии сведений о модели. Контекст общего запроса «Проанализируй проект» включает выдержки из сохранённых документов в блоке недоверенных данных.
- POST обсуждения принимает необязательный UUID `client_message_id`. Повтор от того же участника в том же проекте возвращает сохранённый комментарий. Изменённое содержимое с прежним идентификатором даёт 409.
- В изолированной базе доступны 31 сценарий, включая 20 дополнительных вариантов задач на источники, отсутствие данных, два свидетельства и просьбы выполнить работу за автора. HTTP-прогон по умолчанию ограничен исходными 11 случаями. Для проверки живой модели задавайте конкретные `--cases` и используйте синтетические данные.

## Политика запросов и история с ревизии 0023

Приоритет дневного ограничения — пользователь, группа, стандарт сайта. Общий лимит применяется отдельно. В транзакции BEGIN IMMEDIATE резерв бюджета учитывает вход и выход активных запросов по верхней оценке ставок. После завершения учитывается доступная статистика. Подробности в [руководстве](../docs/team-release.md).

В автоматическом режиме при наличии альтернативы три последовательных сбоя с интервалами до 120 секунд приостанавливают выбор провайдера на 60 секунд. Состояние хранится в процессе. Повторная проверка происходит на последующих запросах. Для личного ключа переход на модель сайта требует действия пользователя.

Оба чата поддерживают постраничную загрузку и поиск по сохранённой истории. Вариант свободного диалога копирует предшествующую историю, редактируемое сообщение остаётся черновиком. Исключение материала из контекста наставника не удаляет ранее отправленные сообщения.
