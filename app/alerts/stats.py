"""Backtest results per pattern, shown in alerts as context.

Source: backtest/final.py on 4 years of MEXC 4h data (2023-07 -> 2026-12),
final rules, retest entry, textbook stop and target, 0.1% fees.
"""

PATTERN_STATS = {
    # kind: (trades, win %, avg R)
    "bearish_pennant": (82, 45.1, 0.668),
    "bearish_rectangle": (155, 67.7, 0.249),
    "double_top": (197, 64.0, 0.197),
    "head_shoulders": (73, 52.1, 0.183),
    "rising_wedge": (163, 35.6, 0.071),
    "inverse_head_shoulders": (71, 45.1, 0.021),
    "bullish_rectangle": (93, 48.4, -0.067),
    "double_bottom": (97, 40.2, -0.221),
    "falling_wedge": (73, 28.8, -0.235),
    "bullish_pennant": (31, 9.7, -0.732),
}
