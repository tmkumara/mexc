"""Pivots (swing highs / lows) and straight lines through them."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Pivot:
    idx: int        # bar index in the frame
    price: float
    kind: str       # "H" (swing high) or "L" (swing low)


@dataclass(frozen=True)
class Line:
    """price = slope * idx + intercept (idx = bar index)."""
    slope: float
    intercept: float

    def at(self, idx: float) -> float:
        return self.slope * idx + self.intercept

    @staticmethod
    def through(a: Pivot, b: Pivot) -> "Line":
        slope = (b.price - a.price) / (b.idx - a.idx)
        return Line(slope, a.price - slope * a.idx)

    @staticmethod
    def fit(points: list[Pivot]) -> "Line":
        """Least-squares line; a horizontal line for a single point."""
        if len(points) == 1:
            return Line(0.0, points[0].price)
        x = np.array([p.idx for p in points], dtype=float)
        y = np.array([p.price for p in points], dtype=float)
        slope, intercept = np.polyfit(x, y, 1)
        return Line(float(slope), float(intercept))

    def max_error(self, points: list[Pivot]) -> float:
        return max(abs(p.price - self.at(p.idx)) for p in points) if points else 0.0


class PivotTracker:
    """Builds the pivot list bar by bar, so a backtest can ask for the pivots
    known at each bar without recomputing from scratch."""

    def __init__(self, high, low, atr, left: int = 3, right: int = 3, min_swing_atr: float = 1.0):
        self.high, self.low, self.atr = high, low, atr
        self.left, self.right, self.min_swing_atr = left, right, min_swing_atr
        self.pivots: list[Pivot] = []
        self._next = left  # next candidate bar to examine
        self.version = 0   # bumps whenever the pivot list changes

    def advance(self, upto: int) -> list[Pivot]:
        """Process every candidate bar confirmed by bar `upto` (i + right <= upto)."""
        high, low = self.high, self.low
        last_i = min(upto - self.right, len(high) - 1 - self.right)
        while self._next <= last_i:
            i = self._next
            self._next += 1
            lo_w, hi_w = i - self.left, i + self.right + 1
            cands = []
            if high[i] == high[lo_w:hi_w].max():
                cands.append(Pivot(i, float(high[i]), "H"))
            if low[i] == low[lo_w:hi_w].min():
                cands.append(Pivot(i, float(low[i]), "L"))
            if len(cands) == 2 and self.pivots and self.pivots[-1].kind == "H":
                cands.reverse()  # outside bar: continue the zigzag
            for p in cands:
                before = (len(self.pivots), self.pivots[-1] if self.pivots else None)
                _push(self.pivots, p, self.atr, self.min_swing_atr)
                if (len(self.pivots), self.pivots[-1]) != before:
                    self.version += 1
        return self.pivots


def find_pivots(
    high: np.ndarray,
    low: np.ndarray,
    atr: np.ndarray,
    upto: int | None = None,
    left: int = 3,
    right: int = 3,
    min_swing_atr: float = 1.0,
) -> list[Pivot]:
    """Alternating swing highs and lows known by bar `upto` (inclusive).

    A bar is a swing high if its high is the highest within `left` bars before
    and `right` bars after it, so a pivot is only confirmed `right` bars later:
    nothing here looks into the future of `upto`. Swings smaller than
    `min_swing_atr` x ATR are ignored, and of two same-side pivots in a row only
    the more extreme one is kept.
    """
    upto = len(high) - 1 if upto is None else upto
    return list(PivotTracker(high, low, atr, left, right, min_swing_atr).advance(upto))


def _push(pivots: list[Pivot], p: Pivot, atr: np.ndarray, min_swing_atr: float) -> None:
    if not pivots:
        pivots.append(p)
        return
    last = pivots[-1]
    if p.kind == last.kind:
        more_extreme = p.price > last.price if p.kind == "H" else p.price < last.price
        if more_extreme:
            pivots[-1] = p
        return
    a = atr[p.idx]
    min_move = min_swing_atr * (a if not np.isnan(a) else 0.0)
    if abs(p.price - last.price) >= min_move:
        pivots.append(p)
