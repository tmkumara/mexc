# TASK-0008 Market structure

Baseline tests and live prefix replay passed. Strict two-sided pivots, two-bar confirmation, prior Wilder ATR14 buffer 0.10, latest confirmed levels, close-confirmed initial break/BOS/CHoCH; wick probes are not confirmed breaks. Trend is last confirmed break direction. Equal neighboring extremes are not pivots. Deferred: historical calibration, protected swing hierarchy, persistent event deduplication, continuous runtime and independent detector comparison.

{
  "selected": 268,
  "valid": 264,
  "excluded": 4,
  "fetch_errors": 0,
  "events": {
    "wick_probe": 63221,
    "initial_break": 264,
    "CHoCH": 19951,
    "BOS": 20609
  },
  "trends": {
    "bullish": 191,
    "bearish": 73
  },
  "swings": 133490
}