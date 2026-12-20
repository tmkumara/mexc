"""Pattern engine: runs every detector on the pivots known at a given bar,
tracks breakout / failure / expiry, and scores each pattern 0-100.

Nothing here reads data after `as_of`, so the same code drives both the live
scan and the bar-by-bar backtest.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from mexc_scanner.main_patterns.indicators import atr as atr_fn
from mexc_scanner.main_patterns.detectors import DETECTORS, TARGET_FACTOR, Candidate, Params
from mexc_scanner.main_patterns.geometry import find_pivots

PIVOT_LEFT = 3
PIVOT_RIGHT = 3


@dataclass
class PatternMatch:
    cand: Candidate
    status: str                      # forming | broken_out | failed | expired
    breakout_idx: int | None = None
    breakout_close: float | None = None
    trigger_level: float | None = None
    target: float | None = None
    stop: float | None = None
    score: float = 0.0
    score_parts: dict = field(default_factory=dict)

    @property
    def kind(self) -> str:
        return self.cand.kind

    @property
    def side(self) -> str:
        return self.cand.side

    def key(self) -> tuple:
        return (self.cand.kind, self.cand.start_idx)


def prepare(df: pd.DataFrame) -> dict:
    """Arrays the engine needs, computed once per frame."""
    return {
        "high": df["high"].to_numpy(dtype=float),
        "low": df["low"].to_numpy(dtype=float),
        "close": df["close"].to_numpy(dtype=float),
        "volume": df["volume"].to_numpy(dtype=float),
        "atr": atr_fn(df, 14),
        "times": df.index.to_numpy(),
    }


def detect(
    df: pd.DataFrame | None = None,
    as_of: int | None = None,
    prm: Params | None = None,
    arrays: dict | None = None,
    pivots=None,
) -> list[PatternMatch]:
    """Patterns visible at bar `as_of` (default: the last bar)."""
    prm = prm or Params()
    arr = arrays or prepare(df)
    n = len(arr["close"])
    t = n - 1 if as_of is None else as_of
    if pivots is None:
        pivot_sets = [find_pivots(arr["high"], arr["low"], arr["atr"], upto=t, left=w, right=w)
                      for w in prm.pivot_scales]
    elif pivots and isinstance(pivots[0], list):
        pivot_sets = pivots
    else:
        pivot_sets = [pivots]
    found: dict[tuple, PatternMatch] = {}
    for pv in pivot_sets:
        _detect_on(pv, arr, t, prm, found)
    return _dedupe(list(found.values()))


def _detect_on(pivots, arr: dict, t: int, prm: Params, found: dict) -> None:
    if len(pivots) < 3:
        return
    hl = (arr["high"], arr["low"], arr["close"], arr["atr"])
    for end in (len(pivots) - 1, len(pivots) - 2):
        if end < 2:
            continue
        for fn, sizes in DETECTORS:
            for size in sizes:
                start = end - size + 1
                if start < 0:
                    continue
                window = pivots[start:end + 1]
                if np.isnan(arr["atr"][window[-1].idx]):
                    continue
                cand = fn(window, hl, prm)
                if cand is None:
                    continue
                m = _track(cand, arr, t, prm)
                if m is None:
                    continue
                _score(m, arr)
                k = m.key()
                if k not in found or m.score > found[k].score:
                    found[k] = m


def _track(c: Candidate, arr: dict, t: int, prm: Params) -> PatternMatch | None:
    close, atr = arr["close"], arr["atr"]
    lines = c.lines
    for j in range(c.end_idx + 1, t + 1):
        a = atr[j]
        cj = close[j]
        if c.invalid_above is not None and cj > c.invalid_above:
            return PatternMatch(c, "failed")
        if c.invalid_below is not None and cj < c.invalid_below:
            return PatternMatch(c, "failed")
        inv = c.extra.get("invalid_line")
        if inv == "upper" and cj > lines["upper"].at(j) + prm.break_atr * a:
            return PatternMatch(c, "failed")
        if inv == "lower" and cj < lines["lower"].at(j) - prm.break_atr * a:
            return PatternMatch(c, "failed")

        level = c.trigger.at(j)
        broke = cj > level + prm.break_atr * a if c.side == "long" else cj < level - prm.break_atr * a
        if broke:
            m = PatternMatch(c, "broken_out", breakout_idx=j, breakout_close=float(cj),
                             trigger_level=float(level), stop=float(c.stop))
            m.target = float(_target(c, level, prm))
            return m
        if j >= c.expire_idx:
            return PatternMatch(c, "expired")
    return PatternMatch(c, "forming", stop=float(c.stop), trigger_level=float(c.trigger.at(t)),
                        target=float(_target(c, c.trigger.at(t), prm)))


def _target(c: Candidate, level: float, prm: Params | None = None) -> float:
    if "target_price" in c.extra:          # wedges: back to where the wedge started
        return c.extra["target_price"]
    f = TARGET_FACTOR.get(c.kind, 1.0) if prm is not None and prm.adjusted_targets else 1.0
    return level + f * c.measure if c.side == "long" else level - f * c.measure


def _score(m: PatternMatch, arr: dict) -> None:
    c = m.cand
    vol = arr["volume"]
    s, e = c.start_idx, c.end_idx
    fixed_shape = c.kind in {"double_top", "double_bottom", "head_shoulders", "inverse_head_shoulders"}
    touches = 1.0 if fixed_shape else min(1.0, (len(c.pivots) - 3) / 3)

    mid = (s + e) // 2
    first, second = vol[s:mid + 1].mean(), vol[mid + 1:e + 1].mean() if e > mid else np.nan
    ratio = second / first if first and not np.isnan(second) else 1.0
    contraction = float(np.clip((1.2 - ratio) / 0.6, 0, 1))

    bo_vol = 0.0
    if m.breakout_idx is not None:
        j = m.breakout_idx
        base = vol[max(0, j - 20):j].mean() if j > 0 else 0
        if base:
            bo_vol = float(np.clip(vol[j] / base - 1.0, 0, 1))
        m.score_parts["breakout_volume_ratio"] = round(float(vol[j] / base), 2) if base else None

    parts = {
        "symmetry": 35 * c.symmetry,
        "touches": 20 * touches,
        "line_fit": 15 * c.line_fit,
        "volume_contraction": 15 * contraction,
        "breakout_volume": 15 * bo_vol,
    }
    m.score_parts.update({k: round(float(v), 1) for k, v in parts.items()})
    m.score = round(float(sum(parts.values())), 1)


def _dedupe(ms: list[PatternMatch]) -> list[PatternMatch]:
    """Of same-kind patterns that overlap in time, keep the best scored."""
    kept: list[PatternMatch] = []
    for m in sorted(ms, key=lambda m: m.score, reverse=True):
        s, e = m.cand.start_idx, m.cand.end_idx
        if any(k.kind == m.kind and s <= k.cand.end_idx and k.cand.start_idx <= e for k in kept):
            continue
        kept.append(m)
    return sorted(kept, key=lambda m: (m.cand.end_idx, m.score), reverse=True)


def geometry_json(m: PatternMatch, times: np.ndarray, extend_to: int | None = None) -> str:
    """Pivots and line endpoints in (time, price) form, for charts."""
    c = m.cand
    x1 = extend_to if extend_to is not None else (m.breakout_idx or c.end_idx)
    x1 = min(x1, len(times) - 1)
    lines = {
        name: [[int(times[c.start_idx]), round(ln.at(c.start_idx), 8)],
               [int(times[x1]), round(ln.at(x1), 8)]]
        for name, ln in c.lines.items()
    }
    return json.dumps({
        "label": c.label,
        "pivots": [[int(times[p.idx]), p.price, p.kind] for p in c.pivots],
        "lines": lines,
        "trigger": next((k for k, v in c.lines.items() if v is c.trigger), None),
        "breakout_time": int(times[m.breakout_idx]) if m.breakout_idx is not None else None,
        "score_parts": m.score_parts,
    })
