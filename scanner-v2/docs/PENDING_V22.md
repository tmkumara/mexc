# Scanner V2.2 pending setups

> For the opt-in, rule-only route see [Direct Telegram](DIRECT_TELEGRAM.md). The AI review lifecycle below still applies to setups without `direct_stop`.

ChatGPT authors conditional setups and final research plans. The VPS checks the explicit rules against completed MEXC perpetual 15-minute candles, persists evidence, and requests manual revalidation on Telegram. The existing four-hour scan, OAuth configuration, final research delivery worker, and scheduler cadence continue to apply.

## Lifecycle

`PENDING → MONITORING → CONFIRMATION_DETECTED → AWAITING_AI_REVALIDATION`

`CONFIRMATION_DETECTED` is recorded in the event history in the same transaction that queues delivery and moves the setup to `AWAITING_AI_REVALIDATION`. ChatGPT may approve, reject, or continue monitoring. Continuing retires the event and requires a new qualifying candle. Superseded confirmations older than one hour return to monitoring on the next successful cycle. Expiration applies independently of API failures. Structural invalidation takes priority, and same-candle confirmation and invalidation are recorded as ambiguous. Active duplicate prevention is per symbol and direction. Use the same request ID and payload when retrying setup creation.

The monitor uses the exchange clock and a 45-second publication delay. The timer runs at `:00:55`, `:15:55`, `:30:55`, and `:45:55` UTC. This is `:00:55`, `:15:55`, `:30:55`, and `:45:55` in Asia/Colombo as well. It fetches each due symbol once per cycle, with four concurrent requests at most. A cycle resumes from SQLite checkpoints and blocks confirmation across candle gaps. The registration candle can invalidate the setup and only later candles can confirm it. The limit is 24 active setups with a maximum seven-day lifetime and 90 days of terminal retention. Only approved signals enter research statistics.

## Rule schema

Send decimal prices as strings and use a positive reference `level`. Optional positive `min_volume` is an absolute threshold in the public MEXC kline `vol` field. Omit it when volume comparability is uncertain. Set `invalidation` separately to a structural price, below the zone and rule level for bullish setups and above both for bearish setups. The invalidation level is inclusive.

| `rule.kind` | Condition on a completed 15M candle |
| --- | --- |
| `breakout` | Previous close at or below the level and current close above it. The candle open is the initial fallback. |
| `breakdown` | Previous close at or above the level and current close below it. The candle open is the initial fallback. |
| `bullish_retest` | Previous close above the level, current low touches or crosses it and the current close is above it. |
| `bearish_retest` | Previous close below the level, current high touches or crosses it and the current close is below it. |
| `bullish_rejection` | Low at or below the level, open at or above it and close above the open. |
| `bearish_rejection` | High at or above the level, open at or below it and close below the open. |

