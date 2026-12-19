# Portfolio test: max 2 open trades, 20x leverage question

`python -m backtest.portfolio`. Sources: pattern engine (final rules, textbook,
retest) and RSI dip shorts (2 ATR stop, 4 ATR target). First come first served,
one trade per coin, fixed % of equity risked per trade, compounded.
Period with all filters warmed up: 2025-07-14 -> 2026-12-18 (~1.4 years).

| Sources | Risk/trade | Trades | Win | Avg R | Per year | Max DD |
|---|---|---|---|---|---|---|
| Pattern | 2% | 201 | 48.3% | +0.056 | 12% | 28% |
| Pattern | 3% | 201 | 48.3% | +0.056 | 15% | 41% |
| RSI dip shorts | 2% | 140 | 43.6% | +0.078 | 17% | 17% |
| RSI dip shorts | 3% | 140 | 43.6% | +0.078 | 23% | 26% |
| Both | 2% | 233 | 42.5% | -0.042 | -16% | 28% |

- With only 2 slots, most signals are skipped (201 of 643 pattern trades) and
  which ones get in is luck of timing: average R drops from +0.27 to +0.06.
  With 5 slots, pattern only: 389 trades, +0.14R, ~95%/yr at 2% risk, 41% DD.
- 50%/yr with 2 slots would need ~6%+ risk per trade, with 60%+ drawdowns.
- Leverage does not change R results when size is set by risk %. But at 20x,
  isolated margin liquidates at about a 4.5% move, and 62-64% of the stops are
  further than that (median stop 5-6%). So 20x isolated gets liquidated before
  the stop on most trades; use lower leverage (<= 10x) or cross margin with
  risk-based size.
