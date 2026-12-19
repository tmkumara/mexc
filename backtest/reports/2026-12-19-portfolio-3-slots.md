# Portfolio: 3 slots, first-come vs model-picked

`python -m backtest.portfolio_slots`. Model scores are walk-forward (each month
scored by a model trained only on trades closed before it; 120+ trades needed,
so the model is active from 2026-01-02). All rows cover 2026-01-02 -> 2026-12-18
(~1 year). Risk % of equity per trade, compounded, max 3 open, one per coin.

| Sources | Pick | Risk | Trades | Win | Avg R | Return | Max DD |
|---|---|---|---|---|---|---|---|
| Pattern | first-come | 2% | 205 | 49.3% | +0.10 | +36% | 40% |
| Pattern | model p >= 0.5 | 2% | 133 | 60.2% | +0.34 | +132% | 16% |
| Pattern | model p >= 0.5 | 3% | 133 | 60.2% | +0.34 | +239% | 23% |
| RSI dip shorts | first-come | 2% | 163 | 43.6% | +0.13 | +47% | 22% |
| RSI dip shorts | model p >= 0.5 | 2% | 130 | 40.8% | +0.03 | +3% | 17% |
| Both | model p >= 0.5 | 2% | 196 | 51.5% | +0.25 | +146% | 16% |

- Best: pattern signals, skip any with model chance < 50%, 3 slots, 2% risk.
- The model does not help RSI dip; adding RSI dip to patterns adds nothing.
- Caveats: only ~1 year with the model active, mostly a falling market (shorts),
  fees 0.1% but no extra slippage or funding; 3 slots x 2% = up to 6% at risk.
