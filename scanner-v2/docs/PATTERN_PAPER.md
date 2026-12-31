# PF-PAPER-01 — private, Pattern First only, forward paper observations

This is a separate opt-in experiment, not promotion of the shadow screen. The
default after install is OFF. No exchange credentials, orders, live approvals,
public Telegram, invented setups or paid calls. A reference price touch is not
a broker fill. This is neither mark-based liquidation tracking nor a backtest of
a real account. Never count pre-test trades, the old scanner or shadow baselines
as observations in this version.

## Operator checklist

1. Obtain separate PR merge and production deployment approval. Verify the exact
   release, backup including pattern-paper.db when present, systemd units and a
   working private Telegram user chat. Do not paste credentials or env contents.
   Use the delivered 4H scan / 15M monitor / 1-minute outbox timers. Do not
   enable an additional AI task. Keep order execution disabled.
2. Inspect outstanding legacy deliveries and conditional setups. The explicit
   operator switch checks for active, queued, rate-limited or in-flight legacy
   records and refuses cutover rather than deleting or resolving them.
   Allow a short bridge + MCP restart between jobs. The switch stops the writers'
   timers, checks idle oneshots under the deploy lock, stops the adapter and
   bridge, writes local private-test consent, restores the same services and
   starts a fresh 4H scan. A failed scan does not remove consent or restore
   signal writes. If a step fails, inspect status before any retry.
3. Only after authorization and install, run on the VPS:

```bash
sudo bash /opt/mexc-scanner-v2/current/deploy/enable-pattern-paper.sh --private-test-only
```

   The service account gets Telegram settings through systemd, not the shell.
   The chat must be a positive private user ID. Future delivery refuses a
   changed chat. Mode persists in the state directory; missing ledger or
   damaged marker blocks the paper path rather than reverting to old approvals.
4. Verify timer state, cohort close, blockers and delivery counts. A cohort
   with zero eligible matches is normal. Missing cohort or stale close is
   not a zero. A screen failure logs in the scan journal; scan health alone
   is insufficient. Waiting for a setup is not a reason to lower the gates.

```bash
sudo -u mexcscanner /opt/mexc-scanner-v2/current/venv/bin/python \
  -m mexc_scanner.pattern_paper status --directory /var/lib/mexc-scanner-v2
systemctl list-timers mexc-v2-{scan,monitor,delivery}.timer --no-pager
```

   From authenticated MCP use get_pattern_paper_status() or the pattern_paper
   field on get_market_context(). The ChatGPT 4H task can be a read-only
   reporter only. After cutover its old submission attempts receive HTTP 409.
   The server does not depend on that task. Do not repeat an uncertain Telegram
   send. Queue claims are transactional, ordered, capped, 429-only retries.
   Monitor CLOCK_UNKNOWN, missing bars, ambiguous deliveries and unresolved data.
   A Telegram message ID does not imply the user read it.
5. To pause safely stop the scanner delivery timer, allow a running delivery
   to finish, and retain the state. Before a rollback, stop scan, monitor and
   delivery timers, wait for active jobs, preserve marker, DB and audit evidence;
   review any queued paper updates and legacy work separately. An old release
   cannot enforce this switch. Do not resume old alerts or delete the marker as
   an automatic fallback. Obtain an explicit rollback decision and reconcile
   unclear sends before restoring legacy dispatch.

## Deterministic measurements

- One immutable first report per fresh closed 4H bar (including empty screens)
  and one open plan per symbol. Only the confirmed, unblocked review subset of
  the deployed version is observed. No watch list as signals, no fallback,
  no changes to structural gates or independent live eligibility. Capacity 24;
  record overlaps/exclusions rather than hiding them. Private notifications
  carry a stable ID, PAPER ONLY label, structural reference, original stop,
  three targets, observation start and expiry. The observation starts at a
  future 15M boundary after registration with >=60s publication allowance.
  Only a Telegram-acknowledged WAIT_ENTRY before that boundary is scorable.
- Observe 96 completed 15M bars (24h including the retest), subject to exchange
  clock and publication lag. Watch retest, entry, TP1 through TP3, stop including
  SL_AFTER_TP1/2, and expiry. No retest, gaps, timeouts, no delivery, missing
  history and ambiguous entry are not wins. Gaps in the completed 15M sequence
  block progress, preserve the checkpoint and retry. Never use an open bar.
- A 15M collision of entry and an exit, or an unrecorded TP and SL, triggers a
  bounded public MEXC Futures Min1 query for the parent interval only, not an
  additional timer. Use contract last-price OHLCV, not spot, book, mark or index.
  Require 15 distinct aligned closed minutes, positive volume, exact timestamps,
  valid prices and matching aggregate OHLCV. Replay in order from pre-bar state.
  Ignore everything after an unambiguous terminal event. Store parent, accepted
  children and outcome reason; include the evidence timeframe on each notice.
  Incomplete, inconsistent or unobtainable 1M data, or a tie inside one minute,
  leaves ordering indeterminate. No arbitrary TP or SL precedence, and no
  inference from candle colour. A target reached before the retest is not a win.
- Keep both the first clearly ordered touch and the whole subsequent event path.
  TP1 then SL is TP1-first AND a later stop. TP1, TP2 and TP3 reach counts
  overlap. The first-touch fraction divides TP1-first by TP1-first plus SL-first
  only, null without resolved observations. Always show total, unresolved and
  ambiguous outcomes too. These are simulated price touches, not profit, hit
  probabilities, realized fills, fees or liquidation results. Preserve the
  independent evaluation and validation gates in VALIDATION.md. Never promote
  automatically or broadcast experimental alerts publicly.
