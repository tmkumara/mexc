#!/usr/bin/env bash
set -euo pipefail
# Run as root only after reviewing the staged release. Legacy services remain untouched.
[[ $(id -u) == 0 ]] || { echo 'Root required'; exit 1; }
source_dir=$(cd "$(dirname "$0")/.." && pwd)
base=/opt/mexc-scanner-v2
state=/var/lib/mexc-scanner-v2
install -d -m 755 "$base/releases"
getent passwd mexcscanner >/dev/null || useradd --system --home-dir "$state" --shell /usr/sbin/nologin mexcscanner
install -d -o mexcscanner -g mexcscanner -m 750 "$state"
exec 9>/run/lock/mexc-scanner-v2-deploy.lock
flock -n 9
release=$(mktemp -d "$base/releases/release.XXXXXXXX")
chmod 755 "$release"
cp -a "$source_dir"/. "$release/"
python3.12 -m venv "$release/venv"
"$release/venv/bin/pip" install "$release" -r "$release/requirements-dashboard.txt" numpy==2.3.5 pandas==2.2.3
"$release/venv/bin/pip" check
old=$(readlink "$base/current" || true)
install -d -m 700 /etc/mexc-scanner-v2
if [[ ! -f /etc/mexc-scanner-v2/bridge.env ]]; then
  (umask 077; printf 'MEXC_AI_REVIEW_TOKEN=%s\n' "$(openssl rand -hex 32)" > /etc/mexc-scanner-v2/bridge.env)
fi
# Add independent read credential without printing secrets.
if ! grep -q '^MEXC_AI_READ_TOKEN=' /etc/mexc-scanner-v2/bridge.env; then
  (umask 077; printf 'MEXC_AI_READ_TOKEN=%s\n' "$(openssl rand -hex 32)" >> /etc/mexc-scanner-v2/bridge.env)
fi
chmod 600 /etc/mexc-scanner-v2/bridge.env
backup=$(mktemp -d "$base/backup.XXXXXXXX")
chmod 700 "$backup"
for unit in mexc-v2-monitor.service mexc-v2-monitor.timer mexc-v2-dashboard.service mexc-v2-mcp.service mexc-v2-scan.service mexc-v2-scan.timer mexc-v2-bridge.service mexc-v2-readiness.service mexc-v2-delivery.service mexc-v2-delivery.timer; do
  if [[ -f /etc/systemd/system/$unit ]]; then cp -a /etc/systemd/system/$unit "$backup/"; fi
done
rollback(){
  systemctl disable mexc-v2-monitor.timer 2>/dev/null || true
  systemctl stop mexc-v2-monitor.timer mexc-v2-monitor.service mexc-v2-dashboard.service mexc-v2-mcp.service mexc-v2-delivery.timer mexc-v2-delivery.service mexc-v2-readiness.service mexc-v2-scan.timer mexc-v2-scan.service mexc-v2-bridge.service || true
  for unit in mexc-v2-monitor.service mexc-v2-monitor.timer mexc-v2-dashboard.service mexc-v2-mcp.service mexc-v2-scan.service mexc-v2-scan.timer mexc-v2-bridge.service mexc-v2-readiness.service mexc-v2-delivery.service mexc-v2-delivery.timer; do
    if [[ -f $backup/$unit ]]; then cp -a "$backup/$unit" /etc/systemd/system/; else rm -f "/etc/systemd/system/$unit"; fi
  done
  systemctl daemon-reload
  if [[ -n $old ]]; then ln -sfn "$old" "$base/current"; systemctl start mexc-v2-bridge.service mexc-v2-scan.timer mexc-v2-readiness.service mexc-v2-mcp.service || true; if [[ -s /etc/mexc-scanner-v2/telegram.env ]]; then systemctl start mexc-v2-delivery.timer || true; fi; if [[ -f $backup/mexc-v2-dashboard.service && -s /etc/mexc-scanner-v2/dashboard.env ]]; then systemctl start mexc-v2-dashboard.service || true; fi; else rm -f "$base/current"; fi
  if [[ -n $old && -f $backup/mexc-v2-monitor.timer ]]; then
    systemctl enable --now mexc-v2-monitor.timer || true
  fi
  echo "Deployment failed; previous code restored where available. State backup: $backup. Database restore requires manual review." >&2
}
trap rollback ERR
# Wait for the maintenance window before invoking the installer. Stop all
# writers before taking the pair of database backups.
for unit in mexc-v2-scan mexc-v2-delivery mexc-v2-monitor; do
  if systemctl is-active --quiet "$unit.timer"; then systemctl stop "$unit.timer"; fi
