# Validation

Unit, integration, synthetic positive/negative, historical replay, visual verification, performance, security, recovery and live shadow. Independent reference labels for precision/recall/F1; separate price outcomes, direction, latency, false breakouts, projection errors, MFE/MAE, expectancy, drawdown and profit factor. Zero lookahead/repaint; deterministic replay; same live logic. Historical target 24 months subject to availability, BTC mandatory, full crypto breadth, selective 15m outcome ordering. No present-day universe substitution; disclose survivorship and missing OI/spread/funding. Include costs, slippage, funding; ambiguous same-bar outcomes explicit.

Chronological 60/20/20 development/validation/holdout, warmup and purge overlapping outcomes; no holdout tuning. Experiments: patterns only, add RSI, structure, volume, BTC, correlation, breadth, OI, full confluence. Compare common samples and market regimes. Preserve baseline, version config, independent validation and rollback. No automatic promotion.

Proposed 30-day shadow minimum plus sufficient samples. Private alerts only. Engineering targets RAM normal 150MB peak 300MB, average CPU 10%, scan <=5min, API p95 <=500ms, WS recovery <=60s subject to exchange availability. Targets unmeasured; benchmark before release.

<!-- planning-supplement-v1 -->
## Experiment registry
EXP001 patterns only; EXP002 add RSI; EXP003 add structure; EXP004 add volume; EXP005 add BTC context; EXP006 add correlation; EXP007 add breadth; EXP008 add OI where available; EXP009 full model. Compare common periods and candidate sets, report coverage and bull/bear/sideways/high-volatility regimes. Preserve holdout isolation and dataset manifests. Validate each detector with positive/negative synthetic cases, independently labeled historical examples, visual checks and regression tests before combined evaluation.

Shadow minimum 30 days: days 1-3 connectivity/resources, 4-7 screening, 8-14 candidates, 15-21 outcomes, 22-30 stability; all modules continue throughout. Duration alone insufficient; sample adequacy and performance evidence required. Verify backup/restore, auth, duplicate suppression, recovery and rollback before release. No public alerts until approved.
