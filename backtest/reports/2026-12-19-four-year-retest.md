# 4-year re-test (Dec 2022 -> Dec 2026)

`python -m backtest.fetch_history --days 1460 --timeframes 4h,1d`, then
`backtest.events base pct_checks`, `backtest.no_pattern`, `backtest.final`,
`backtest.portfolio_slots`. 109 coins (today's liquid MEXC perps), but only 33
have the full 4 years; the rest listed later. Signals start mid-2023 (warm-up).

## Final rules (pattern engine, retest, textbook SL/TP, gate, prior, year pos)

| Year | Longs n / avg R / win | Shorts n / avg R / win |
|---|---|---|
| 2023 | 70 / -0.03 / 46% | 33 / -0.42 / 30% |
| 2024 | 156 / -0.18 / 39% | 43 / -0.40 / 35% |
| 2025 | 74 / -0.23 / 37% | 174 / +0.11 / 48% |
| 2026 | 65 / -0.28 / 32% | 420 / +0.41 / 61% |

Older 60% (2023-mid 2025): 550 trades, 41.5%, -0.11R. Newer 40%: 485, 56.9%, +0.31R.

## 3 slots, walk-forward model (active from Feb 2024)

| Setup | Trades | Win | Avg R | Per year | Max DD | By year |
|---|---|---|---|---|---|---|
| Pattern, first-come, 2% | 422 | 46.0% | -0.04 | -14% | 67% | 2024 -25%, 2025 -26%, 2026 +18% |
| Pattern, model p>=0.5, 2% | 231 | 56.7% | +0.12 | +19% | 26% | 2024 -7%, 2025 -1%, 2026 +79% |
| RSI dip shorts, first-come, 2% | 244 | 39.8% | 0.00 | -4% | 38% | 2024 -23%, 2025 -7%, 2026 +28% |

## What this means
- The 2-year results came from one regime: the 2025-26 fall. In 2023-24 the
  same rules lost money on both sides.
- Long patterns lost in every year, even in the 2023-24 rise.
- The model helps (cuts 2024-25 losses to about flat) but cannot make the bad
  years positive. Higher cut-offs (p >= 0.55) look better but were picked after
  seeing results.
- The universe is today's coins (survivorship), and 2023-24 has only ~33 coins.
