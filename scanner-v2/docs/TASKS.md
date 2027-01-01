# Tasks

CR-01 — Code-authored 4H pattern proposals, immutable MCP verdict, approved group
outbox. Dependencies: Pattern First geometry, fresh evidence, MCP review and
confirmed delivery. Offline acceptance: 36 focused checks; 548 suite tests passed.
Operator acceptance and validation pending. See [runbook](CODE_REVIEW.md).

TASK-0001: documentation and environment. IN_PROGRESS. Dependencies: approved planning. Acceptance: 16 docs, gitignore, consistency review, clean intended staging, commit/push verification. Evidence: Python 3.12.10, pip 25.0.1, SQLite 3.49.1, isolated .venv verified.

Next TASK-0002: package skeleton, configuration, logging, CLI, test setup; pending TASK-0001. Acceptance: installable package, config validation, smoke tests, no secrets. Subsequent phase tasks must be decomposed before implementation with dependencies, deliverables, acceptance, evidence and commit.

Phase 07: PT-DEV-01 geometry; 02 double; 03 shoulders; 04 rectangles; 05 triangles; 06 wedges; 07 pennants; 08 context; 09 lifecycle/dedup; 10 combined validation. Each engine requires synthetic and historical visual tests. All pending.

<!-- planning-supplement-v1 -->
## Phase task register (pending decomposition into atomic implementation tasks)
| ID | Phase | Deliverable / acceptance focus | Dependency | Status |
|---|---|---|---|---|
| TASK-0002 | 00 | Package skeleton, configuration, logging, CLI and smoke tests | TASK-0001 | DONE |
| TASK-0003 | 01 | REST contracts, pagination and candle integrity; WS merge/reconnect; close reconciliation | TASK-0002 | ACCEPTED_PENDING_GIT |
| TASK-0004 | 02 | Schema migrations, repositories, serialized writer, backup/restore and retention | TASK-0003 | PENDING |
| TASK-0005 | 03 | Classification, dynamic universe, liquidity and point-in-time snapshots | TASK-0004 | PENDING |
| TASK-0006 | 04 | Wilder RSI/ATR reference tests and heatmap data | TASK-0005 | PENDING |
| TASK-0007 | 05 | BTC context, breadth, correlation and relative strength | TASK-0006 | PENDING |
| TASK-0008 | 06 | Confirmed pivots, trend, BOS/CHoCH and replay tests | TASK-0007 | PENDING |
| TASK-0009 | 07 | PT-DEV-01 through PT-DEV-10 as defined above | TASK-0008 | PENDING |
| TASK-0010 | 08 | Factor scoring, coverage, conflict and ranking tests | TASK-0009 | PENDING |
| TASK-0011 | 09 | Persistent candidate lifecycle, restart and deduplication | TASK-0010 | PENDING |
| TASK-0012 | 10 | Projections, virtual signal lifecycle and outcome ordering | TASK-0011 | PENDING |
| TASK-0013 | 11 | Authenticated API, dashboard pages and security tests | TASK-0012 | PENDING |
| TASK-0014 | 12 | Telegram outbox, private delivery and retry tests | TASK-0013 | PENDING |
| TASK-0015 | 13 | Dataset manifests, chronological experiments and holdout | TASK-0014 | PENDING |
| TASK-0016 | 14 | Performance, security, recovery and 30-day shadow acceptance | TASK-0015 | PENDING |
| TASK-0017 | 15 | Approved main replacement, versioned release and separately approved migration | TASK-0016 | PENDING |
Each task must record objective, dependencies, deliverables, explicit tests, actual evidence, commit and status before closure. Phase 07 retains its ten detector subtasks. No task beyond TASK-0001 is authorized by this documentation update.

## TASK-0001 acceptance record

Status: ACCEPTED_PENDING_GIT
Documentation and environment acceptance checks passed.
All 18 intended files staged and whitespace check passed.
Final closure requires successful commit and remote verification.
TASK-0002 remains pending until TASK-0001 closure.

