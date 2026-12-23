# GupkaMentor на Linux VPS

> [!NOTE]
> Руководство для отдельного VPS с systemd. Скрипт [vps.py](vps.py) собирает приложение из локального Git-коммита, управляет версиями, миграциями, проверками и резервными копиями. Один процесс Uvicorn обслуживает API и собранный клиент за обратным прокси.

## Первая установка

Ориентир для установки — Ubuntu 24.04, Python 3.12 с venv, Git, Node.js 22.14+ с npm, systemd и Caddy либо Nginx. Установите системные пакеты и доступный всем пользователям Node.js до запуска. Настройте DNS и доступ к 80/443. Порт 8000 должен оставаться локальным.

Запускайте только проверенные версии кода из отдельной доверенной копии Git. Пользователи, которые могут менять скрипты или юниты, фактически имеют доступ root. Не размещайте исходники в /opt/gupkamentor, там хранятся релизы. Команды ниже выполняются от root. При необходимости настройте доступ к репозиторию через Git без токена в URL.

```bash
apt-get update
apt-get install -y git python3.12-venv ca-certificates sqlite3
node --version
npm --version
git clone --branch main https://github.com/Gupkagrop/GupkaMentor.git /srv/gupkamentor-src
cd /srv/gupkamentor-src
python3 deploy/vps.py init --domain mentor.yourdomain.ru --provider openrouter
python3 deploy/vps.py install
python3 deploy/vps.py check
```

Замените домен на свой. Вместо openrouter можно выбрать cloudru. Команда init запрашивает ключ без вывода на экран, создаёт JWT_SECRET и случайный код приглашения. Она не перезаписывает существующий файл. Для автоматизации можно передать ключ одной строкой в stdin из менеджера секретов. Не добавляйте ключи в Git, аргументы запуска или журналы.

Откройте /etc/gupkamentor/prod.env (root, 600, каталог 700) для изменения конфигурации. Это строки KEY=value без обрамляющих кавычек, обратных косых черт и подстановок shell. В файле задан один HTTPS-origin CORS_ORIGINS без завершающего слеша. Он же используется для сборки VITE_SITE_URL и внешней проверки доступности. Настройки DATABASE_URL, FRONTEND_DIST_DIR, BACKUP_STATUS_FILE, APP_BUILD_SHA задаются в release.env автоматически. Не переносите эти строки из старого окружения.

- Выбранные модели — openrouter/free и GigaChat/GigaChat-4-708B-A41. Для резерва задайте ключи обоих провайдеров и LLM_PROVIDER_CHAIN=openrouter,cloudru. Проверка конфигурации не расходует запросы и не подтверждает работоспособность ключа.
- Новые регистрации по умолчанию требуют REGISTRATION_INVITE_CODE из prod.env. Для первого администратора зарегистрируйте аккаунт, получите его UUID из GET /api/v1/auth/me и внесите в ADMIN_USER_IDS. Для почтовых кодов нужны RESEND_API_KEY и RESEND_FROM_EMAIL. После изменения настроек выполните проверку и перезапустите сервис. При смене домена выполните update.
- По умолчанию DAILY_TURN_LIMIT_PER_USER=50, DAILY_TURN_LIMIT_GLOBAL=600, LLM_MAX_TOKENS=4096. Сброс в 00:00 UTC+5. Проверьте реальные ограничения через GET /api/v1/admin/ops. Настройки админки приоритетнее окружения. Для аккаунта null наследует лимит, -1 отключает только персональный лимит. Ограничения частоты по IP считаются отдельно.
- По умолчанию LLM_TURN_DEADLINE_S=60 и STALE_RUN_SECONDS=75. При изменении первого параметра пересмотрите таймауты прокси, клиента и systemd. Второй параметр должен быть больше первого.

Установщик создаёт пользователей gupkamentor-build и gupkamentor, собирает фронтенд и виртуальное окружение без прав root, проверяет настройки, выполняет Alembic upgrade head и check, устанавливает юниты, проверяет локальный /api/v1/health и создаёт первую копию. Сервис работает с одним воркером и SQLite WAL в /var/lib/gupkamentor/gupkamentor.sqlite. Список процессов, блокировки и лимиты рассчитаны на один процесс. Секреты приложения не передаются в npm.

Старая установка без current или существующая БД требуют отдельного переноса. Сначала сделайте и проверьте снимок и сохраните конфигурацию. Не запускайте install поверх неё.

## HTTPS и SSE

Скрипт управляет приложением. Он не меняет сетевой экран, DNS, действующие сайты и сертификаты. Выберите один прокси. До настройки публичного HTTPS монитор может сообщать о недоступности.

### Caddy

Используйте [Caddyfile](Caddyfile), Caddy 2.8+ и действительное значение GUPKAMENTOR_DOMAIN в окружении службы Caddy. На выделенном сервере с новым сайтом после сохранения прежней конфигурации можно установить проверенный файл следующими командами. Если Caddy уже обслуживает другие сайты, добавьте блок вручную.

```bash
DOMAIN=mentor.yourdomain.ru
GUPKAMENTOR_DOMAIN="$DOMAIN" caddy validate --config deploy/Caddyfile --adapter caddyfile
install -d /etc/systemd/system/caddy.service.d
printf '[Service]\nEnvironment=GUPKAMENTOR_DOMAIN=%s\n' "$DOMAIN" > /etc/systemd/system/caddy.service.d/gupkamentor.conf
install -m 644 deploy/Caddyfile /etc/caddy/Caddyfile
systemctl daemon-reload
systemctl enable caddy
systemctl restart caddy
```

Caddy сам сбрасывает буфер для text/event-stream. Не включайте глобальный flush_interval -1, он меняет отмену при отключении клиента. См. [документацию Caddy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy).

