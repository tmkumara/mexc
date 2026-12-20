# Deployment acceptance
Legacy remains active until controlled cutover. Do not merge until reviewing both jobs in deploy.yml. Existing SSH account must be root and Python 3.12 venv available. Verify free RAM/disk and ports 8767/8768.
Readiness dashboard: SSH tunnel to 127.0.0.1:8768. Not the full chart dashboard.
HTTPS: inspect nginx -T on VPS, include nginx-ai-location.conf in the intended TLS virtual host, nginx -t before reload. Never expose bridge directly. Test read and write tokens separately; do not log tokens.
Telegram: provision root-only /etc/mexc-scanner-v2/telegram.env with MEXC_TELEGRAM_BOT_TOKEN and MEXC_TELEGRAM_CHAT_ID. Enable delivery timer only after review. Existing risk gate remains; unverified candidates remain visible for manual review but are not queued as verified alerts.
Cutover: verify scanner, dashboard, HTTPS and delivery first; inspect legacy service dependencies and stop legacy writers only after explicit approval. No automatic order execution. Actual liquidation and walk-forward acceptance remain pending.