## TASK-0002 foundation acceptance

TASK-0001 is DONE (verified baseline commit eb9c0af).
TASK-0002: ACCEPTED_PENDING_GIT. Steps 01-08 verified; documentation and dependency baseline prepared. Closure requires commit and remote verification.

## TASK-0003 market data acceptance

2026-12-18: TASK-0002 DONE; verified commit 25515f7c9c6fd988ef732d7ffec869ab382937dd.
TASK-0003: ACCEPTED_PENDING_GIT (market data baseline).
Evidence: 127 tests passed with warnings treated as errors; pip check passed.
Live: 1170 contracts, 1109 eligible and joined, 9 quarantined tickers.
BTC, ETH and SOL: 1999 eligible candles each, common open 2026-12-18 12:00 UTC; process-local deduplication passed.
BTC historical pagination: 2500 continuous candles. WebSocket live subscription baseline and controlled reconnect/resubscription passed.
Outstanding: direct WS/REST OHLCV comparison, actual close-boundary transition, sustained live stability, subscription limits, persistent deduplication, automatic scheduling, global rate coordination, Linux validation and newly listed history handling. No production readiness claim.
Next: TASK-0004 SQLite storage after Git closure.

## TASK-0004 hardening acceptance

Local regression, migration upgrade/rollback and worker cancellation tests passed; see output/task-0004-final-acceptance.txt for actual counts. Prior one-shot reconciliation and abrupt exit tests remain in regression. Status: IN_PROGRESS pending final review and Git closure. TASK-0005 remains pending. Automatic scheduling, research database schema, automated evidence archival and comprehensive worker shutdown races remain open. Retention must remain explicit and evidence-gated.
## TASK-0005 progress
TASK-0004 accepted locally and pushed at c6c3b63 (146 tests); deferred items remain open. TASK-0005 IN_PROGRESS: see TASK-0005-UNIVERSE-ACCEPTANCE.md.

## TASK-0005 bounded baseline acceptance
Live evidence: 1170 unique contracts; 290 provisional crypto, 586 non-crypto, 294 review; 264 full, 58 liquid, zero history request errors, BTC full/liquid, zero priority. Temporary SQLite snapshot replay passed. Configuration regression tests passed. Status: ACCEPTED_PENDING_GIT for bounded baseline only. Unknown contracts remain excluded; classification accuracy, priority runtime, persistent candle acquisition, scheduling and close-boundary consistency remain open. No production readiness claim. TASK-0006 may begin after verified Git closure of this baseline.

## TASK-0006 progress
TASK-0005: Git closure verified at d5127eb5f123705be7c6bcf3ae47b39283a32c3a; bounded baseline, 163 tests. Unknown classifications, priority runtime and persistent acquisition remain open.
TASK-0006: IN_PROGRESS, indicator baseline regression passed; review output/task-0006-indicator-acceptance.txt. Wilder RSI14, ATR14, changes, zones, relative volume, breadth and heatmap point preparation implemented. Flat RSI=50; ATR seed uses 14 true ranges with previous close; relative volume uses preceding 20 bars. Missing OI omitted. Historical OI changes, live multi-symbol integration, historical dataset acceptance, scheduling and production readiness remain open.

- TASK-0007: baseline acceptance PASS; Git closure pending. TASK-0006: closed at 5693215.

- TASK-0007 closed at fe12347; TASK-0008 baseline PASS, Git closure pending.

- TASK-0009 through TASK-0012 research baseline checks passed; final review and Git closure pending.

- TASK-0013?0016 research baseline checks passed; full production acceptance and Git closure pending. TASK-0017 not started.

- PF-SHADOW-01 — Pattern-first full-match research screen, read projection and
  frozen forward audit: implemented and locally tested only. See
  [study protocol](PATTERN_FIRST_SHADOW.md). Live validation and promotion not approved.

- PF-PAPER-01: opt-in private Pattern First only, frozen hypotheses, paper
  updates and verified 15M-to-1M collision replay. Local evidence in PROJECT_STATUS.md.
