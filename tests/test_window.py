import numpy as np

from app.patterns import window as W
from tests.shapes import path


def test_pip_finds_turning_points():
    y = np.interp(np.arange(41), [0, 10, 20, 30, 40], [0, 10, 3, 9, 1])
    assert W.pip(y, 5) == [0, 10, 20, 30, 40]


def _arrays(df):
    return (df[c].to_numpy(float) for c in ("high", "low", "close"))


def test_pip_double_top_fires_on_break_bar_only():
    df = path([(0, 90), (20, 110), (40, 97), (62, 110), (82, 98), (83, 95)])
    h, l, c = _arrays(df)
    found = W.detect_pip(h[-84:], l[-84:], c[-84:], atr_now=1.2)
    dt = [m for m in found if m.kind == "double_top"]
    assert dt and dt[0].side == "short" and dt[0].stop > 110 and dt[0].target < dt[0].trigger
    # one bar earlier: no break yet
    assert not [m for m in W.detect_pip(h[-85:-1], l[-85:-1], c[-85:-1], 1.2) if m.kind == "double_top"]


def test_template_scores_prefer_matching_shape():
    xs, ys = zip(*W.TEMPLATES["head_shoulders"]["pts"])
    c = np.interp(np.linspace(0, 1, 84), xs, ys) * 20 + 100
    s = W.template_scores(c)
    assert s["head_shoulders"] > 0.99
    assert s["head_shoulders"] > s["inverse_head_shoulders"]
