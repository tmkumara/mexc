# Non-pattern strategies with fixed 1:2 risk/reward

`python -m backtest.no_pattern`, all rows in `no_pattern.csv`. Same 107 coins,
2 years of 4h, fees 0.1%, entry at signal close, stop k x ATR, target 2k x ATR,
30-candle max hold, long-term + BTC 4h gate. Older 60% vs newer 40%.

Best (positive on both periods):

| Strategy | Stop | Side | Older n / win / R | Newer n / win / R | Newer DD |
|---|---|---|---|---|---|
| RSI dip in trend | 2 ATR | short | 506 / 50.0% / +0.23 | 402 / 47.3% / +0.20 | 34R |
| RSI dip in trend | 2 ATR | both | 552 / 47.8% / +0.19 | 548 / 43.8% / +0.11 | 34R |
| EMA20 pullback | 1.5 ATR | short | 2269 / 40.6% / +0.08 | 2307 / 44.0% / +0.18 | 202R |
| Pattern engine (textbook) | pattern | both | 307 / 55.4% / +0.23 | 336 / 54.2% / +0.29 | 45R |

- Break-even win rate at 1:2 with fees is about 35%; RSI dip shorts sit at 47-50%.
- Donchian breakouts and Bollinger squeezes are near zero.
- Pullback fires on many coins at the same moment, so drawdown is large; it
  would need a limit on open trades.
- Shorts again carry the edge; longs are weak in this 2-year sample.
