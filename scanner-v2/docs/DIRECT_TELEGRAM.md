# Direct research alerts from a conditional 4H plan

No new timer, Telegram credential, paid AI service or order endpoint. The 4H
author chooses the entire plan and the only allowed machine trigger **before**
submission. The existing VPS checks closed 15M candles. A rule alert is not a
second analysis of the market, an AI approval, a verified fill, or an order.

## Registration

Check both the `get_pending_setups` result for `direct_telegram.stop_field = direct_stop`
and the authenticated MCP schema for `submit_pending_setup.direct_stop`.
Send the normal conditional setup **plus** an explicit `direct_stop` (positive
decimal string) and exactly three independently evidenced, ordered `targets`
(decimal strings). The stop must be at or beyond structural invalidation. Targets
must be beyond the entire zone in the original direction. All levels must align
with a verified tick. The entry is the completed 15M close **inside** the original
entry band, not a market quote. The SL does not come from free text or from a
default multiplier. Every trigger condition must be expressible as the stored
rule, optional minimum contract volume, zone, invalidation and expiry. If not,
skip the plan. Do not reinterpret old setups, guess targets, or merely strip the
opt-in and submit again after a failure.

Omitting direct_stop keeps V2.2 manual review unchanged, including old rows
with three provisional targets. An immutable request_id cannot change modes.
No database migration or new OAuth scope is needed. Direct authoring uses the
existing review authorization and the 900-second fresh write gate, eligible
symbol, V2.3 continuous completed 4H evidence and contract tick.

## Monitor and Telegram

- Reuse the systemd quarter-hour monitor and minute delivery worker. No 15M
  ChatGPT task, AI API call or Telegram-to-ChatGPT trigger.
- Registration bar cannot confirm. Invalidation, expiry, unavailable exchange
  clock, candle gaps and invalid OHLCV do not produce a signal. Backfill is
  chronological; it cannot replay a historical entry. Touching TP1 on a fully
  post-registration candle before or at confirmation retires the plan. An
  out-of-zone close alone is not a confirmation. Wick/price touch alone is not
  enough: direction, the declared rule and any volume floor must also match.
- One transaction stores the candle, history, terminal `RULE_CONFIRMED` state
  and one outbox event. It is not an AI request: no resolve operation, reviews
  approval, runtime outcome or fictitious fill. Read notification.state and
  message_id from `get_pending_setup_context` or
  `get_pending_setups(state="RULE_CONFIRMED")`; confirmation is not delivery.
  Legacy approvals and existing confirmed 4H signals are unchanged.
- Before each send, check the event and checkpoint, plan expiry, latest
  eligible completed 4H evidence (existing pending read lifetime) and price
  ticks including the 15M close. Missing evidence blocks the send without
  claiming delivery; see DIRECT_EVIDENCE in setup history. A publishing 4H
  snapshot can recover before the next 15M close. Suppress delayed or rate-
  limited attempts from that close onward, or at earlier plan expiry. Keep
  receipts and bounded rate-limit retries, never automatically repeat an
  ambiguous send. As with any Telegram notification, the market can change
  after close or during delivery. No claim about live price, fills or net R.
- Check `history` + `notification` for direct research records. Gross R is
  measured from the hypothetical confirming close before costs. Do not mix
  these observations into AI-approved ledger results.

## Rollout and rollback (operator approval required)

1. Before enabling live writes, validate the branch offline with the Python
   3.12 scanner tests, private staging Telegram and a disposable state copy.
   No production token, webhook, AI call or order is needed to run the tests.
2. Release the bridge, monitor, delivery worker and MCP server together using
   the existing release process; confirm the authenticated schema and capability
   above. Refresh MCP tool discovery if needed. Apply the conditional authoring
   instructions in the 4H automation guide. No new systemd unit. Keep the
   separate confirmation polling task disabled.
3. Verify monitor and delivery timers, no monitor error, and a genuine
   independently valid conditional setup. Compare the Telegram ID with
   notification.message_id; never infer success from a queued state.
4. To disable new alerts stop including direct_stop. Prior direct setups remain
   immutable. For a binary downgrade first let them finish or expire and drain
   active sends; earlier validators cannot read a direct_stop spec. If necessary,
   stop monitor and delivery workers before rollback and restore a **verified**
   consistent backup following the release runbook. Never replay unknown sends.
