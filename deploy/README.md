# Деплой GupkaMentor на Linux VPS (single-process FastAPI + Caddy/Nginx)

> [!NOTE]
> Инструкция по нативному развёртыванию, миграциям Alembic, резервному копированию SQLite WAL, откату и проверке `GupkaMentor` на Linux VPS без контейнеризации: один процесс `uvicorn --workers 1` обслуживает API (`/api/v1/*`) и собранную статику SPA (`frontend/dist`) за обратным прокси (Caddy или Nginx).

## 1. Подготовка окружения и `.env`

Требования к серверу: Python `3.12+` (`uv`), Node.js `22+` (`npm`), `sqlite3`, `systemd` и Caddy (либо Nginx + Certbot).

Создайте конфигурацию **строго вне Git** (например `/etc/gupkamentor/prod.env`, права `600`, шаблон — [backend/.env.example](../backend/.env.example)) и каталоги с явным разделением владельцев:

```bash
sudo install -d -o root -g root -m 700 /etc/gupkamentor /var/backups/gupkamentor
sudo install -d -o gupkamentor -g gupkamentor -m 750 /var/lib/gupkamentor
openssl rand -hex 32  # сгенерируйте JWT_SECRET (>= 32 байт, не change-me-*)
```

Минимальный состав `/etc/gupkamentor/prod.env`:

```dotenv
LLM_ENV=prod
LLM_PROVIDER=openrouter
# Альтернатива с автоматическим failover:
# LLM_PROVIDER_CHAIN=openrouter,cloudru
# Дополнительные OpenAI-совместимые провайдеры (JSON-массив):
# LLM_EXTRA_PROVIDERS_JSON=[{"id":"custom","base_url":"https://api.example.com/v1","api_key":"...","model":"model-id","max_concurrency":4}]

OPENROUTER_API_KEY=<ключ_OpenRouter>
OPENROUTER_MODEL=openrouter/free
# CLOUDRU_API_KEY=<ключ_Cloud_ru>
# CLOUDRU_MODEL=Qwen/Qwen3-235B-A22B-Instruct-2507

DATABASE_URL=sqlite+aiosqlite:////var/lib/gupkamentor/gupkamentor.sqlite
FRONTEND_DIST_DIR=/opt/gupkamentor/frontend/dist

JWT_SECRET=<сгенерированный_секрет_минимум_32_байта>
JWT_EXPIRE_HOURS=24
CORS_ORIGINS=https://gupkamentor.example
FORWARDED_ALLOW_IPS=127.0.0.1

REGISTRATION_INVITE_CODE=<секретный_код_команды>
# REGISTRATION_ALLOWED_EMAIL_DOMAINS=example.com
# ADMIN_USER_IDS=uuid1,uuid2
# RESEND_API_KEY=
# RESEND_FROM_EMAIL=

RATE_LIMIT_ENABLED=true
AUTH_REGISTER_RATE_LIMIT_PER_MIN=10
AUTH_LOGIN_RATE_LIMIT_PER_MIN=20
TRAINER_MESSAGE_RATE_LIMIT_PER_MIN=30
LLM_TURN_DEADLINE_S=60
LLM_QUEUE_WAIT_CAP_S=10.0
LLM_MAX_TOKENS=4096
LLM_USE_JSON_SCHEMA=false
STALE_RUN_SECONDS=75
MAX_BODY_SIZE_BYTES=1048576
AUTH_ARGON2_MAX_CONCURRENCY=1
AUTH_ARGON2_WAIT_TIMEOUT_S=2.0
DAILY_TURN_LIMIT_PER_USER=50
DAILY_TURN_LIMIT_GLOBAL=600
LOG_FORMAT=json
```

### Применение квот на существующем сервере

