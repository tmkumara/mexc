# Project Status

## 2027-01-01 — CR-01: code-first plans, review-only publication (staged)

Code plans from confirmed 4H evidence, snapshot-pinned external reviews and a
single approved Telegram research queue. A separate, explicit activation blocks
legacy writers and requires the operator's existing basic group. No auto orders.
See [cutover and limitations](CODE_REVIEW.md) and [verifier instructions](automation/mexc-4h-code-review.md).
Offline Python 3.12: 512 baseline, 548 with CR-01. Mock Telegram, real SQLite
and authenticated loopback. No live approval, rollout, strategy validation or
Telegram delivery asserted. These instructions supersede older alert paths only
at cutover. No live task or timer settings changed by this change.

## 2026-12-31 — 4H pending plan to 15M rule alert

Explicit direct_stop + three authored targets opts new pending setups into a single
rule-only research alert through the existing pending outbox. No new timer,
approved ledger entry, order or second AI call. Old submissions keep manual review.
See [direct alert operations](DIRECT_TELEGRAM.md) for rollout and limitations.

Python 3.12, offline test suite: 328 baseline, 360 with this branch; 366 in an
isolated combined checkout with the existing compact Telegram changes. Three
dependency warnings. Mocked LONG/SHORT, outbox contention, HTTP transport,
freshness, rollover, legacy, invalidation, gap recovery and no replay checked.
No production release, live Telegram delivery or real market acceptance verified.

2026-12-18: planning 13/13 approved. Milestones 4/9 complete (not software progress). PHASE-00 TASK-0001 active. Branch feature/market-scanner-v1 baseline 163373f. Python 3.12.10, pip 25.0.1, SQLite 3.49.1 and isolated .venv verified. Documentation creation/review and commit pending verification. Next: review all docs and Git status, then commit approved docs only. No application implementation or production changes.

Open validations: historical pagination/time semantics, sustained WS and subscription limits, crypto classification, historical OI/spread/funding, precise algorithm rules, missing evidence scoring, retention scope, VPS resources, runtime security patch level. All research thresholds unvalidated.

<!-- planning-supplement-v1 -->
## Latest local evidence
2026-12-18: all 16 documentation files plus .gitignore created; .venv and /output/ ignored. Review export 21488 bytes received. Detailed specification supplement prepared; local application and consistency verification pending. TASK-0001 remains IN_PROGRESS; no commit or push yet.

## TASK-0001 acceptance evidence

2026-12-18:
- All 16 documentation files created and reviewed.
- Planning baseline coverage: 13/13 sections.
- Mandatory rules: 20/20.
- Pattern contexts: 15/15.
- Implementation phases: 16.
- Python and isolated virtual environment verified.
- .venv and output directories excluded from Git.
- Cross-platform line endings configured.
- Git whitespace check passed.
- Documentation acceptance complete; commit/push verification pending.
- Next task: TASK-0002, Python project skeleton.

## TASK-0002 foundation acceptance

TASK-0001: DONE. Baseline commit eb9c0af6d3a722b715b8b25b41c41ad60bebb8e8 verified locally and remotely.
TASK-0002: ACCEPTED_PENDING_GIT. Python 3.12.10, editable package 0.1.0, strict YAML settings, JSON logging, CLI and 17 foundation tests verified. Scanner runtime not implemented.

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

## MEXC Scanner V2.3

Local release candidate and production acceptance gaps are recorded in [V2.3 release notes](releases/V2.3.md).

## Pattern First V2 — research branch only

PF-SHADOW-01: baseline 360 tests passed; 432 passed after adding 72 cases
(Python 3.12, three dependency warnings). Includes synthetic long/short scenarios,
more than three matches, pinned reads and forward ambiguity handling. See
[shadow runbook](PATTERN_FIRST_SHADOW.md). No production changes or live accuracy
evidence. Real full-snapshot acceptance, resource measurements, independent
holdout, shadow observation and release approval are outstanding.

## PF-PAPER-01 — private testing only, not a promoted strategy

[Cutover and outcome definitions](PATTERN_PAPER.md). Branch verified with
Python 3.12: 432 baseline; 512 passed after 80 new offline cases (3 warnings).
Both sides, entry chronology, minute sequence, parent reconciliation, ambiguity,
gaps, expiry, private delivery, old queue gates, status and restarts tested.
New switch remains off without a separate VPS action. No real Telegram send,
live exchange replay, VPS cutover, measured accuracy or public alert approval.
