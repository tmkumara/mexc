#!/usr/bin/env bash
set -euo pipefail
[[ $(id -u) == 0 && $# == 1 ]] || { echo 'Usage: sudo rollback-v23.sh PREVIOUS_RELEASE_DIRECTORY' >&2; exit 2; }
base=/opt/mexc-scanner-v2
release=$(realpath -e -- "$1")
[[ $(dirname "$release") == "$base/releases" && -x "$release/venv/bin/python" ]] || exit 2
exec 9>/run/lock/mexc-scanner-v2-deploy.lock
flock -n 9

units=(mexc-v2-scan mexc-v2-delivery mexc-v2-monitor)
services=(mexc-v2-bridge mexc-v2-mcp mexc-v2-readiness mexc-v2-dashboard)
for unit in "${units[@]}"; do
    [[ -f "$release/deploy/$unit.service" && -f "$release/deploy/$unit.timer" ]] || exit 2
done
for service in "${services[@]}"; do
    [[ -f "$release/deploy/$service.service" ]] || exit 2
done
for unit in "${units[@]}"; do
    if systemctl is-active --quiet "$unit.service"; then
        echo "Wait for $unit.service to finish" >&2
        exit 1
    fi
done
systemctl stop "${units[@]/%/.timer}"
# Catch a timer firing between the initial check and timer shutdown.
for unit in "${units[@]}"; do
    while systemctl is-active --quiet "$unit.service"; do sleep 1; done
done
systemctl stop "${services[@]/%/.service}"
install -m 644 "$release"/deploy/mexc-v2-*.service "$release"/deploy/mexc-v2-*.timer /etc/systemd/system/
next="$base/.rollback.$$.tmp"
ln -s "$release" "$next"
mv -Tf "$next" "$base/current"
systemctl daemon-reload
systemctl start mexc-v2-bridge.service mexc-v2-mcp.service mexc-v2-readiness.service mexc-v2-scan.timer mexc-v2-monitor.timer
if [[ -s /etc/mexc-scanner-v2/telegram.env ]]; then systemctl start mexc-v2-delivery.timer; fi
if [[ -s /etc/mexc-scanner-v2/dashboard.env ]]; then systemctl start mexc-v2-dashboard.service; fi
readlink -f "$base/current"
