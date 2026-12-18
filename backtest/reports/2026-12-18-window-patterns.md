# Fixed 2-week window detection (PIP + template matching) vs pivot engine

Window: last 84 x 4h candles, re-checked on every closed candle, signal only on
the first close beyond the trigger. 107 coins, 2 years. Textbook stop and
measured-move target, retest entry (also breakout-close entry), fees 0.1%.
Older 60% / newer 40%. Raw numbers: `window_patterns.csv`.

| Method (filters) | Older trades / win / avg R | Newer trades / win / avg R |
|---|---|---|
| Pivot engine, final rules (no NWE) | 307 / 55.4% / +0.225 | 336 / 54.2% / +0.290 |
| Pivot engine, gate only | 383 / 52.5% / +0.154 | 422 / 50.9% / +0.248 |
| PIP, gate | 47 / 46.8% / -0.142 | 53 / 43.4% / -0.036 |
| PIP, gate + year + prior trend | 24 / 66.7% / +0.216 | 28 / 50.0% / +0.016 |
| PIP, gate + year + prior, close entry | 36 / 69.4% / +0.236 | 39 / 53.8% / +0.027 |
| Template, gate | 51 / 29.4% / -0.338 | 123 / 34.1% / -0.035 |

Findings
- Neither window method beats the pivot engine. PIP with all filters is good on
  the older data but falls to about break-even on the newer data, with only
  ~25-40 trades per period (too few to trust).
- Template matching mostly fires on wedges (zigzag shape correlation) and loses.
  Correlation sees the overall shape but not the exact levels a breakout needs.
- A fixed 2-week window misses patterns that are shorter or longer than the
  window; the engine's pivots adapt to any width. Only ~27-30% of window signals
  were also found by the engine within 2 days, so they find different (worse) setups.
- Decision suggested: keep the pivot engine; do not add PIP or templates as
  signal sources.