The public contract kline endpoint uses the `Min15` interval and parallel OHLCV arrays with epoch-second windows. The public ping endpoint provides epoch milliseconds. [MEXC candlestick endpoint](https://www.mexc.com/api-docs/futures/market-endpoints/get-candlestick-data), [MEXC server time](https://www.mexc.com/api-docs/futures/market-endpoints/get-server-time)

## MCP contracts

- `submit_pending_setup(request_id, snapshot, symbol, direction, category, entry_low, entry_high, rule, invalidation, expires, reason, targets=None)` registers a setup against the matching action-fresh eligible four-hour snapshot. The request ID is 8–64 letters, digits, underscores, or hyphens. Direction is `bullish` or `bearish`. Expiration is epoch seconds. Proposed targets are optional and can contain up to three ordered prices.
- `get_pending_setups(state="active", limit=20, offset=0)` returns records, confirmation and notification status, monitoring health and a next offset. Filter by `active`, `all`, or an exact lifecycle state. The page limit is 50.
- `get_pending_setup_context(setup_id)` returns original conditions, completed 15M candles, the confirmation, history, 4H candles, pattern geometry, available 1H/1D context, contract risk and actionable evidence metadata. Read `approval_blockers` before using `evidence_id`.
- `resolve_pending_setup(setup_id, decision, reason, event_id, evidence_id=None, signal=None)` accepts `APPROVE`, `REJECT`, or `CONTINUE`. Approval requires the current event ID, evidence ID and a signal object with `direction`, `entry`, `stop`, exactly three `targets`, and `risk_assessment`. The decision reason and risk assessment are included in the approved plan. Reject and continue require the current event ID and reason.

Read tools require OAuth `mexc:read`. Write tools require `mexc:read` and `mexc:review`, plus the existing write-enable switch. The loopback bridge uses the separate existing read and review credentials.

## Freshness, persistence and delivery

Approval uses an evidence ID bound to the current event, exact four-hour snapshot digest, 15-minute checkpoint and recorded candle context. The latest completed 4H structure and 15M chain must both be present, the confirmation must be at most one hour old, and the setup must be awaiting revalidation and unexpired. The bridge rechecks evidence inside the approving transaction. Any new completed interval, updated snapshot, missing required data, superseded event or invalidation can make a previously returned ID unusable. The V2.1 direct signal endpoint still requires its original 900-second action-fresh snapshot.

The additive `ai-review.db` tables are `pending_setup`, `pending_history`, `pending_outbox`, and `pending_monitor_health`. The existing `reviews` and `runtime.db.signals` tables hold final approvals. Atomic approval uses SQLite's attached-database super-journal with file-backed DELETE journals and FULL synchronization. Approval fails closed with other journal modes. Keep both database files in the same state directory on local storage. The final signal uses the existing AI deduplication key for symbol and 4H close, while outcome time starts at actual AI approval. Since 4H OHLCV cannot resolve movement before and after an intraperiod approval, a candle spanning approval or expiry that touched entry is recorded as ambiguous and excluded from the win-rate calculation.

Telegram sends a plain-text `AI REVALIDATION REQUIRED` message with its setup ID, candle close, confirmation price, expiration, and instructions to run the ChatGPT task manually. Successful delivery records the message ID when supplied. Only explicit rate-limit refusals are retried, up to five attempts. Interrupted claims and ambiguous transport outcomes become `delivery_unknown` and require inspection. An accepted Telegram send can race with a later cancellation or price move. The revalidation tool is the source of current setup state.

## Deployment and verification

After approval to release, use the existing Deploy V2 workflow or run the reviewed release's `deploy/install.sh` as root. The installer backs up state, installs the additive schema on first use, runs the monitor, and enables the new timer. Its rollback restores the previous release and systemd units. Additive tables may remain after reverting code. Review the timestamped state backup before any database restore because a restore could discard new data.

On the VPS, run:

```bash
sudo systemctl is-active mexc-v2-monitor.timer mexc-v2-scan.timer mexc-v2-bridge.service mexc-v2-mcp.service
sudo systemctl list-timers mexc-v2-monitor.timer mexc-v2-delivery.timer mexc-v2-scan.timer
sudo systemctl start mexc-v2-monitor.service
sudo journalctl -u mexc-v2-monitor.service -n 30 --no-pager
```

Verify that an unauthenticated MCP request receives HTTP 401. Through the authorized ChatGPT plugin, verify tool discovery and call `get_pending_setups`. Verify that a read-only OAuth identity cannot submit or resolve setups. Verify the private dashboard shows the last monitor cycle and pending setup table under the existing login. Confirm that the 4H scan and final delivery worker still run.

For an operator-authorized Telegram acceptance check, run an isolated transient unit with the existing delivery environment. This sends an explicitly labelled TEST message without touching either ledger:

```bash
sudo systemd-run --wait --pipe --collect \
  -p User=mexcscanner -p EnvironmentFile=/etc/mexc-scanner-v2/telegram.env \
  /opt/mexc-scanner-v2/current/venv/bin/python -m mexc_scanner.pending_delivery --test-notification
```

Check the returned delivery state and Telegram message ID against the configured destination. For an end-to-end exercise, register a genuine conditional setup with current evidence. Check the next cycle for a new checkpoint, verify a real confirmation produces at most one revalidation request, and manually run the scheduler task. Approve only if independently justified. Check the final ledger ID and delivery state from the authenticated pending context and dashboard. Use the [scheduler instructions](SCHEDULER_V22.md) only after these integration checks.

For recurring 15M gaps, inspect monitor status, upstream publication and VPS clock health. For stale four-hour context inspect the four-hour timer and latest successful snapshot. For obsolete or ambiguous notification states inspect the event and Telegram before manually revalidating. Review the systemd journal when the most recent monitor cycle ages beyond one interval.
