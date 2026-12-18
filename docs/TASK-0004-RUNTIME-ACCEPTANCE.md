# TASK-0004 runtime acceptance

Explicit one-shot reconciliation is available through `python -m mexc_scanner.storage.runtime --config <development-config> --symbol BTC_USDT`.
The acceptance script does not invoke live REST or modify operational databases.
Mocked REST runtime, 2000-candle replay/read benchmark and abrupt subprocess exit with an uncommitted transaction are covered by tests. See output/task-0004-runtime-acceptance.txt for actual results.
Automatic scheduling, long-gap backfill, writer cancellation hardening, migration extensibility, automatic evidence retention and resource SLA validation remain open. No production readiness or task closure is claimed.