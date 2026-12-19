"""Fixed-window pattern detection: look only at the last N candles (default 84
x 4h = 2 weeks) and decide whether they form a pattern that breaks out on the
last candle.

Two methods:
- PIP (perceptually important points): pick the 5-7 points that best describe
  the window's shape, then apply the textbook rules to those points.
- Template matching: correlate the normalised window with ideal shapes.

Both only use candles up to the current one.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

WINDOW = 84


@dataclass
class WindowMatch:
    kind: str
    side: str
    method: str          # pip | template
    trigger: float       # breakout level at the current bar
    stop: float
    target: float
    score: float         # template correlation, or 1.0 for PIP
    points: list         # (index in window, price) for drawing
    slope: float = 0.0   # trigger line change per bar (0 = horizontal)


def pip(y: np.ndarray, k: int) -> list[int]:
    """Indices of the k perceptually important points (vertical distance)."""
    n = len(y)
    idx = [0, n - 1]
    while len(idx) < k:
        best, best_i = -1.0, None
        for a, b in zip(idx[:-1], idx[1:]):
            if b - a < 2:
                continue
            xs = np.arange(a + 1, b)
            line = y[a] + (y[b] - y[a]) * (xs - a) / (b - a)
            d = np.abs(y[a + 1:b] - line)
            j = int(d.argmax())
            if d[j] > best:
                best, best_i = d[j], a + 1 + j
        if best_i is None:
            break
        idx = sorted(idx + [best_i])
    return idx


def _line_at(i1, p1, i2, p2, x):
    return p1 + (p2 - p1) * (x - i1) / (i2 - i1)


def detect_pip(high, low, close, atr_now, min_height_atr=1.5, buf=0.3) -> list[WindowMatch]:
    """Rules on PIPs of the closes. The last point is the current candle, which
    must be the first close beyond the trigger level."""
    n = len(close)
    out: list[WindowMatch] = []
    c, a = close, atr_now
    last, prev = c[-1], c[-2]

    # Double top / bottom on 5 points: start, top1, valley, top2, now
    i = pip(c, 5)
    if len(i) == 5:
        p = c[i]
        if p[1] > p[2] < p[3]:  # double top
            top, valley = max(p[1], p[3]), p[2]
            h = top - valley
            if (h >= min_height_atr * a and abs(p[1] - p[3]) <= max(0.6 * a, 0.15 * h)
                    and p[0] < valley and last < valley <= prev):
                stop = high[i[1]:].max() + buf * a
                out.append(WindowMatch("double_top", "short", "pip", valley, stop, valley - h, 1.0,
                                       list(zip(i, p))))
        if p[1] < p[2] > p[3]:  # double bottom
            bot, peak = min(p[1], p[3]), p[2]
            h = peak - bot
            if (h >= min_height_atr * a and abs(p[1] - p[3]) <= max(0.6 * a, 0.15 * h)
                    and p[0] > peak and last > peak >= prev):
                stop = low[i[1]:].min() - buf * a
                out.append(WindowMatch("double_bottom", "long", "pip", peak, stop, peak + h, 1.0,
                                       list(zip(i, p))))

    # 7 points: start, 5 swings, now
    i = pip(c, 7)
    if len(i) == 7:
        p = c[i]
        tops_first = p[1] > p[2]
        alt = all((p[j] > p[j + 1]) == (tops_first if j % 2 else not tops_first) for j in range(1, 5))
        if alt and tops_first:
            hs, ls = [p[1], p[3], p[5]], [p[2], p[4]]
            # head and shoulders top
            nl_now = _line_at(i[2], p[2], i[4], p[4], n - 1)
            nl_prev = _line_at(i[2], p[2], i[4], p[4], n - 2)
            height = p[3] - _line_at(i[2], p[2], i[4], p[4], i[3])
            if (p[3] > max(p[1], p[5]) and abs(p[1] - p[5]) <= 0.35 * height
                    and height >= min_height_atr * a and p[0] < min(ls)
                    and last < nl_now <= prev + (nl_now - nl_prev)):
                stop = high[i[5]:].max() + buf * a
                out.append(WindowMatch("head_shoulders", "short", "pip", nl_now, stop, nl_now - height,
                                       1.0, list(zip(i, p)), nl_now - nl_prev))
            # rectangle (tops and bottoms flat)
            h = np.mean(hs) - np.mean(ls)
            if (h >= min_height_atr * a and np.ptp(hs) <= 0.25 * h and np.ptp(ls) <= 0.25 * h):
                top, bot = max(hs), min(ls)
                if p[0] < bot - 0.5 * h and last > top >= prev:
                    out.append(WindowMatch("bullish_rectangle", "long", "pip", top, bot - buf * a, top + h,
                                           1.0, list(zip(i, p))))
                if p[0] > top + 0.5 * h and last < bot <= prev:
                    out.append(WindowMatch("bearish_rectangle", "short", "pip", bot, top + buf * a, bot - h,
                                           1.0, list(zip(i, p))))
            # rising wedge: higher highs and higher lows, converging; break below the lower line
            if p[1] < p[3] < p[5] and p[2] < p[4]:
                up_s = (p[5] - p[1]) / (i[5] - i[1])
                lo_s = (p[4] - p[2]) / (i[4] - i[2])
                lo_now = _line_at(i[2], p[2], i[4], p[4], n - 1)
                lo_prev = _line_at(i[2], p[2], i[4], p[4], n - 2)
                h0 = p[1] - _line_at(i[2], p[2], i[4], p[4], i[1])
                if lo_s > up_s > 0 and h0 >= min_height_atr * a and last < lo_now and prev >= lo_prev:
                    out.append(WindowMatch("rising_wedge", "short", "pip", lo_now, high[i[5]:].max() + buf * a,
                                           min(p[0], p[2]), 1.0, list(zip(i, p)), lo_now - lo_prev))
        if alt and not tops_first:
            ls, hs = [p[1], p[3], p[5]], [p[2], p[4]]
            nl_now = _line_at(i[2], p[2], i[4], p[4], n - 1)
            nl_prev = _line_at(i[2], p[2], i[4], p[4], n - 2)
            height = _line_at(i[2], p[2], i[4], p[4], i[3]) - p[3]
            if (p[3] < min(p[1], p[5]) and abs(p[1] - p[5]) <= 0.35 * height
                    and height >= min_height_atr * a and p[0] > max(hs)
                    and last > nl_now >= prev + (nl_now - nl_prev)):
                stop = low[i[5]:].min() - buf * a
                out.append(WindowMatch("inverse_head_shoulders", "long", "pip", nl_now, stop, nl_now + height,
                                       1.0, list(zip(i, p)), nl_now - nl_prev))
            h = np.mean(hs) - np.mean(ls)
            if (h >= min_height_atr * a and np.ptp(hs) <= 0.25 * h and np.ptp(ls) <= 0.25 * h):
                top, bot = max(hs), min(ls)
                if p[0] < bot - 0.5 * h and last > top >= prev:
                    out.append(WindowMatch("bullish_rectangle", "long", "pip", top, bot - buf * a, top + h,
                                           1.0, list(zip(i, p))))
                if p[0] > top + 0.5 * h and last < bot <= prev:
                    out.append(WindowMatch("bearish_rectangle", "short", "pip", bot, top + buf * a, bot - h,
                                           1.0, list(zip(i, p))))
            # falling wedge: lower lows and lower highs, converging; break above the upper line
            if p[1] > p[3] > p[5] and p[2] > p[4]:
                lo_s = (p[5] - p[1]) / (i[5] - i[1])
                up_s = (p[4] - p[2]) / (i[4] - i[2])
                up_now = _line_at(i[2], p[2], i[4], p[4], n - 1)
                up_prev = _line_at(i[2], p[2], i[4], p[4], n - 2)
                h0 = _line_at(i[2], p[2], i[4], p[4], i[1]) - p[1]
                if up_s < lo_s < 0 and h0 >= min_height_atr * a and last > up_now and prev <= up_prev:
                    out.append(WindowMatch("falling_wedge", "long", "pip", up_now, low[i[5]:].min() - buf * a,
                                           max(p[0], p[2]), 1.0, list(zip(i, p)), up_now - up_prev))
    return out


# ── template matching ──────────────────────────────────────────────────────
# Ideal shapes on a 0..1 x 0..1 grid, ending just after the breakout.
# trig = breakout level (y), meas = measured-move height (y units).
TEMPLATES = {
    "double_top": dict(side="short", trig=0.45, meas=0.55,
                       pts=[(0, 0.15), (0.3, 1), (0.5, 0.45), (0.75, 1), (0.95, 0.47), (1, 0.32)]),
    "head_shoulders": dict(side="short", trig=0.4, meas=0.6,
                           pts=[(0, 0.1), (0.2, 0.72), (0.35, 0.4), (0.5, 1), (0.65, 0.4), (0.8, 0.72),
                                (0.95, 0.42), (1, 0.28)]),
    "rising_wedge": dict(side="short", trig=None, meas=None,
                         pts=[(0, 0), (0.15, 0.5), (0.3, 0.3), (0.45, 0.72), (0.6, 0.55), (0.75, 0.88),
                              (0.85, 0.78), (0.93, 0.95), (1, 0.62)]),
    "bearish_rectangle": dict(side="short", trig=0.2, meas=0.6,
                              pts=[(0, 1), (0.15, 0.22), (0.3, 0.8), (0.45, 0.2), (0.6, 0.8), (0.75, 0.22),
                                   (0.9, 0.78), (1, 0.0)]),
}


def _mirror(t):
    return dict(side="long" if t["side"] == "short" else "short",
                trig=None if t["trig"] is None else 1 - t["trig"], meas=t["meas"],
                pts=[(x, 1 - y) for x, y in t["pts"]])


TEMPLATES.update({
    "double_bottom": _mirror(TEMPLATES["double_top"]),
    "inverse_head_shoulders": _mirror(TEMPLATES["head_shoulders"]),
    "falling_wedge": _mirror(TEMPLATES["rising_wedge"]),
    "bullish_rectangle": _mirror(TEMPLATES["bearish_rectangle"]),
})
_CURVES: dict[tuple, np.ndarray] = {}


def _curve(name: str, n: int) -> np.ndarray:
    key = (name, n)
    if key not in _CURVES:
        xs, ys = zip(*TEMPLATES[name]["pts"])
        _CURVES[key] = np.interp(np.linspace(0, 1, n), xs, ys)
    return _CURVES[key]


def template_scores(close: np.ndarray) -> dict[str, float]:
    lo, hi = close.min(), close.max()
    if hi <= lo:
        return {k: 0.0 for k in TEMPLATES}
    z = (close - lo) / (hi - lo)
    return {k: float(np.corrcoef(z, _curve(k, len(z)))[0, 1]) for k in TEMPLATES}


def detect_template(high, low, close, atr_now, scores_now, scores_prev, threshold=0.85,
                    min_height_atr=1.5, buf=0.3) -> list[WindowMatch]:
    """Fires when a template's correlation first crosses the threshold."""
    out = []
    lo, hi = close.min(), close.max()
    rng = hi - lo
    if rng < min_height_atr * atr_now:
        return out
    n = len(close)
    for k, t in TEMPLATES.items():
        if scores_now[k] < threshold or scores_prev.get(k, 0) >= threshold:
            continue
        last = close[-1]
        recent = slice(int(n * 0.6), n)
        if t["side"] == "short":
            stop = high[recent].max() + buf * atr_now
            trig = lo + t["trig"] * rng if t["trig"] is not None else last
            target = trig - t["meas"] * rng if t["meas"] is not None else lo + 0.05 * rng
            if last >= trig + 1e-12 and t["trig"] is not None:
                continue
        else:
            stop = low[recent].min() - buf * atr_now
            trig = lo + t["trig"] * rng if t["trig"] is not None else last
            target = trig + t["meas"] * rng if t["meas"] is not None else hi - 0.05 * rng
            if last <= trig - 1e-12 and t["trig"] is not None:
                continue
        out.append(WindowMatch(k, t["side"], "template", trig, stop, target, scores_now[k], []))
    return out