При обновлении проверьте `DAILY_TURN_LIMIT_PER_USER=50`, `DAILY_TURN_LIMIT_GLOBAL=600` и `LLM_MAX_TOKENS=4096` в рабочем окружении. Явные старые значения сохраняют приоритет над новыми значениями по умолчанию. После изменения окружения перезапустите сервис. Пустая строка для суточного лимита отключает соответствующую проверку.

Проверьте фактические значения через `GET /api/v1/admin/ops` под администратором. Настройки из админки имеют приоритет над окружением. Для отдельного аккаунта `null` наследует лимит, `-1` снимает персональный предел, положительное значение заменяет его. Глобальный предел остаётся в силе. Сброс происходит в 00:00 UTC+5. Лимит частоты запросов по IP считается отдельно для чата и наставника.

> [!NOTE]
> **Миграция существующего `.env`:** удалите из старого файла устаревшие OAuth/TLS-переменные предыдущего провайдера, переведите `LLM_PROVIDER` (или `LLM_PROVIDER_CHAIN`) на `openrouter` / `cloudru`, проверьте новый дефолт `CLOUDRU_MODEL=Qwen/Qwen3-235B-A22B-Instruct-2507` и при необходимости добавьте `LLM_USE_JSON_SCHEMA=false`.

> [!WARNING]
> В режиме `LLM_ENV=prod` автоматически отключаются `create_all()`, `/docs`, `/redoc` и `/openapi.json`, а также требуется настроенный ключ для выбранного провайдера. Заголовки безопасности (`CSP`, `X-Frame-Options: DENY`, `COOP`/`CORP`, `cross-origin` для `/og-cover.png`, `HSTS` по эффективной схеме `https` при `--proxy-headers --forwarded-allow-ips=127.0.0.1`), `Cache-Control: no-store` на `/api/*`, `X-Robots-Tag: noindex, nofollow` для приватных SPA-маршрутов и `301 /index.html -> /` выставляет сам FastAPI (`backend/app/core/security_headers.py` и `backend/app/core/frontend_serving.py`); прокси дополнительно страхует ответы `413` и `502/503`.

## 2. Сборка, миграции Alembic и `systemd`

Разместите репозиторий в `/opt/gupkamentor` от имени системного пользователя `gupkamentor`. Чтобы открытые вкладки не получали частично перезаписанные ассеты во время обновления, собирайте `frontend/dist` во временный каталог и переключайте его атомарно.

```bash
set -euo pipefail
APP_DIR=/opt/gupkamentor
cd "${APP_DIR}"

# 1. Backend venv на Python 3.12 через uv
uv venv backend/.venv --python 3.12
uv pip install --python backend/.venv/bin/python -r backend/requirements.txt

# 2. Frontend production-сборка через staging-каталог с атомарной заменой
cd "${APP_DIR}/frontend"
npm ci
rm -rf dist.next dist.prev
VITE_SITE_URL="https://gupkamentor.example" npm run build -- --outDir dist.next
if [ -d dist ]; then mv dist dist.prev; fi
mv dist.next dist
rm -rf dist.prev

# 3. Миграции и проверка схемы SQLite (от имени владельца БД)
cd "${APP_DIR}/backend"
set -a; source /etc/gupkamentor/prod.env; set +a
APP_BUILD_SHA="$(git -C "${APP_DIR}" rev-parse --short=7 HEAD)"
export APP_BUILD_SHA
sudo -u gupkamentor -E ./.venv/bin/alembic upgrade head
sudo -u gupkamentor -E ./.venv/bin/alembic check
```

Юнит `/etc/systemd/system/gupkamentor.service`:

```ini
[Unit]
Description=GupkaMentor (FastAPI API + SPA)
After=network.target

[Service]
Type=simple
User=gupkamentor
Group=gupkamentor
WorkingDirectory=/opt/gupkamentor/backend
EnvironmentFile=/etc/gupkamentor/prod.env
ExecStart=/opt/gupkamentor/backend/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --proxy-headers --forwarded-allow-ips=127.0.0.1 --no-server-header
Restart=on-failure
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ReadWritePaths=/var/lib/gupkamentor

[Install]
WantedBy=multi-user.target
```

