# Pattern engine on 1D vs 4h (4 years)

`python -m backtest.daily_patterns`, rows in `daily_patterns.csv`. Same engine
and rules, textbook stop and target, 30-bar max hold (30 days on 1D), fees 0.1%.
1,911 daily breakouts (2023-01 -> 2026-12) vs 11,796 on 4h.

| Setup (retest entry) | 1D trades / win / avg R | 4h trades / win / avg R |
|---|---|---|
| Gate + kept rules, shorts | 113 / 28% / -0.38 | 670 / 54% / +0.23 |
| Strict regime + kept, shorts | 68 / 27% / -0.38 | 382 / 59% / +0.37 |
| Gate + kept rules, longs | 55 / 46% / +0.02 | 365 / 38% / -0.18 |
| Strict regime + kept, longs | 34 / 53% / +0.25 | 261 / 39% / -0.14 |
| Strict regime + kept, longs, close entry | 70 / 63% / +0.28 | 447 / 42% / -0.13 |

- On 1D the picture flips: bearish daily patterns taken in a bear market lose
  badly (they trigger after a big fall, and price bounces), while bullish daily
  patterns in a bull regime are positive.
- The daily long result rests on only 34-70 trades, mostly 2023-24, so it is a
  lead, not a rule.
- The best tested setup is still 4h bearish patterns in a strict bear regime.
- Idea worth testing next: use the 1D chart as a context filter for 4h signals
  (e.g. skip 4h shorts right after a daily breakdown).