done
for unit in mexc-v2-scan mexc-v2-delivery mexc-v2-monitor; do
  while systemctl is-active --quiet "$unit.service" || [[ $(systemctl show -p ActiveState --value "$unit.service") == activating ]]; do
    sleep 1
  done
done
for unit in mexc-v2-mcp mexc-v2-dashboard mexc-v2-readiness mexc-v2-bridge; do
  if systemctl is-active --quiet "$unit.service"; then systemctl stop "$unit.service"; fi
done
cp -a "$state" "$backup/state"
install -d -m 700 "$backup/sqlite"
bash "$source_dir/deploy/backup-sqlite.sh" "$state" "$backup/sqlite"
previous_link="$base/.current.$$.tmp"
ln -s "$release" "$previous_link"
mv -Tf "$previous_link" "$base/current"
install -m 644 "$release"/deploy/mexc-v2-*.service "$release"/deploy/mexc-v2-*.timer /etc/systemd/system/
systemctl daemon-reload
systemctl start mexc-v2-scan.service
systemctl start mexc-v2-bridge.service
for i in {1..15}; do
  if [[ $(curl -s -o /dev/null -w '%{http_code}' --max-time 2 http://127.0.0.1:8767/v1/candidates) == 401 ]]; then break; fi
  sleep 1
done
[[ $(curl -s -o /dev/null -w '%{http_code}' --max-time 2 http://127.0.0.1:8767/v1/candidates) == 401 ]]
# Verify authenticated snapshot without putting the token in command arguments.
"$release/venv/bin/python" - <<'PY'
import json, urllib.request
from pathlib import Path
values=dict(line.split('=',1) for line in Path('/etc/mexc-scanner-v2/bridge.env').read_text().splitlines() if '=' in line)
for endpoint in ('health','v1/market','v1/candidates'):
    req=urllib.request.Request('http://127.0.0.1:8767/'+endpoint,headers={'Authorization':'Bearer '+values['MEXC_AI_READ_TOKEN']})
    with urllib.request.urlopen(req,timeout=5) as response:
        assert isinstance(json.load(response),dict)
PY
systemctl enable --now mexc-v2-bridge.service mexc-v2-scan.timer
systemctl start mexc-v2-readiness.service
curl --fail --silent --max-time 5 http://127.0.0.1:8768/ >/dev/null || { sleep 2; curl --fail --silent --max-time 5 http://127.0.0.1:8768/ >/dev/null; }
systemctl enable mexc-v2-readiness.service
if [[ -s /etc/mexc-scanner-v2/telegram.env ]]; then
  systemctl enable --now mexc-v2-delivery.timer
fi
systemctl start mexc-v2-mcp.service
for i in {1..15}; do
  if systemctl is-active --quiet mexc-v2-mcp.service && curl -s --max-time 2 -o /dev/null http://127.0.0.1:8769/mcp; then break; fi
  sleep 1
done
systemctl is-active --quiet mexc-v2-mcp.service
curl -s --max-time 3 -o /dev/null http://127.0.0.1:8769/mcp
systemctl enable mexc-v2-mcp.service
systemctl start mexc-v2-monitor.service
systemctl enable --now mexc-v2-monitor.timer
systemctl is-active --quiet mexc-v2-monitor.timer
trap - ERR
echo "Scanner activated; legacy services untouched. Backup: $backup"
