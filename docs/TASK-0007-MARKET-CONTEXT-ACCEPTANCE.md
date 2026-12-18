# TASK-0007 Market context

Baseline tests and live snapshot checks passed. Research thresholds: BTC RSI 60/40 with return confirmation; ATR percent 1/3; alt participation 30/60; minimum 20 alts. Relative return uses compounded price ratios. No trading or production readiness claim. Deferred: historical calibration, continuous integration, persistent context and long-period replay.

Live evidence:

```json
{
  "open_time": "2026-12-18 12:00:00+00:00",
  "btc_trend": "neutral",
  "btc_volatility": "normal",
  "btc_rsi": "50.06755207449084185384794033566599",
  "btc_atr_pct": "2.472671561078388176650139315904683",
  "breadth": {
    "overbought": 9,
    "strong_bullish": 63,
    "neutral": 180,
    "weak_bearish": 9,
    "oversold": 3
  },
  "alt_count": 263,
  "alt_positive_pct": "59.31558935361216730038022813688213",
  "alt_median_return_24h": "0.417827298050139275766016713091900",
  "risk_context": "mixed"
}
```