> [!IMPORTANT]
> Обязательно сохраняйте `--workers 1` для `SQLite WAL`: несколько процессов `uvicorn` конкурируют за write-lock и сбрасывают in-memory rate-limit/семафоры.

Активация сервиса:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now gupkamentor
sudo systemctl status gupkamentor --no-pager
```

## 3. Обратный прокси (Caddy или Nginx)

### Вариант A: Caddy (рекомендуется, автоматический HTTPS, требуется `Caddy >= 2.8`)

Скопируйте [deploy/Caddyfile](Caddyfile) в `/etc/caddy/Caddyfile` (`handle_errors 413` требует `Caddy >= 2.8`; при деплое проверьте, что тело `> 2MB` возвращает `413`, а не `502`), задайте `GUPKAMENTOR_DOMAIN=gupkamentor.example` в окружении сервиса Caddy (`/etc/caddy/caddy.env` или override юнита), проверьте и перезагрузите конфигурацию:

```bash
sudo GUPKAMENTOR_DOMAIN=gupkamentor.example caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
sudo systemctl reload caddy
```

В [deploy/Caddyfile](Caddyfile) заданы независимые заголовки `(security_headers)` с режимом set-if-absent (`?`) внутри `handle_errors` (чтобы не перезаписывать заголовки FastAPI, включая `CORP: cross-origin` и dev `/docs`), глобальный `-Server` и `?Strict-Transport-Security` по `@https`, JSON-ошибки `413`/`502`/`503` (`no-store`, `noindex, nofollow`) для `/api/*` и увеличенные таймауты (`read_timeout 120s`, `write_timeout 90s`, `response_header_timeout 95s`). Глобальный `flush_interval -1` не используется, чтобы сохранялась корректная отмена долгих запросов при отключении клиента (`request.is_disconnected()`); для SSE-маршрутов ИИ-тренера и свободного чата (`/chat`) Caddy автоматически сбрасывает буфер для `text/event-stream`.

### Вариант B: Nginx

```nginx
server {
    listen 443 ssl http2;
    server_name gupkamentor.example;

    # ssl_certificate / ssl_certificate_key настраиваются Certbot
    client_max_body_size 2m;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_connect_timeout 5s;
        proxy_send_timeout 90s;
        proxy_read_timeout 120s;
    }
}
```

## 4. Бэкап SQLite WAL и откат

> [!WARNING]
> Храните резервные копии отдельно от каталога рабочей БД `/var/lib/gupkamentor/` (`gupkamentor:gupkamentor 0750`) — в `/var/backups/gupkamentor/` (`root:root 0700`) с правами `600` и ротацией (7 последних снимков).

Скрипт онлайн-бэкапа (`/usr/local/bin/gupkamentor-backup.sh`, запускается от `root`):

```bash
#!/usr/bin/env bash
set -euo pipefail
DB_PATH="/var/lib/gupkamentor/gupkamentor.sqlite"
BACKUP_DIR="/var/backups/gupkamentor"
TS="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="${BACKUP_DIR}/gupkamentor.backup-${TS}.sqlite"

test -f "${DB_PATH}"
install -d -o root -g root -m 700 "${BACKUP_DIR}"
sqlite3 "${DB_PATH}" ".backup '${OUT}'"
chmod 600 "${OUT}"
sqlite3 -readonly "${OUT}" "PRAGMA integrity_check;" | grep -qx "ok"
find "${BACKUP_DIR}" -maxdepth 1 -type f -name 'gupkamentor.backup-*.sqlite' | sort -r | tail -n +8 | xargs -r rm -f
```

### Откат релиза (WAL-safe, от `root`)

> [!WARNING]
> При откате БД до раннего снимка возвращается старый `auth_version` и могут ожить удалённые/заблокированные позже аккаунты. До запуска сервиса обязательно выполните ротацию `JWT_SECRET` в `/etc/gupkamentor/prod.env` и проверьте список учётных записей.

```bash
set -euo pipefail
BACKUP_FILE="/var/backups/gupkamentor/gupkamentor.backup-<TS>.sqlite"
DB_DIR="/var/lib/gupkamentor"
DB_PATH="${DB_DIR}/gupkamentor.sqlite"
BEFORE_FILE="/var/backups/gupkamentor/gupkamentor.before-restore-$(date -u +%Y%m%dT%H%M%SZ).sqlite"
RESTORE_TMP="${DB_DIR}/.gupkamentor.restore.tmp"
PREV_COMMIT="<sha_предыдущего_релиза>"

test -f "${BACKUP_FILE}"
sqlite3 -readonly "${BACKUP_FILE}" "PRAGMA integrity_check;" | grep -qx "ok"

sudo systemctl stop gupkamentor
# Снимок текущего состояния через .backup (не голый cp)
sudo sqlite3 "${DB_PATH}" ".backup '${BEFORE_FILE}'"
sudo chmod 600 "${BEFORE_FILE}"
sudo sqlite3 -readonly "${BEFORE_FILE}" "PRAGMA integrity_check;" | grep -qx "ok"

# Восстановление во временный файл, проверка целостности и атомарная замена
sudo rm -f "${RESTORE_TMP}"
sudo sqlite3 "${BACKUP_FILE}" ".backup '${RESTORE_TMP}'"
sudo sqlite3 -readonly "${RESTORE_TMP}" "PRAGMA integrity_check;" | grep -qx "ok"
sudo chown gupkamentor:gupkamentor "${RESTORE_TMP}"
sudo chmod 640 "${RESTORE_TMP}"
sudo rm -f "${DB_PATH}-wal" "${DB_PATH}-shm"
sudo mv -f "${RESTORE_TMP}" "${DB_PATH}"

# Ротация JWT_SECRET, чтобы отозванные после снимка сессии не восстановились
sudo python3 - /etc/gupkamentor/prod.env <<'PY'
import pathlib, re, secrets, sys
p = pathlib.Path(sys.argv[1])
updated, n = re.subn(r'(?m)^JWT_SECRET=.*$', f'JWT_SECRET={secrets.token_hex(32)}', p.read_text(encoding='utf-8'))
if n != 1:
    raise SystemExit(f'JWT_SECRET rotation failed in {p}: matched {n} lines')
p.write_text(updated, encoding='utf-8')
PY

cd /opt/gupkamentor
git checkout "${PREV_COMMIT}"
uv pip install --python backend/.venv/bin/python -r backend/requirements.txt
cd frontend && npm ci && rm -rf dist.next dist.prev && VITE_SITE_URL="https://gupkamentor.example" npm run build -- --outDir dist.next && ( [ -d dist ] && mv dist dist.prev || true ) && mv dist.next dist && rm -rf dist.prev
sudo systemctl start gupkamentor
```

## 5. Верификация после деплоя

```bash
DOMAIN='gupkamentor.example'
curl -fsS "https://${DOMAIN}/api/v1/health"  # status=ok, db=ok, llm_model, build_sha
curl -sSI "https://${DOMAIN}/projects/demo-check" | grep -iE "HTTP/|cache-control|content-security-policy|strict-transport-security|x-frame-options|x-robots-tag"
for p in /robots.txt /sitemap.xml /favicon.svg /manifest.webmanifest /og-cover.png /theme-init.js; do
  curl -fsS -o /dev/null -w "%{http_code} ${p}\n" "https://${DOMAIN}${p}"
done
curl -sS -o /dev/null -w "%{http_code}\n" "https://${DOMAIN}/assets/missing-check.js"  # 404
for p in /docs /redoc /openapi.json; do
  curl -sS -o /dev/null -w "%{http_code} ${p}\n" "http://127.0.0.1:8000${p}"          # 404 в prod
done
```
