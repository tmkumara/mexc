# Pattern First V2 — offline shadow study (PF-SHADOW-01)

**Research only.** No timer, live prompt, scan configuration, submission, approval,
15M confirmation, outbox, Telegram or order changes. Installing these modules alone
does not run a study. No new write tool, AI API, exchange request or signal ledger.
The optional worker reads a trusted scanner snapshot from local storage. Do not
expose these files publicly or use their hypothetical levels for live signals.

## What gets checked

- Take the union of allowed directional chart patterns in the complete ranked
  and research-alert lists. Deduplicate by symbol, pattern and direction, not
  score. There is no top-three limit. This is not a rescan of unranked contracts.
- Require the latest completed 4H history (>=200 contiguous bars, contract
  volume), rerun the detectors, and distinguish forming from closed breakouts.
  Recheck price ticks, turnover, OI, spread, structure, BTC/ETH, market regime and
  completed 1H and daily trends. Missing evidence is not an approval. RSI, ATR,
  relative volume and divergence are diagnostics, not probabilities.
- Model a hypothetical retest of the boundary rounded to a valid tick.
  Use the prior confirmed adverse pivot plus a tick of clearance and the nearest
  three distinct favorable pivots, with each target one tick before the pivot.
  Never invent a missing target, skip a nearer obstacle, or credit a target
  already touched by the breakout candle. Report gross reward/risk only.
- Opposing context, ambiguity, an unconfirmed close, stop distance >=5% or
  first obstacle below 1R prevent review. These are experimental checks, not
  calibrated thresholds. Mixed context is not the same as supporting evidence.
  No candidate is trade eligible, even with no blockers. Funding, liquidation,
  execution, fills and protective orders are not verified.

## Isolated trial, not production activation

Use a Python 3.12 environment containing this branch and its dependencies. Use
a private writable staging directory with a **copy** of the actual scanner
summary.json immediately after a scan; do not edit timestamps. A compact MCP
overview does not contain the required history. Run under the staging account.

```sh
python -m mexc_scanner.pattern_report --directory "$STUDY"
# Optional local sidecar + first cohort for this close; no notification.
python -m mexc_scanner.pattern_report --directory "$STUDY" --publish --archive
# After a later scan supplies at least seven additional completed 4H bars:
python -m mexc_scanner.pattern_audit "$STUDY/summary.json" "$STUDY"/pattern-holdout/*.json
```

The dry run prints JSON only. Publication atomically stages pattern-shadow.json.
Archiving refuses to overwrite a close. Keep a versioned, access-controlled copy
of the frozen reports, source snapshots, follow-up histories and runtime config
outside Git. Keep the evaluation window inside the available candle history.
Do not substitute a later hand-selected setup for a missed cohort. Record missed
runs, duplicates, worker failures, RAM, CPU and timing separately. Benchmark
resource usage before considering an independent worker on a small VPS.

A staging MCP client can read get_pattern_first_screen(snapshot, offset=0)
with existing read authorization. Follow next_offset until null and pin both
snapshot and report_id. Reject a changed ID, error, stale or missing page;
never treat missing evidence as zero matches. The 15-minute freshness limit and latest eligible 4H
boundary still apply. An independent reviewer should check the original evidence
for each unique review symbol. Never call submit or resolve from this study.

## Accuracy protocol

Freeze the version, evaluation window and success criteria before collection.
Retain one cohort per close including empty screens. The audit compares the
same reproducible hypotheses before and after the context filters, **not** the
existing AI system. Identical plans on a symbol-close count once; conflicting
plans are reported separately. The publication candle cannot earn credit.
After it, observe six full 4H candles for a retest followed by TP1 or stop.
Report both resolved-only and all-hypothesis denominators and all exclusions.
Same-bar uncertainty, gaps, missing history, no retest and immature studies are
not wins. A zero denominator is not a zero-percent or perfect result.

A first touch is neither an exchange fill nor net profitability. Log manual
orders, expiry, liquidation and stop execution separately. Retain a concurrent
unchanged baseline. Compare paired coverage, misses and errors by symbol and
market regime; inspect resolution rates and uncertainty with temporal dependence.
Follow VALIDATION.md: at least 30 days in shadow, enough independent observations,
chronological holdout with overlap purging, separate unseen validation, no tuning
on held-out observations. Verify fees, funding, slippage, granular event ordering,
drawdown and expectancy independently before any promotion decision. No automatic
promotion, public alerts or deployment. Rollback: stop the optional study worker,
keep its frozen evidence and use the unchanged review flow.
