#!/usr/bin/env bash
# Только для одноразового Ubuntu Runner. Не использует секреты репозитория.
set -euo pipefail
[[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted ]]
[[ ! -e /opt/gupkamentor && ! -e /etc/gupkamentor ]]
openssl rand -hex 32 | sudo /usr/bin/python3 deploy/vps.py init --domain mentor.example.org
echo CLOUDRU_BASE_URL=https://127.0.0.1:1/v1 | sudo tee -a /etc/gupkamentor/prod.env >/dev/null
[[ "$(sudo stat -c %a /etc/gupkamentor/prod.env)" == 600 ]]
deploy() {
  sudo env "PATH=$PATH" /usr/bin/python3 deploy/vps.py "$@"
}
base=/opt/gupkamentor
trap 'sudo journalctl -u gupkamentor.service --no-pager -n 25' ERR
deploy install
first=$(readlink "$base/current")
sudo systemd-analyze verify /etc/systemd/system/gupkamentor*.service /etc/systemd/system/gupkamentor*.timer
for unit in gupkamentor.service gupkamentor-backup.timer gupkamentor-monitor.timer gupkamentor-digest.timer; do
  sudo systemctl is-active "$unit"
done
sudo systemctl stop gupkamentor-monitor.timer
sudo systemctl start gupkamentor-backup.service
sudo systemctl is-active gupkamentor.service
sudo test -s /var/lib/gupkamentor-ops/backup.json
echo 'first release' | sudo tee "$first/frontend/dist/assets/previous-release-check.js" >/dev/null
deploy update
second=$(readlink "$base/current")
[[ "$first" != "$second" ]]
curl -fsS --max-time 8 http://127.0.0.1:8000/assets/previous-release-check.js >/dev/null
echo 'second release' | sudo tee "$second/frontend/dist/assets/new-release-check.js" >/dev/null
deploy check
deploy rollback
[[ "$(readlink "$base/current")" == "$first" ]]
curl -fsS --max-time 8 http://127.0.0.1:8000/assets/new-release-check.js >/dev/null
deploy check
deploy rollback
[[ "$(readlink "$base/current")" == "$second" ]]
deploy rollback --restore-snapshot
[[ "$(readlink "$base/current")" == "$first" ]]
deploy check
sudo systemctl is-active gupkamentor.service
echo "VPS OK"
