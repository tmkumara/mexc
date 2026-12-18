"""Test each research change alone against the current best setup, then together.

Current best: retest entry, textbook stop, measured-move target, long-term
trend filters + BTC 4h. Older 60% vs newer 40% of the data.

    python -m backtest.events base adj_targets strict_touches armpit pct_checks multiscale
    python -m backtest.ablation
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from backtest.experiment import FEE, MAX_HOLD, simulate
from backtest.standard import summary, trend_filters

BUST_WINDOW = 20


def load(name: str) -> pd.DataFrame:
    ev = pd.read_pickle(f"data/events_{name}.pkl")
    return ev[ev.bars_since_break <= 3].sort_values("t").reset_index(drop=True)


def prior_ok(ev: pd.DataFrame, min_ratio: float = 1.0) -> np.ndarray:
    """Move into the pattern at least `min_ratio` x pattern height, in the
    direction the pattern needs (up into tops / bullish continuations)."""
    want_up = ((ev.side == "short") & (ev.label == "reversal")) | ((ev.side == "long") & (ev.label == "continuation"))
    move = np.where(want_up, ev.prior_up, ev.prior_down)
    return (move >= min_ratio * ev.height_atr).to_numpy()


def bust_trades(ev: pd.DataFrame) -> np.ndarray:
    """Reverse trade when a breakout fails: close back beyond the pattern's far
    side within 20 bars, before the target. Stop 2 ATR, target = pattern height."""
    out = np.full(len(ev), np.nan)
    for i, e in enumerate(ev.itertuples(index=False)):
        short_pat = e.side == "short"
        hi, lo, cl = e.fut_high, e.fut_low, e.fut_close
        entry_j = None
        for j in range(min(BUST_WINDOW, len(cl))):
            if (short_pat and lo[j] <= e.target) or (not short_pat and hi[j] >= e.target):
                break
            if (short_pat and cl[j] > e.bust_level) or (not short_pat and cl[j] < e.bust_level):
                entry_j = j
                break
        if entry_j is None:
            continue
        long = short_pat  # busted short pattern -> go long
        s = 1 if long else -1
        entry = cl[entry_j]
        risk = 2 * e.atr
        stop, tp = entry - s * risk, entry + s * e.height_atr * e.atr
        res = None
        end = min(len(cl), entry_j + 1 + MAX_HOLD)
        for j in range(entry_j + 1, end):
            if (long and lo[j] <= stop) or (not long and hi[j] >= stop):
                res = -1.0; break
            if (long and hi[j] >= tp) or (not long and lo[j] <= tp):
                res = (tp - entry) * s / risk; break
        if res is None:
            if end <= entry_j + 1:
                continue
            res = (cl[end - 1] - entry) * s / risk
        out[i] = res - FEE * entry / risk
    return out


def row(name, r, mask, test):
    a, b = summary(r[mask & ~test]), summary(r[mask & test])
    return dict(variant=name, n_old=a["n"], win_old=a["win"], R_old=a["avgR"], totR_old=a["totR"],
                n_new=b["n"], win_new=b["win"], R_new=b["avgR"], totR_new=b["totR"], dd_new=b["dd"])


def main() -> None:
    pd.set_option("display.width", 200)
    split = load("base").t.quantile(0.6)
    rows, per_pattern = [], {}
    for name in ["base", "adj_targets", "strict_touches", "armpit", "pct_checks", "multiscale"]:
        ev = load(name)
        test = (ev.t >= split).to_numpy()
        gate = trend_filters(ev)["longterm_all+btc4h"]
        r = simulate(ev, "retest", "pattern", ("m", 1.0))
        rows.append(row(name, r, gate, test))
        per_pattern[name] = (ev, r, gate, test)
        if name == "base":
            rows.append(row("base + prior trend >= 1x height", r, gate & prior_ok(ev), test))
            rows.append(row("base + prior trend >= 0.5x height", r, gate & prior_ok(ev, 0.5), test))
            yp = ev.yr_pos.to_numpy()
            long = (ev.side == "long").to_numpy()
            rows.append(row("base + yearly position (long top 2/3, short bottom 2/3)", r,
                            gate & np.where(long, yp > 1 / 3, yp < 2 / 3), test))
            rows.append(row("base, pennants off", r, gate & ~ev.kind.str.contains("pennant").to_numpy(), test))
            b = bust_trades(ev)
            bust_side_long = (ev.side == "short").to_numpy()
            g = trend_filters(ev.assign(side=np.where(bust_side_long, "long", "short")))["longterm_all+btc4h"]
            rows.append(row("busted-pattern trades alone (gated)", b, g, test))
    res = pd.DataFrame(rows)
    print(res.to_string(index=False))
    res.to_csv("backtest/reports/ablation.csv", index=False)


if __name__ == "__main__":
    main()
