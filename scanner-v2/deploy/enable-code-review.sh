#!/usr/bin/env bash
# Operator-only release gate. Never called by deploy/install.sh.
set -euo pipefail
[[ $EUID == 0 && ${1:-} == --enable-group-review-only && $# == 1 ]] ||
  { echo 'Run as root with --enable-group-review-only (AI-reviewed group alerts only)'; exit 2; }
base=/opt/mexc-scanner-v2/current
state=/var/lib/mexc-scanner-v2
py="$base/venv/bin/python"
envfile=/etc/mexc-scanner-v2/telegram.env
exec 9>/run/lock/mexc-scanner-v2-deploy.lock
flock -n 9 || { echo "Deploy running, try later"; exit 1; }
test -s "$envfile" && test -x "$py" || exit 1
test -f "$base/src/mexc_scanner/code_review.py" || { echo "Deploy reviewed code first"; exit 1; }
read -r -p 'Exact existing Telegram group title (not the bot or chat ID): ' title
[[ -n $title ]] || exit 1
timers=(mexc-v2-scan.timer mexc-v2-delivery.timer mexc-v2-monitor.timer)
bridge=mexc-v2-bridge.service
adapter=mexc-v2-mcp.service
for unit in "$bridge" "$adapter" "${timers[@]}"; do
  systemctl is-active --quiet "$unit" || { echo "Inactive: $unit"; exit 1; }
done
# Do not cut off an in-flight Telegram request. No secrets loaded into the shell.
restore() { systemctl start "$bridge" "$adapter" "${timers[@]}"; }
trap restore EXIT
systemctl stop "${timers[@]}"
for unit in mexc-v2-scan.service mexc-v2-monitor.service mexc-v2-delivery.service; do
  phase=$(systemctl show -p ActiveState --value "$unit")
  [[ $phase == inactive ]] || { echo "$unit $phase; retry between jobs"; exit 1; }
done
systemctl stop "$adapter" "$bridge"
systemd-run --quiet --wait --collect --pipe -p User=mexcscanner -p UMask=0077 \
  -p NoNewPrivileges=yes -p EnvironmentFile="$envfile" \
  "$py" -m mexc_scanner.code_review --enable-group-review-only --directory "$state" --group-title "$title"
restore
trap - EXIT
# A complete fresh scan is required, no backdated alerts or timestamp edits.
systemctl start mexc-v2-scan.service
runuser -u mexcscanner -- "$py" - "$state" <<'PYTHON'
from pathlib import Path
import sys
from mexc_scanner import ai_bridge, code_review
state = Path(sys.argv[1])
_, summary = ai_bridge.snapshot(state)
if summary.get("signal_flow") != code_review.FLOW:
    raise SystemExit("Review-only scan not ready. Leave writes blocked and investigate.")
print("Code-only review gate:", summary["screen_summary"])
PYTHON
