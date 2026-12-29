#!/usr/bin/env bash
# Принудительная команда отдельного ключа GitHub. Принимает только текущий SHA main.
set -euo pipefail
umask 077
sha=${SSH_ORIGINAL_COMMAND:-}
[[ "$sha" =~ ^[0-9a-f]{40}$ ]] || exit 64
exec 9>/run/gupkamentor-release.lock
flock -n 9
cd /srv/gupkamentor-src
test "$(git branch --show-current)" = main
test -z "$(git status --porcelain)"
timeout 90 git fetch --no-tags https://github.com/Gupkagrop/GupkaMentor.git refs/heads/main
test "$(git rev-parse FETCH_HEAD)" = "$sha"
git merge-base --is-ancestor HEAD "$sha"
db=/var/lib/gupkamentor/gupkamentor.sqlite
test "$(sqlite3 -readonly "$db" "select (select count(*) from agent_runs where status='running') + (select count(*) from chat_llm_runs where status='running')")" = 0
test "$(df -Pm /var/tmp | awk 'NR==2 {print $4}')" -gt 500
archive=$(mktemp /var/tmp/gm-frontend.XXXXXXXX)
trap 'unlink "$archive"' EXIT
timeout 90 head -c 20971521 > "$archive"
size=$(stat -c %s "$archive")
test "$size" -gt 0
test "$size" -le 20971520
git merge --ff-only "$sha"
umask 022
timeout 900 /usr/bin/python3 deploy/vps.py update --frontend-archive "$archive"
timeout 100 /usr/bin/python3 deploy/vps.py check
systemctl is-active gupkamentor caddy
