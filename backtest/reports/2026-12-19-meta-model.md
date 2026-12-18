# Win-predictor (meta-label) model

`python -m backtest.meta_model` (LightGBM, CPU, ~3 s). Signals: pattern engine
(retest, textbook SL/TP) and RSI dip (2 ATR / 4 ATR). Features: market context
(breadth, BTC trends and 24h move, average RSI), coin trend, pattern score,
width, volume, RSI, prior trend, height, yearly position, risk in ATR, planned RR.
Trained on older 60% only; numbers below are newer 40%.

Model on all signals (replacing the rules):

| | n | win | avg R |
|---|---|---|---|
| Pattern, rule filters | 336 | 54.2% | +0.29 |
| Pattern, model only (p >= 0.74) | 65 | 43.1% | -0.16 |
| RSI dip shorts, rule filters | 402 | 47.3% | +0.20 |
| RSI dip, model only (p >= 0.6) | 220 | 45.9% | +0.15 |

Model as a ranker on signals that already pass the rules (avg of 5 seeds,
cut-off from older data only):

| | n | win | avg R | DD |
|---|---|---|---|---|
| Pattern, all rule-passing | 336 | 54.2% | +0.29 | 45R |
| Pattern, model top 70% | 265 | 57.0% | +0.30 | 31R |
| Pattern, model top 50% | 90 | 59.3% | +0.44 | 16R |
| RSI dip, model top 50% | 186 | 47.0% | +0.14 | 20R |

- The model cannot replace the rules. As a ranker it trims drawdown on pattern
  signals and lifts win rate a little; the top-50% result rests on ~90 trades.
- It does not help RSI dip.
- Useful for choosing which signal gets a slot when only 2 trades can be open.