### Nginx

В [nginx.conf](nginx.conf) замените mentor.example на реальный домен в имени сайта и путях сертификата. Поместите блок в конфигурацию http, обеспечьте выпуск и обновление TLS-сертификата и перенаправление HTTP на HTTPS. Для Nginx до 1.25.1 замените две строки listen 443 ssl и http2 on одной директивой `listen 443 ssl http2;`. Выполните `nginx -t` и `systemctl reload nginx`.

Шаблон рассчитан на прямое подключение клиентов. При наличии балансировщика отдельно настройте цепочку доверенных адресов и отключите буферизацию SSE в CDN. FastAPI возвращает X-Accel-Buffering: no, его нельзя игнорировать. Ошибки 413 и 502/503/504 самого прокси дают JSON 413 и 502 с no-store. Собственные ошибки API проходят без перехвата. См. [proxy_buffering](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_buffering).

## Обновление и откат

```bash
cd /srv/gupkamentor-src
git pull --ff-only origin main
python3 deploy/vps.py update
python3 deploy/vps.py check
systemctl status gupkamentor --no-pager
journalctl -u gupkamentor -n 40 --no-pager
```

Новая версия собирается до остановки сервиса в /opt/gupkamentor/releases. Во время миграций и перезапуска есть короткий перерыв. Планируйте окно обслуживания и дождитесь завершения активных генераций. Проверьте свободное место перед обновлением. Переключение ссылки current атомарно, previous указывает на предыдущий успешный релиз. Хешированные файлы из assets сохраняются жёсткими ссылками на том же разделе. При ошибке сборки переключения нет. При сбое миграции или запуска скрипт пытается вернуть предыдущий релиз и его БД. Не открывайте трафик до подтверждения успешного запуска.

Обычный откат оставляет актуальную БД и проверяет совместимость схемы с предыдущей версией. Если проверка не проходит, исходный сервис запускается снова.

```bash
python3 deploy/vps.py rollback
```

> [!WARNING]
> Только при согласованном возврате данных к моменту обновления используйте `python3 deploy/vps.py rollback --restore-snapshot`. Изменения после снимка исчезнут из активной базы. Перед заменой сохраняется отдельная копия, JWT_SECRET меняется для отзыва сессий. Проверьте удалённые и заблокированные после снимка аккаунты. Эта команда требует снимок именно для выбранной пары релизов. Не применяйте её для произвольных файлов.

## Копии, диск и уведомления

- gupkamentor-backup.timer запускается в 02:15 UTC и догоняет пропущенный запуск. Вручную — `python3 deploy/vps.py backup`. Используется SQLite backup API, проверяются integrity_check и версия Alembic. Готовые файлы появляются в /var/backups/gupkamentor с правами 600. Хранятся семь ежедневных снимков. Снимки перед переключением, старые версии и аварийные копии не удаляются автоматически. Планируйте их очистку отдельно после проверки восстановления.
- Вывозите копии на независимое хранилище с ограниченным доступом. Локальный диск не защищает от потери VPS. На отдельном хосте проверьте `sqlite3 -readonly снимок.sqlite 'PRAGMA integrity_check;'` и протестируйте восстановление. Не копируйте рабочий файл SQLite без WAL.
- В разделе «Администрирование → Система» видны свободное место файловой системы БД, время и размер последней проверенной копии. Предупреждения появляются при остатке менее 1 ГиБ и возрасте копии более 27 часов. Публичный health не раскрывает эти данные. Метаданные читаются из /var/lib/gupkamentor-ops/backup.json.
- gupkamentor-monitor.timer раз в минуту проверяет HTTPS /api/v1/health с публичного домена, ожидает status=ok, db=ok и SHA текущей версии. После двух ошибок подряд отправляет down, при восстановлении — recovered. Повторные события одного состояния подавляются. В /etc/gupkamentor/alert.url сохраните одной строкой HTTPS URL приёмника вебхуков с правами root 600. Получатель должен принимать POST JSON с полями event, url и sha и возвращать 2xx без перенаправления. При отсутствии URL события остаются в journal. Для проверки файла приёмника после настройки перезапустите задание мониторинга. Доставка выполняется при смене состояния.
- Монитор работает на самом VPS. При отключении хоста нужен внешний контроль доступности. Проверяйте задания командами `systemctl list-timers 'gupkamentor-*'` и `journalctl -u gupkamentor-monitor -u gupkamentor-backup`.

## Проверка выпуска

```bash
DOMAIN=mentor.yourdomain.ru
curl -fsS --max-time 10 "https://$DOMAIN/api/v1/health"
git rev-parse --short=12 HEAD
curl -sSI "https://$DOMAIN/projects/demo-check"
for p in /docs /redoc /openapi.json /assets/missing-check.js; do
  curl -sS -o /dev/null -w "%{http_code} $p\n" "https://$DOMAIN$p"
done
```

Сверьте build_sha с первыми 12 символами коммита, db=ok и провайдера. Проверьте HSTS и noindex приватной страницы, 404 для четырёх последних маршрутов. В чате проверьте первый фрагмент, отмену и историю после перезагрузки. В наставнике дождитесь done.

CI на одноразовом runner Ubuntu проверяет установку и оба режима отката через systemd. В backend при наличии Chrome, Nginx, OpenSSL и playwright-core из CI выполните `python -m scripts.browser_sse --nginx` для локального HTTPS-теста. Проверяются JSON-ошибки, HTTP/2, задержка повтора, поступление текста до завершения, фактическая отмена генерации и интерфейс админа. Для тестов не нужны реальные ключи. Никогда не запускайте deploy/ci-vps.sh на рабочем VPS.
