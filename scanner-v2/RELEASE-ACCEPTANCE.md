# Release acceptance

This migration preserves the legacy root and its existing deployment workflow.
The scanner-v2 subtree is staged for Linux CI. It is NOT activated by the legacy workflow.
Do not merge expecting V2 activation until deployment integration is implemented and reviewed.

Pending: systemd activation and rollback, authenticated HTTPS GET/POST acceptance,
separate read/write credentials, snapshot freshness, historical walk-forward tests,
actual liquidation verification, Telegram acceptance. Preserve manual research signals
and existing risk gates. Never place orders automatically.

Existing deployment: /opt/signals. Do not overwrite its environment or databases.
Proposed scanner schedule: UTC 00:01,04:01,08:01,12:01,16:01,20:01.
