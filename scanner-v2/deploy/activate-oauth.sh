#!/usr/bin/env bash
# Run manually AFTER deployment. Does not expose MCP through nginx.
set -euo pipefail
[[ $(id -u) == 0 ]]
base=/opt/mexc-scanner-v2/current
unit=mexc-v2-mcp.service
dir=/etc/systemd/system/$unit.d
file=$dir/90-oauth.conf
[[ ! -e $file ]]
systemctl is-active --quiet authserver
curl -fsS --max-time 5 http://127.0.0.1:9000/.well-known/jwks.json >/dev/null
install -d -m 755 "$dir"
rollback() {
  rm -f "$file"
  systemctl daemon-reload
  systemctl restart "$unit" || true
}
trap rollback ERR
printf '[Service]\nEnvironment=MEXC_MCP_OAUTH=1\nEnvironment=MEXC_MCP_ENABLE_WRITES=0\n' > "$file"
systemctl daemon-reload
systemctl restart "$unit"
ready=0
for i in {1..20}; do
  code=$(curl -s --max-time 2 -o /dev/null -w '%{http_code}' -H 'Accept: application/json, text/event-stream' http://127.0.0.1:8769/mcp || true)
  if [[ $code == 401 ]]; then ready=1; break; fi
  sleep 1
done
[[ $ready == 1 ]]
code=$(curl -s --max-time 5 -o /dev/null -w '%{http_code}' -H 'Authorization: Bearer invalid' -H 'Accept: application/json, text/event-stream' http://127.0.0.1:8769/mcp)
[[ $code == 401 ]]
curl -fsS --max-time 5 http://127.0.0.1:8769/.well-known/oauth-protected-resource/mcp | python3 -m json.tool
trap - ERR
echo 'Loopback OAuth enabled. Public MCP remains blocked. Real token acceptance pending.'
