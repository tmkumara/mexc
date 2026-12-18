# Algorithms - initial research defaults

RSI14: SMA seed then Wilder smoothing, close source, 200 completed candle warmup. Zones >=70 overbought, 60-<70 strong, >40-<60 neutral, >30-40 weak, <=30 oversold. Flat-series handling pending reference verification. ATR14 true range max(H-L, abs(H-prevClose), abs(L-prevClose)).

Pivots strict high/low extrema, left/right 2 minor, 3 primary, 5 major; confirm only after right candles close. Preserve pivot_time and confirmed_at. Min swing 1 ATR, equal tolerance .25 ATR, breakout buffer .15 ATR. HH+HL bullish, LH+LL bearish, equal range, conflict transitional, insufficient unknown. BOS trend break; CHoCH opposite protected swing break; close confirmation. Equal pivots, protected swing and ATR timing need exact implementation specification.

| Engine | Contexts | Defaults |
|---|---|---|
| Double | Double top/bottom | similarity .5 ATR, depth 1.5 ATR, separation 5-40 |
| Shoulders | H&S/inverse | shoulder .75 ATR, head 1 ATR, duration 15-100 |
| Wedge | rising/falling reversal and continuation | 2 touches each, 5 total, 30% contraction, 10-100 |
| Rectangle | bullish/bearish | 2 touches each, .5 ATR tolerance, height 1.5 ATR, 10-80 |
| Pennant | bullish/bearish | impulse 3 ATR in 2-10 bars, consolidation 5-30, retracement <=50% |
| Triangle | ascending/descending/symmetrical | 5 touches, 30% contraction, 10-100 |

All durations in 4H bars. Prior trend determines context; triangles bilateral until actual breakout. Confirm neckline/boundary close plus buffer. Geometry fitting, touch counting, slope tolerances and expiry need exact specification. FORMING -> READY -> BREAKOUT_CONFIRMED -> optional RETEST_CONFIRMED -> COMPLETED; INVALIDATED/EXPIRED alternatives. Preserve detections, group overlaps, suppress duplicates, conflicting direction WATCH.

Ranking weights: geometry quality 30, RSI 20, structure 20, volume 10, OI 10, liquidity 5, market context 5 (breadth and BTC allocation pending). Avoid double-counting volume/trend in geometry. Score >=75 with confirmed breakout, eligibility and directional consistency qualifies; >=80 strong, >=90 exceptional, >=60 watch. Missing evidence coverage policy pending; never substitute zero for missing. RVOL current completed volume / previous 20 mean; bands .8,1.2,1.5,2. Breadth RSI>=60 bullish, <=40 bearish; dominance >=60%. BTC rolling Pearson 4H returns 42/180 bars; strong >=.7, moderate .3-.7, weak abs<.3, inverse analogous. Relative strength and BTC volatility warnings; correlation not causation. OI/price direction heuristic not proof of positioning.

Candidate lifecycle DISCOVERED/TRACKING/DEVELOPING/READY/BREAKOUT_CONFIRMED/MONITORING/COMPLETED or INVALIDATED/EXPIRED. Reevaluate every completed candle. Signal WATCHING/QUALIFIED/SIGNAL_CREATED/ENTRY_OBSERVED/ACTIVE_MONITORING/TARGET_REACHED or STOP_REACHED/INVALIDATED/EXPIRED. Freeze original levels. Measured move: double height, head-neckline, rectangle height, triangle width, wedge structure, pennant impulse. T1 nearest structure, T2 measured move; proposed minimum RR 2. Track MFE/MAE, 4/8/24/48/72h outcomes; same-bar ambiguity explicit. Exact entry, expiry, partial targets and cost rules pending.

<!-- planning-supplement-v1 -->
## Pattern context catalogue
| ID | Context | Direction |
|---|---|---|
| PT01 | Double top | Bearish reversal |
| PT02 | Double bottom | Bullish reversal |
| PT03 | Head and shoulders | Bearish reversal |
| PT04 | Inverse head and shoulders | Bullish reversal |
| PT05 | Rising wedge | Bearish reversal |
| PT06 | Falling wedge | Bullish reversal |
| PT07 | Falling wedge | Bullish continuation |
| PT08 | Rising wedge | Bearish continuation |
| PT09 | Bullish rectangle | Bullish continuation |
| PT10 | Bearish rectangle | Bearish continuation |
| PT11 | Bullish pennant | Bullish continuation |
| PT12 | Bearish pennant | Bearish continuation |
| PT13 | Ascending triangle | Bilateral |
| PT14 | Descending triangle | Bilateral |
| PT15 | Symmetrical triangle | Bilateral |

Double formations use alternating H-L-H or L-H-L, neckline at reaction pivot. Shoulders use five alternating pivots and neckline through two reaction pivots. Wedges require same-direction converging boundaries. Rectangles require approximately horizontal boundaries. Pennants require impulse followed by converging consolidation. Ascending triangles have horizontal upper/rising lower; descending falling upper/horizontal lower; symmetrical falling upper/rising lower. Confirm actual close beyond boundary plus buffer. Prior trend and impulse determine reversal/continuation. Opposite boundary invalidation and expiry rules require detector-specific tests.

RSI directional evidence: recovering oversold bullish reversal, declining overbought bearish reversal, rising above 60 bullish continuation, falling below 40 bearish continuation; crossing 50 momentum; neutral consolidation. Geometry quality bands high >=80, medium >=60, low otherwise; exact geometry weights unresolved. Ranking score is not probability. Missing historical OI requires separately versioned reduced model and coverage policy, not zero imputation. RVOL denominator excludes breakout candle. OI changes use contract quantity adjusted for contract-size changes; price/OI quadrants are hypotheses only.

Candidate tiers: L0 all valid crypto; L1 liquidity-qualified patterns; L2 discovered persistent; L3 ready priority WS; L4 confirmed monitoring; L5 closed outcomes. Preserve score history and original projections. Virtual entry/stop/target ordering must be observable; unresolved same-bar outcomes ambiguous. No automatic parameter changes.
