# Changelog

## Unreleased
- Approved master planning PL-01 through PL-13.
- Verified fresh Git baseline and legacy backup tags.
- Verified local Python 3.12.10 and isolated virtual environment.
- Initial documentation draft; review and commit pending.

<!-- planning-supplement-v1 -->
## Documentation supplement (pending verification)
Expanded requirements, pattern catalogue, architecture boundaries, persistence invariants, API gates, UI acceptance, experiment registry, open decisions and phase task breakdown. No application code or production changes.

## 2026-12-18 - Documentation baseline

- Completed planning baseline consistency review.
- Added detailed specification supplements.
- Recorded open technical decisions.
- Configured ignored project output directory.
- Added cross-platform Git line-ending policy.
- Passed staged whitespace verification.

## 2026-12-18 - Python foundation

- Added installable Python package, YAML validation, UTC JSON logging and initialization CLI.
- Added 17 regression tests.
- Resolved missing setuptools build backend and verified editable installation.
- Recorded Windows development dependency snapshot.

## TASK-0003 market data acceptance

2026-12-18: TASK-0002 DONE; verified commit 25515f7c9c6fd988ef732d7ffec869ab382937dd.
TASK-0003: ACCEPTED_PENDING_GIT (market data baseline).
Evidence: 127 tests passed with warnings treated as errors; pip check passed.
Live: 1170 contracts, 1109 eligible and joined, 9 quarantined tickers.
BTC, ETH and SOL: 1999 eligible candles each, common open 2026-12-18 12:00 UTC; process-local deduplication passed.
BTC historical pagination: 2500 continuous candles. WebSocket live subscription baseline and controlled reconnect/resubscription passed.
Outstanding: direct WS/REST OHLCV comparison, actual close-boundary transition, sustained live stability, subscription limits, persistent deduplication, automatic scheduling, global rate coordination, Linux validation and newly listed history handling. No production readiness claim.
Next: TASK-0004 SQLite storage after Git closure.
