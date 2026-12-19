# RSI divergence and SMC/ICT (BOS + FVG retest), 1:2 risk/reward

`python -m backtest.divergence_smc`, rows in `divergence_smc.csv`. Same coins,
fees, older 60% / newer 40%. Stop at the swing (divergence) or beyond the FVG.

| Strategy | Filter | Older n / win / R | Newer n / win / R |
|---|---|---|---|
| RSI divergence | none | 2220 / 39.1% / -0.03 | 1729 / 38.3% / -0.05 |
| RSI divergence shorts | none | 1002 / 42.8% / -0.01 | 716 / 45.1% / +0.08 |
| RSI divergence | gate | 232 / 33.6% / -0.23 | 312 / 44.2% / +0.10 |
| SMC BOS + FVG retest | none | 2241 / 30.6% / -0.18 | 1720 / 29.0% / -0.26 |
| SMC BOS + FVG retest | gate | 509 / 33.4% / -0.10 | 576 / 27.8% / -0.28 |

- Neither is positive on both periods. SMC FVG retests lose clearly: price
  often fills the gap and keeps going through the stop.
- Divergence shorts are near break-even. Not better than the pattern engine or
  the RSI dip.
