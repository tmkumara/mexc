"""The 10 chart patterns, as rules over alternating pivots.

Stops and targets follow the textbook rules (as in the reference sheet):
double top/bottom: stop beyond the tops/bottoms, target = height from neckline;
head and shoulders: stop beyond the right shoulder, target = head-to-neckline
height; wedges: stop beyond the last swing, target = start of the wedge;
rectangles: stop beyond the opposite side, target = range height; pennants:
stop beyond the pennant's last swing, target = pole length from the breakout.

Each detector looks at a run of consecutive pivots and, if the shape fits,
returns a `Candidate`: its lines, the breakout (trigger) line, the target
measure, the stop, and the level that kills the pattern before a breakout.
Breakout tracking and scoring happen in `engine.py`.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from mexc_scanner.main_patterns.geometry import Line, Pivot


@dataclass(frozen=True)
class Params:
    equal_tol_atr: float = 0.6      # "equal" tops / bottoms
    min_height_atr: float = 1.5     # pattern must be at least this tall
    min_width: int = 8              # bars from first to last pivot
    max_width: int = 120
    line_tol_atr: float = 0.5       # max distance of a pivot from its fitted line
    break_atr: float = 0.2          # close must clear the trigger line by this much
    stop_buffer_atr: float = 0.3
    pole_min_atr: float = 4.0       # pennant pole
    pole_max_bars: int = 15
    pennant_max_bars: int = 30
    max_wait_bars: int = 30         # bars after the last pivot to wait for a breakout
    # Research options (Bulkowski), switchable so the backtest can compare them.
    adjusted_targets: bool = False  # target = height x the pattern's hit rate
    strict_touches: bool = False    # rectangles need 5 pivots (3 + 2), like wedges
    armpit_trigger: bool = False    # H&S: trigger at the right armpit when the neckline slopes away
    pct_checks: bool = False        # double top/bottom: tops within 3%, valley at least 3% deep
    pivot_scales: tuple = (3,)      # pivot window sizes (bars each side)


# Share of patterns reaching the full measured move (Bulkowski, bull markets).
# Used as the target factor when Params.adjusted_targets is on.
TARGET_FACTOR = {
    "double_top": 0.43,
    "double_bottom": 0.69,
    "head_shoulders": 0.51,
    "inverse_head_shoulders": 0.51,  # no figure loaded; mirror of the top
    "bullish_rectangle": 0.78,
    "bearish_rectangle": 0.54,
    "bullish_pennant": 0.35,
    "bearish_pennant": 0.32,
}


@dataclass
class Candidate:
    kind: str
    side: str                        # long | short
    label: str                       # reversal | continuation
    pivots: list[Pivot]
    lines: dict[str, Line]           # named lines for drawing
    trigger: Line                    # breakout line
    measure: float                   # target distance from the trigger level at breakout
    stop: float
    invalid_above: float | None      # pre-breakout kill levels (close beyond)
    invalid_below: float | None
    expire_idx: int
    symmetry: float                  # 0..1, kind-specific
    line_fit: float = 1.0            # 0..1
    extra: dict = field(default_factory=dict)

    @property
    def start_idx(self) -> int:
        return self.pivots[0].idx

    @property
    def end_idx(self) -> int:
        return self.pivots[-1].idx


Arrays = tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]  # high, low, close, atr


def _kinds(pv: list[Pivot]) -> str:
    return "".join(p.kind for p in pv)


def _width_ok(pv: list[Pivot], prm: Params) -> bool:
    w = pv[-1].idx - pv[0].idx
    return prm.min_width <= w <= prm.max_width


def _came_from_below(low: np.ndarray, start: int, width: int, level: float) -> bool:
    lo = max(0, start - max(width, 10))
    return start > lo and low[lo:start].min() < level


def _came_from_above(high: np.ndarray, start: int, width: int, level: float) -> bool:
    lo = max(0, start - max(width, 10))
    return start > lo and high[lo:start].max() > level


def _expire(pv: list[Pivot], prm: Params, extra_limit: int | None = None) -> int:
    w = pv[-1].idx - pv[0].idx
    e = pv[-1].idx + min(prm.max_wait_bars, max(w, 6))
    return min(e, extra_limit) if extra_limit is not None else e


# ── double top / bottom ────────────────────────────────────────────────────

def double_top(pv: list[Pivot], arr: Arrays, prm: Params) -> Candidate | None:
    if _kinds(pv) != "HLH" or not _width_ok(pv, prm):
        return None
    high, low, _, atr = arr
    h1, nl, h2 = pv
    a = atr[h2.idx]
    top = max(h1.price, h2.price)
    height = top - nl.price
    if abs(h1.price - h2.price) > prm.equal_tol_atr * a or height < prm.min_height_atr * a:
        return None
    if prm.pct_checks and (abs(h1.price - h2.price) / top > 0.03 or height / top < 0.03
                           or height < 2 * a):
        return None
    width = h2.idx - h1.idx
    if not _came_from_below(low, h1.idx, width, nl.price):
        return None
    neck = Line(0.0, nl.price)
    return Candidate(
        kind="double_top", side="short", label="reversal", pivots=pv,
        lines={"neckline": neck, "tops": Line.through(h1, h2)},
        trigger=neck, measure=height,
        stop=top + prm.stop_buffer_atr * a,
        invalid_above=top + prm.equal_tol_atr * a, invalid_below=None,
        expire_idx=_expire(pv, prm),
        symmetry=_pair_symmetry(h1, nl, h2, a, prm),
    )


def double_bottom(pv: list[Pivot], arr: Arrays, prm: Params) -> Candidate | None:
    if _kinds(pv) != "LHL" or not _width_ok(pv, prm):
        return None
    high, low, _, atr = arr
    l1, nl, l2 = pv
    a = atr[l2.idx]
    bottom = min(l1.price, l2.price)
    height = nl.price - bottom
    if abs(l1.price - l2.price) > prm.equal_tol_atr * a or height < prm.min_height_atr * a:
        return None
    if prm.pct_checks and (abs(l1.price - l2.price) / bottom > 0.03 or height / nl.price < 0.03
                           or height < 2 * a):
        return None
    width = l2.idx - l1.idx
    if not _came_from_above(high, l1.idx, width, nl.price):
        return None
    neck = Line(0.0, nl.price)
    return Candidate(
        kind="double_bottom", side="long", label="reversal", pivots=pv,
        lines={"neckline": neck, "bottoms": Line.through(l1, l2)},
        trigger=neck, measure=height,
        stop=bottom - prm.stop_buffer_atr * a,
        invalid_above=None, invalid_below=bottom - prm.equal_tol_atr * a,
        expire_idx=_expire(pv, prm),
        symmetry=_pair_symmetry(l1, nl, l2, a, prm),
    )


def _pair_symmetry(p1: Pivot, mid: Pivot, p2: Pivot, a: float, prm: Params) -> float:
    price = 1 - abs(p1.price - p2.price) / (prm.equal_tol_atr * a)
    t1, t2 = mid.idx - p1.idx, p2.idx - mid.idx
    timing = min(t1, t2) / max(t1, t2)
    return float(np.clip(0.6 * price + 0.4 * timing, 0, 1))


# ── head and shoulders ─────────────────────────────────────────────────────

def head_shoulders(pv: list[Pivot], arr: Arrays, prm: Params) -> Candidate | None:
    if _kinds(pv) != "HLHLH" or not _width_ok(pv, prm):
        return None
    high, low, _, atr = arr
    ls, n1, head, n2, rs = pv
    a = atr[rs.idx]
    if head.price < max(ls.price, rs.price) + 0.5 * a:
        return None
    if abs(ls.price - rs.price) > 2 * prm.equal_tol_atr * a:
        return None
    neck = Line.through(n1, n2)
    height = head.price - neck.at(head.idx)
    if height < prm.min_height_atr * a:
        return None
    # Shoulders must stand clearly above the neckline, and the neckline can't be steep.
    if min(ls.price - neck.at(ls.idx), rs.price - neck.at(rs.idx)) < 0.4 * height:
        return None
    if abs(n2.price - n1.price) > 0.5 * height:
        return None
    width = rs.idx - ls.idx
    if not _came_from_below(low, ls.idx, width, min(n1.price, n2.price)):
        return None
    trigger = neck
    if prm.armpit_trigger and neck.slope < 0:   # sloping down: break at the right armpit
        trigger = Line(0.0, n2.price)
    return Candidate(
        kind="head_shoulders", side="short", label="reversal", pivots=pv,
        lines={"neckline": neck, **({"armpit": trigger} if trigger is not neck else {})},
        trigger=trigger, measure=height,
        stop=rs.price + prm.stop_buffer_atr * a,
        invalid_above=head.price, invalid_below=None,
        expire_idx=_expire(pv, prm),
        symmetry=_hs_symmetry(ls, head, rs, a, prm),
    )


def inverse_head_shoulders(pv: list[Pivot], arr: Arrays, prm: Params) -> Candidate | None:
    if _kinds(pv) != "LHLHL" or not _width_ok(pv, prm):
        return None
    high, low, _, atr = arr
    ls, n1, head, n2, rs = pv
    a = atr[rs.idx]
    if head.price > min(ls.price, rs.price) - 0.5 * a:
        return None
    if abs(ls.price - rs.price) > 2 * prm.equal_tol_atr * a:
        return None
    neck = Line.through(n1, n2)
    height = neck.at(head.idx) - head.price
    if height < prm.min_height_atr * a:
        return None
    if min(neck.at(ls.idx) - ls.price, neck.at(rs.idx) - rs.price) < 0.4 * height:
        return None
    if abs(n2.price - n1.price) > 0.5 * height:
        return None
    width = rs.idx - ls.idx
    if not _came_from_above(high, ls.idx, width, max(n1.price, n2.price)):
        return None
    trigger = neck
    if prm.armpit_trigger and neck.slope > 0:   # sloping up: break at the right armpit
        trigger = Line(0.0, n2.price)
    return Candidate(
        kind="inverse_head_shoulders", side="long", label="reversal", pivots=pv,
        lines={"neckline": neck, **({"armpit": trigger} if trigger is not neck else {})},
        trigger=trigger, measure=height,
        stop=rs.price - prm.stop_buffer_atr * a,
        invalid_above=None, invalid_below=head.price,
        expire_idx=_expire(pv, prm),
        symmetry=_hs_symmetry(ls, head, rs, a, prm),
    )


def _hs_symmetry(ls: Pivot, head: Pivot, rs: Pivot, a: float, prm: Params) -> float:
    price = 1 - abs(ls.price - rs.price) / (2 * prm.equal_tol_atr * a)
    t1, t2 = head.idx - ls.idx, rs.idx - head.idx
    timing = min(t1, t2) / max(t1, t2)
    return float(np.clip(0.5 * price + 0.5 * timing, 0, 1))


# ── wedges, rectangles, pennants (line patterns) ───────────────────────────

def _split(pv: list[Pivot]) -> tuple[list[Pivot], list[Pivot]]:
    return [p for p in pv if p.kind == "H"], [p for p in pv if p.kind == "L"]


def _fit_lines(pv: list[Pivot], a: float, prm: Params):
    highs, lows = _split(pv)
    if len(highs) < 2 or len(lows) < 2:
        return None
    upper, lower = Line.fit(highs), Line.fit(lows)
    err = max(upper.max_error(highs), lower.max_error(lows))
    if err > prm.line_tol_atr * a:
        return None
    return highs, lows, upper, lower, 1 - err / (prm.line_tol_atr * a)


def _apex(upper: Line, lower: Line) -> float | None:
    ds = upper.slope - lower.slope
    if ds == 0:
        return None
    return (lower.intercept - upper.intercept) / ds


def _converging(pv, upper: Line, lower: Line, a: float, prm: Params) -> bool:
    s, e = pv[0].idx, pv[-1].idx
    h0, h1 = upper.at(s) - lower.at(s), upper.at(e) - lower.at(e)
    return h0 >= prm.min_height_atr * a and 0 < h1 < 0.8 * h0


def wedge(pv: list[Pivot], arr: Arrays, prm: Params) -> Candidate | None:
    if len(pv) < 5 or not _width_ok(pv, prm):
        return None
    high, low, _, atr = arr
    a = atr[pv[-1].idx]
    fit = _fit_lines(pv, a, prm)
    if fit is None:
        return None
    highs, lows, upper, lower, fit_q = fit
    if not _converging(pv, upper, lower, a, prm):
        return None
    apex = _apex(upper, lower)
    if apex is None or apex <= pv[-1].idx:
        return None
    s, w = pv[0].idx, pv[-1].idx - pv[0].idx
    expire = _expire(pv, prm, int(apex))
    if upper.slope > 0 and lower.slope > upper.slope:          # rising wedge -> short
        label = "reversal" if _came_from_below(low, s, w, lower.at(s)) else "continuation"
        return Candidate(
            kind="rising_wedge", side="short", label=label, pivots=pv,
            lines={"upper": upper, "lower": lower}, trigger=lower,
            measure=0.0, stop=highs[-1].price + prm.stop_buffer_atr * a,
            invalid_above=None, invalid_below=None, expire_idx=expire,
            symmetry=_touch_balance(highs, lows), line_fit=fit_q,
            extra={"target_price": lower.at(s), "invalid_line": "upper"},
        )
    if lower.slope < 0 and upper.slope < lower.slope:          # falling wedge -> long
        label = "reversal" if _came_from_above(high, s, w, upper.at(s)) else "continuation"
        return Candidate(
            kind="falling_wedge", side="long", label=label, pivots=pv,
            lines={"upper": upper, "lower": lower}, trigger=upper,
            measure=0.0, stop=lows[-1].price - prm.stop_buffer_atr * a,
            invalid_above=None, invalid_below=None, expire_idx=expire,
            symmetry=_touch_balance(highs, lows), line_fit=fit_q,
            extra={"target_price": upper.at(s), "invalid_line": "lower"},
        )
    return None


def rectangle(pv: list[Pivot], arr: Arrays, prm: Params) -> Candidate | None:
    if len(pv) < (5 if prm.strict_touches else 4) or not _width_ok(pv, prm):
        return None
    high, low, _, atr = arr
    a = atr[pv[-1].idx]
    highs, lows = _split(pv)
    if len(highs) < 2 or len(lows) < 2:
        return None
    hp = np.array([p.price for p in highs])
    lp = np.array([p.price for p in lows])
    if np.ptp(hp) > prm.equal_tol_atr * a or np.ptp(lp) > prm.equal_tol_atr * a:
        return None
    top, bottom = float(hp.mean()), float(lp.mean())
    height = top - bottom
    if height < prm.min_height_atr * a:
        return None
    s, w = pv[0].idx, pv[-1].idx - pv[0].idx
    upper, lower = Line(0.0, top), Line(0.0, bottom)
    q = 1 - max(np.ptp(hp), np.ptp(lp)) / (prm.equal_tol_atr * a)
    common = dict(pivots=pv, lines={"upper": upper, "lower": lower}, measure=height,
                  expire_idx=_expire(pv, prm), symmetry=_touch_balance(highs, lows), line_fit=float(q))
    if _came_from_below(low, s, w, bottom - 0.5 * height):
        return Candidate(kind="bullish_rectangle", side="long", label="continuation",
                         trigger=upper, stop=bottom - prm.stop_buffer_atr * a,
                         invalid_above=None, invalid_below=bottom - prm.break_atr * a, **common)
    if _came_from_above(high, s, w, top + 0.5 * height):
        return Candidate(kind="bearish_rectangle", side="short", label="continuation",
                         trigger=lower, stop=top + prm.stop_buffer_atr * a,
                         invalid_above=top + prm.break_atr * a, invalid_below=None, **common)
    return None


def pennant(pv: list[Pivot], arr: Arrays, prm: Params) -> Candidate | None:
    if len(pv) < 4:
        return None
    high, low, _, atr = arr
    s, e = pv[0].idx, pv[-1].idx
    if e - s > prm.pennant_max_bars or e - s < 4:
        return None
    a = atr[e]
    fit = _fit_lines(pv, a * 0.8, prm)  # pennants must be tight
    if fit is None:
        return None
    highs, lows, upper, lower, fit_q = fit
    if not (upper.slope < 0 < lower.slope):
        return None
    apex = _apex(upper, lower)
    if apex is None or apex <= e:
        return None
    lo = max(0, s - prm.pole_max_bars)
    tri_h = upper.at(s) - lower.at(s)
    expire = _expire(pv, prm, int(apex))
    if pv[0].kind == "H":   # bull: pole up into the first high
        pole = pv[0].price - low[lo:s + 1].min()
        if pole < prm.pole_min_atr * a or tri_h > 0.5 * pole:
            return None
        return Candidate(kind="bullish_pennant", side="long", label="continuation", pivots=pv,
                         lines={"upper": upper, "lower": lower}, trigger=upper, measure=pole,
                         stop=lows[-1].price - prm.stop_buffer_atr * a,
                         invalid_above=None, invalid_below=None, expire_idx=expire,
                         symmetry=_touch_balance(highs, lows), line_fit=fit_q,
                         extra={"pole": pole, "invalid_line": "lower"})
    pole = high[lo:s + 1].max() - pv[0].price
    if pole < prm.pole_min_atr * a or tri_h > 0.5 * pole:
        return None
    return Candidate(kind="bearish_pennant", side="short", label="continuation", pivots=pv,
                     lines={"upper": upper, "lower": lower}, trigger=lower, measure=pole,
                     stop=highs[-1].price + prm.stop_buffer_atr * a,
                     invalid_above=None, invalid_below=None, expire_idx=expire,
                     symmetry=_touch_balance(highs, lows), line_fit=fit_q,
                     extra={"pole": pole, "invalid_line": "upper"})


def _touch_balance(highs: list[Pivot], lows: list[Pivot]) -> float:
    return min(len(highs), len(lows)) / max(len(highs), len(lows))


# Detector -> pivot window sizes it looks at.
DETECTORS = [
    (double_top, (3,)),
    (double_bottom, (3,)),
    (head_shoulders, (5,)),
    (inverse_head_shoulders, (5,)),
    (wedge, (5, 6, 7)),
    (rectangle, (4, 5, 6)),
    (pennant, (4, 5, 6)),
]
