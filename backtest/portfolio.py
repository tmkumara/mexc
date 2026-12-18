"""Portfolio test: pattern engine (final rules) + RSI dip shorts, at most N
trades open at once (first come first served, one per coin), fixed % of equity
risked per trade, compounded.

    python -m backtest.portfolio
"""

import numpy as np
import pandas as pd

from backtest.ablation import load, prior_ok
from backtest.events import H4
from backtest.experiment import FEE, MAX_HOLD, RETEST_BARS
from backtest.standard import trend_filters


def simulate_timed(ev, entry_mode, stop_mode, tp_mode):
    """Like experiment.simulate, but also returns entry and exit bar offsets."""
    out = np.full((len(ev), 4), np.nan)
    for i, e in enumerate(ev.itertuples(index=False)):
        long = e.side == "long"
        sgn = 1 if long else -1
        hi, lo, cl, line = e.fut_high, e.fut_low, e.fut_close, e.fut_line
        if entry_mode == "close":
            entry, start = e.entry, 0
        else:
            entry, start = None, None
            for j in range(min(RETEST_BARS, len(hi))):
                if (long and lo[j] <= line[j]) or (not long and hi[j] >= line[j]):
                    entry, start = line[j], j
                    break
                if (long and lo[j] <= e.stop) or (not long and hi[j] >= e.stop):
                    break
            if entry is None:
                continue
        measure = abs(e.target - e.trigger)
        stop = e.stop if stop_mode == "pattern" else entry - sgn * stop_mode * e.atr
        risk = (entry - stop) * sgn
        if risk < 0.3 * e.atr:
            continue
        kind, val = tp_mode
        tp = entry + sgn * (val * measure if kind == "m" else val * e.atr)
        reward = (tp - entry) * sgn
        if reward <= 0:
            continue
        res, xj = None, None
        end = min(len(hi), start + MAX_HOLD)
        for j in range(start, end):
            if (long and lo[j] <= stop) or (not long and hi[j] >= stop):
                res, xj = -1.0, j
                break
            if j > start or entry_mode == "close":
                if (long and hi[j] >= tp) or (not long and lo[j] <= tp):
                    res, xj = reward / risk, j
                    break
        if res is None:
            if end <= start:
                continue
            res, xj = (cl[end - 1] - entry) * sgn / risk, end - 1
        out[i] = (res - FEE * entry / risk, start, xj, risk / entry)
    return out


def trades() -> pd.DataFrame:
    parts = []
    pe = load("pct_checks")
    long = (pe.side == "long").to_numpy()
    yp = pe.yr_pos.to_numpy()
    m = trend_filters(pe)["longterm_all+btc4h"] & prior_ok(pe, 0.5) & np.where(long, yp > 1 / 3, yp < 2 / 3)
    sub = pe[m].reset_index(drop=True)
    parts.append(sub.assign(src="pattern")[["symbol", "t", "side"]].join(
        pd.DataFrame(simulate_timed(sub, "retest", "pattern", ("m", 1.0)), columns=["r", "a", "b", "stop_pct"])).assign(src="pattern"))
    ev = pd.read_pickle("data/events_no_pattern.pkl")
    m = (ev.strategy == "rsi_dip").to_numpy() & (ev.side == "short").to_numpy() & trend_filters(ev)["longterm_all+btc4h"]
    sub = ev[m].reset_index(drop=True)
    parts.append(sub[["symbol", "t", "side"]].join(
        pd.DataFrame(simulate_timed(sub, "close", 2.0, ("a", 4.0)), columns=["r", "a", "b", "stop_pct"])).assign(src="rsi_dip"))
    tr = pd.concat(parts).dropna(subset=["r"])
    tr["t_in"] = np.where(tr.src == "rsi_dip", tr.t + H4, tr.t + (tr.a + 1) * H4)
    tr["t_out"] = tr.t + (tr.b + 2) * H4
    return tr.sort_values("t_in").reset_index(drop=True)


def run(tr: pd.DataFrame, max_open: int, risk: float):
    open_, taken, eq = [], [], 1.0
    curve = []
    for e in tr.itertuples(index=False):
        # close finished trades
        for o in [o for o in open_ if o[0] <= e.t_in]:
            eq *= 1 + risk * o[1]
            curve.append((o[0], eq))
            open_.remove(o)
        if len(open_) >= max_open or any(o[2] == e.symbol for o in open_):
            continue
        open_.append((e.t_out, e.r, e.symbol))
        taken.append(e)
    for o in sorted(open_):
        eq *= 1 + risk * o[1]
        curve.append((o[0], eq))
    return pd.DataFrame(taken), pd.DataFrame(curve, columns=["t", "equity"])


def main() -> None:
    pd.set_option("display.width", 200)
    tr = trades()
    rows = []
    for srcs in (("pattern",), ("rsi_dip",), ("pattern", "rsi_dip")):
        sub = tr[tr.src.isin(srcs)]
        for max_open in (2,):
            for risk in (0.01, 0.02, 0.03):
                taken, curve = run(sub, max_open, risk)
                years = (curve.t.max() - curve.t.min()) / (365 * 86400)
                final = curve.equity.iloc[-1]
                peak = curve.equity.cummax()
                dd = ((peak - curve.equity) / peak).max()
                c = curve.set_index(pd.to_datetime(curve.t, unit="s")).equity.resample("YE").last()
                yearly = (c / c.shift().fillna(1.0) - 1).round(3).to_dict()
                rows.append(dict(sources="+".join(srcs), max_open=max_open, risk=f"{risk:.0%}",
                                 trades=len(taken), win=round(100 * (taken.r > 0).mean(), 1),
                                 avg_R=round(taken.r.mean(), 3), total_R=round(taken.r.sum(), 1),
                                 total_roi=f"{final - 1:.0%}", per_year=f"{final ** (1 / years) - 1:.0%}",
                                 max_dd=f"{dd:.0%}",
                                 by_year={k.year: f"{v:.0%}" for k, v in yearly.items()}))
    res = pd.DataFrame(rows)
    print(res.to_string(index=False))
    res.to_csv("backtest/reports/portfolio.csv", index=False)
    print("period:", pd.to_datetime(tr.t.min(), unit="s"), "->", pd.to_datetime(tr.t.max(), unit="s"))


if __name__ == "__main__":
    main()
