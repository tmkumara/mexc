import numpy as np
import pytest

from app.patterns import engine
from app.patterns.geometry import Line, Pivot, PivotTracker, find_pivots
from app.indicators import atr
from tests.shapes import path

CASES = {
    "double_bottom": [(0, 130), (20, 110), (30, 120), (40, 110), (55, 128)],
    "double_top": [(0, 100), (20, 120), (30, 110), (40, 120), (55, 102)],
    "head_shoulders": [(0, 95), (15, 115), (22, 105), (32, 122), (42, 105), (50, 114), (62, 95)],
    "inverse_head_shoulders": [(0, 135), (15, 115), (22, 125), (32, 108), (42, 125), (50, 116), (62, 135)],
    "falling_wedge": [(0, 140), (8, 120), (16, 130), (24, 114), (32, 123), (40, 110), (46, 118), (52, 112), (62, 128)],
    "rising_wedge": [(0, 90), (8, 110), (16, 100), (24, 116), (32, 107), (40, 120), (46, 112), (52, 118), (62, 102)],
    "bullish_rectangle": [(0, 85), (12, 110), (20, 100), (30, 110), (38, 100), (46, 110), (52, 101), (60, 118)],
    "bearish_rectangle": [(0, 125), (12, 100), (20, 110), (30, 100), (38, 110), (46, 100), (52, 109), (60, 92)],
    "bullish_pennant": [(0, 100), (10, 100), (16, 130), (19, 124), (22, 129), (25, 125), (28, 128), (34, 140)],
    "bearish_pennant": [(0, 140), (10, 140), (16, 110), (19, 116), (22, 111), (25, 115), (28, 112), (34, 100)],
}
SIDE = {"double_bottom": "long", "double_top": "short", "head_shoulders": "short",
        "inverse_head_shoulders": "long", "falling_wedge": "long", "rising_wedge": "short",
        "bullish_rectangle": "long", "bearish_rectangle": "short",
        "bullish_pennant": "long", "bearish_pennant": "short"}


@pytest.mark.parametrize("kind", list(CASES))
def test_detects_each_pattern_and_breakout(kind):
    df = path(CASES[kind])
    best = max((m for m in engine.detect(df) if m.kind == kind), key=lambda m: m.score, default=None)
    assert best is not None, f"{kind} not found"
    assert best.status == "broken_out" and best.side == SIDE[kind]
    assert 0 < best.score <= 100
    entry = best.breakout_close
    if best.side == "long":
        assert best.stop < entry < best.target
    else:
        assert best.target < entry < best.stop


@pytest.mark.parametrize("kind", ["double_bottom", "head_shoulders", "falling_wedge", "bullish_pennant"])
def test_forming_before_breakout(kind):
    pts = CASES[kind]
    cut = pts[-1][0] - (pts[-1][0] - pts[-2][0]) // 2 - 2  # stop before the breakout leg ends
    df = path(pts).iloc[:cut]
    ms = [m for m in engine.detect(df) if m.kind == kind]
    assert ms and all(m.status in ("forming", "broken_out") for m in ms)


def test_no_lookahead():
    df = path(CASES["inverse_head_shoulders"])
    for t in (40, 50, 55, 60):
        full = engine.detect(df, as_of=t)
        cut = engine.detect(df.iloc[:t + 1])
        assert [(m.kind, m.status, m.breakout_idx) for m in full] == \
               [(m.kind, m.status, m.breakout_idx) for m in cut]


def test_straight_trend_has_no_patterns():
    df = path([(0, 100), (120, 160)], wiggle=0.0)
    assert engine.detect(df) == []


def test_failed_double_bottom():
    # Second low breaks far below the first: the pattern is killed.
    df = path([(0, 130), (20, 110), (30, 120), (40, 110), (45, 116), (55, 95)])
    assert not [m for m in engine.detect(df) if m.kind == "double_bottom" and m.status == "broken_out"]


def test_pivot_tracker_matches_batch():
    df = path(CASES["falling_wedge"])
    h, l, a = df["high"].to_numpy(), df["low"].to_numpy(), atr(df)
    tr = PivotTracker(h, l, a)
    for t in range(len(df)):
        assert tr.advance(t) == find_pivots(h, l, a, upto=t)


def test_line_helpers():
    ln = Line.through(Pivot(0, 10.0, "L"), Pivot(10, 20.0, "L"))
    assert ln.at(5) == 15.0
    fit = Line.fit([Pivot(0, 1.0, "H"), Pivot(1, 2.0, "H"), Pivot(2, 3.0, "H")])
    assert fit.slope == pytest.approx(1.0) and fit.max_error([Pivot(3, 4.0, "H")]) == pytest.approx(0.0)


def test_geometry_json_roundtrip():
    import json
    df = path(CASES["double_bottom"])
    m = next(m for m in engine.detect(df) if m.kind == "double_bottom")
    g = json.loads(engine.geometry_json(m, df.index.to_numpy()))
    assert g["trigger"] == "neckline" and len(g["pivots"]) == 3 and g["breakout_time"]
