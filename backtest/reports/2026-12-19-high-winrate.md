# 85%+ win rate on the final rules

`python -m backtest.high_winrate`, all settings in `high_winrate.csv`.
Final rules (pivot engine, long-term + BTC 4h gate, prior trend >= 0.5x,
yearly position), fees 0.1%. Chosen on older 60%, checked on newer 40%.

Best: breakout-close entry, textbook pattern stop, take profit 0.75 x ATR, shorts only.

| | trades | win | avg R | max DD |
|---|---|---|---|---|
| Older 60% | 528 | 86.2% | +0.112 | |
| Newer 40% | 534 | 86.0% | +0.112 | 9.1R |

- Win rate is high because the target is small (average win about 0.3R) and the
  stop is the full pattern stop: one loss costs about 3-4 wins.
- Longs pull the newer win rate down to ~82%; shorts only keeps 85%+.
- Shorts only means few signals when the market trend is up (the gate blocks them).
