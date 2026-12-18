# Win-rate study (2026-12-19)

Data: MEXC 4h, 107 coins, 2024-12 to 2026-12. 8,018 fresh breakouts
(found no more than 3 bars after the break). Fees 0.1% round trip.
Settings chosen on the older 60% (to 2026-05-18), checked on the newer 40%.

## Generic rule (same for every pattern)

Filters: BTC 4h trend not against the trade, BTC 1D trend not against it,
coin 1D trend with it, breadth on its side of 50%, breakout volume >= 1.5x.
Entry at the breakout close, stop 3 x ATR, target 0.25 x measured move.

| Set | Data | Trades | Win | Avg R | Total R | Max DD |
| --- | --- | --- | --- | --- | --- | --- |
| All | older | 593 | 83.3% | +0.047 | +28.1 | 8.3 |
| All | newer | 337 | 86.4% | +0.076 | +25.6 | 7.0 |
| Shorts | older | 408 | 85.5% | +0.082 | +33.4 | 6.4 |
| Shorts | newer | 237 | 92.0% | +0.151 | +35.7 | 3.1 |
| Longs | older | 185 | 78.4% | -0.028 | -5.2 | 8.8 |
| Longs | newer | 100 | 73.0% | -0.100 | -10.0 | 11.5 |

Partial exit (50% at 0.25 x move, stop to breakeven, rest to 1.0 x move):
older 83.3% / +0.064R, newer 86.4% / +0.093R.

## Per-pattern picks (more knobs) overfit

Best setting per pattern chosen on older data: older 87.3% win / +0.148R,
newer 78.3% win / +0.020R, drawdown 20R. Not used.

## Caveat

High win rate comes from a near target (0.25 x move) and a wide stop
(3 x ATR): one loss costs about 4-12 wins. The edge per trade is small, so
fees and slippage matter. The two years were mostly bearish for alts.
