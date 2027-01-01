# Pattern First: scanner plans, external AI review, group alerts

Staged feature. No activation on checkout or install. This is NOT the private paper tracker.
A single review-only path replaces all prior alert writers at operator cutover. Do not
run the private test switch, edit the group environment or weaken its recipient guard.
No migration, dual writes or replay of old proposals. Old performance history is retained.

## Contract

- On the existing 4H scan, the scanner projects only confirmed, unblocked retest
  hypotheses from the full pattern screen. No forced minimum. Code fixes direction,
  reference, invalidation, three targets and signal ID. A watchlist is not a proposal.
  Performance of these experimental rules is unvalidated; no claim of increased accuracy.
- Read `get_candidates`. Require `summary.signal_flow=pattern-code-ai-v1`.
  Inspect `summary.screen_summary` for zero-candidate diagnostics and
  `summary.new_signals` for the plans. The adapter does not call a model. The existing
  4H task is the external reviewer. It needs a valid authorized MCP review token.
  The server attests an authenticated decision, not the identity or accuracy of a model.
- Only `submit_ai_review(snapshot,signal_id,decision,reason)` can advance a plan.
  WATCH and REJECT remain silent; a missing decision or tool error cannot send.
  APPROVE writes a research record and outbox in one transaction. Per-symbol/bar
  final decisions are immutable; repeated identical approvals do not duplicate.
  Review and delivery re-screen the digest and candle. A replacement scan or age
  beyond 900 seconds invalidates unsent approvals. No AI response = no alert.
- The existing delivery job checks the pinned group, Telegram identity and decision
  before sending. getChat is read-only. Acknowledged id and message ID are required.
  Unknown transport outcomes must be reconciled manually, never automatically replayed.
  Research alerts are not orders, fills, liquidation checks or guaranteed outcomes.
  Existing candle-based research tracking is not exchange position tracking. This
  change does not migrate private paper observations or publish their TP/SL updates.
- The previous signal authoring and pending writers are unavailable in the new mode,
  including direct 15M sends. The legacy monitor job becomes idle; schedules do not
  change. No new 15M ChatGPT task, API key, paid model service or exchange action.

## Controlled activation — only after review and explicit production authorization

1. Test against an isolated state directory with synthetic completed bars and mocked
   transport. Confirm decision, freshness, replay, coverage and delivery failure tests.
   Inspect deployed revision, backup and restore procedure. Keep the existing
   telegram.env out of logs. Never paste a bot token or chat ID into the scheduler.
2. Ensure paper mode is absent; drain legacy outboxes and resolve or expire any active
   pending setups. Check old in-flight writes and unknown deliveries manually. Do not
   delete database rows to pass cutover. Deploy the reviewed revision separately.
   Save the old task text. Replace the **instructions only** on the existing 4H
   Pattern Watch using [the verifier prompt](automation/mexc-4h-code-review.md).
   It refuses to write before the new scan. Keep the 15M AI task disabled.
3. After approval for the real group, invoke the root operator script in this release:
   `sudo bash /opt/mexc-scanner-v2/current/deploy/enable-code-review.sh --enable-group-review-only`.
   Enter the exact existing Telegram group title when prompted. Requires the installed
   Telegram environment pointing at the established basic group. Idle writers only:
   lock, pause timers between jobs, stop MCP/bridge, verify getChat and idle outboxes,
   create the pinned mode marker, restart services and original timers, scan once.
   No test post. A changed group ID, basic group migration or changed name requires
   operator intervention. The first subsequent APPROVE can post a real alert.
4. Reconnect the adapter if needed. Check signal_flow, age, blocker counts, pinned
   evidence and review permission. First validate reads without submitting a review.
   Verify a genuine decision using get_signal_delivery; never synthesize one to test.
   At 1:39, 5:39, 9:39, 13:39, 17:39 and 21:39 Colombo the existing 4H task has
   only the time remaining in the scan's 900s action window; avoid large batches.
5. Failure before creating the marker leaves the previous mode in force. Failure
   after creating it blocks old writes; check systemd health and rerun a fresh
   scan, never backdate it. To pause, stop the delivery timer between jobs and
   freeze review writes. Do not remove the marker or roll back binaries while
   approvals are outstanding. For a separately authorized rollback, stop writers,
   inspect sent/unknown IDs, restore the matched pre-cutover state and binaries,
   restore the matching task instructions and reconcile delivery before resuming.
