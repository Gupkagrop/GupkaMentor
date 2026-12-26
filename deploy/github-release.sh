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
test "$(df -Pm /var/tmp | awk 'NR==2 {print $4}')" -gt 2600
swap=$(mktemp /var/tmp/gm-release.XXXXXXXX)
cleanup(){
  if swapon --noheadings --show=NAME | grep -Fxq "$swap"; then
    swapoff "$swap" || return 1
  fi
  unlink "$swap"
}
trap cleanup EXIT
fallocate -l 1280M "$swap"
mkswap "$swap"
swapon "$swap"
git merge --ff-only "$sha"
umask 022
timeout 900 /usr/bin/python3 deploy/vps.py update
timeout 100 /usr/bin/python3 deploy/vps.py check
systemctl is-active gupkamentor caddy
