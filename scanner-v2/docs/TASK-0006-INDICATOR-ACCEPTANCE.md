# Indicator baseline acceptance

TASK-0005: Git closure verified at d5127eb5f123705be7c6bcf3ae47b39283a32c3a; bounded baseline, 163 tests. Unknown classifications, priority runtime and persistent acquisition remain open.
TASK-0006: IN_PROGRESS, indicator baseline regression passed; review output/task-0006-indicator-acceptance.txt. Wilder RSI14, ATR14, changes, zones, relative volume, breadth and heatmap point preparation implemented. Flat RSI=50; ATR seed uses 14 true ranges with previous close; relative volume uses preceding 20 bars. Missing OI omitted. Historical OI changes, live multi-symbol integration, historical dataset acceptance, scheduling and production readiness remain open.

## Live acceptance results

- Selected contracts: 268
- Valid indicators: 264
- Heatmap records: 264
- Liquid contracts: 58
- Excluded contracts: 4
- API fetch errors: 0
- Duplicate symbols: 0
- Regression tests: 183 passed
- Live reference and replay checks: PASS
- Dependency validation: PASS
- Baseline acceptance: PASS
- Deferred: continuous runtime integration, historical OI and long-period historical validation.
