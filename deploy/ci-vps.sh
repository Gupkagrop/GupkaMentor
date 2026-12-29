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
landing_html=$(curl -fsS --max-time 8 http://127.0.0.1:8000/)
grep 'modulepreload.*LandingPage-' <<< "$landing_html"
grep 'preload.*as="style".*LandingPage-' <<< "$landing_html"
grep 'preload.*as="image".*imagesrcset=.*hero-mobile-640-' <<< "$landing_html"
grep 'preload.*as="font".*crossorigin.*media="(max-width: 600px)".*inter-cyrillic-400-.*\.woff2' <<< "$landing_html"
sudo systemd-analyze verify /etc/systemd/system/gupkamentor*.service /etc/systemd/system/gupkamentor*.timer
for unit in gupkamentor.service gupkamentor-backup.timer gupkamentor-monitor.timer gupkamentor-digest.timer; do
  sudo systemctl is-active "$unit"
done
sudo systemctl stop gupkamentor-monitor.timer
sudo systemctl start gupkamentor-backup.service
sudo systemctl is-active gupkamentor.service
sudo test -s /var/lib/gupkamentor-ops/backup.json
archive="$(mktemp)"
sudo tar -czf - -C "$first/frontend/dist" . > "$archive"
no_node="$(mktemp -d)"
chmod 755 "$no_node"
for program in node npm; do
  printf '#!/bin/sh\nexit 97\n' > "$no_node/$program"
  chmod 755 "$no_node/$program"
done
echo 'first release' | sudo tee "$first/frontend/dist/assets/previous-release-check.js" >/dev/null
sudo /usr/bin/python3 -c 'import json,sys; from pathlib import Path; p=Path(sys.argv[1]); p.write_text(json.dumps(json.loads(p.read_text()) + ["previous-release-check.js"]))' "$first/assets.json"
PATH="$no_node:$PATH" deploy update --frontend-archive "$archive"
second=$(readlink "$base/current")
[[ "$first" != "$second" ]]
[[ "$(readlink -f "$first/backend/.venv")" == "$(readlink -f "$second/backend/.venv")" ]]
curl -fsS --max-time 8 http://127.0.0.1:8000/assets/previous-release-check.js >/dev/null
echo 'second release' | sudo tee "$second/frontend/dist/assets/new-release-check.js" >/dev/null
sudo /usr/bin/python3 -c 'import json,sys; from pathlib import Path; p=Path(sys.argv[1]); p.write_text(json.dumps(json.loads(p.read_text()) + ["new-release-check.js"]))' "$second/assets.json"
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
sudo touch /etc/gupkamentor/keep-two-releases
deploy update --frontend-archive "$archive"
unlink "$archive"
unlink "$no_node/node"
unlink "$no_node/npm"
rmdir "$no_node"
[[ "$(readlink "$base/previous")" == "$first" ]]
sudo test ! -e "$second"
[[ "$(find "$base/releases" -mindepth 1 -maxdepth 1 -type d | wc -l)" == 2 ]]
echo "VPS OK"
