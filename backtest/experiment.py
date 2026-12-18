"""Search entry / exit / filter settings on older data, check them on newer data.

    python -m backtest.experiment
"""

from __future__ import annotations

import itertools

import numpy as np
import pandas as pd

FEE = 0.001        # round trip, as a fraction of price (taker in + out, rough)
MAX_HOLD = 30      # bars
RETEST_BARS = 6


def simulate(ev: pd.DataFrame, entry_mode: str, stop_mode, tp_mode) -> np.ndarray:
    """R result per event (NaN = no trade)."""
    out = np.full(len(ev), np.nan)
    for i, e in enumerate(ev.itertuples(index=False)):
        long = e.side == "long"
        sgn = 1 if long else -1
        hi, lo, cl, line = e.fut_high, e.fut_low, e.fut_close, e.fut_line
        if entry_mode == "close":
            entry, start = e.entry, 0
        else:  # limit order back at the broken line
            entry, start = None, None
            for j in range(min(RETEST_BARS, len(hi))):
                lvl = line[j]
                if (long and lo[j] <= lvl) or (not long and hi[j] >= lvl):
                    entry, start = lvl, j  # filled during bar j; exits from bar j on
                    break
                if (long and lo[j] <= e.stop) or (not long and hi[j] >= e.stop):
                    break
            if entry is None:
                continue
        measure = abs(e.target - e.trigger)
        stop = e.stop if stop_mode == "pattern" else entry - sgn * stop_mode * e.atr
        risk = (entry - stop) * sgn
        if risk < 0.3 * e.atr:
            continue  # stop too tight to trade (fill already next to the stop)
        kind, val = tp_mode
        tp = entry + sgn * (val * measure if kind == "m" else val * e.atr)
        reward = (tp - entry) * sgn
        if reward <= 0:
            continue
        fee_r = FEE * entry / risk
        res = None
        end = min(len(hi), start + MAX_HOLD)
        for j in range(start, end):
            if (long and lo[j] <= stop) or (not long and hi[j] >= stop):
                res = -1.0
                break
            if j > start or entry_mode == "close":
                if (long and hi[j] >= tp) or (not long and lo[j] <= tp):
                    res = reward / risk
                    break
        if res is None:
            if end <= start:
                continue
            res = (cl[end - 1] - entry) * sgn / risk
        out[i] = res - fee_r
    return out


def stats(r: np.ndarray) -> tuple[int, float, float]:
    r = r[~np.isnan(r)]
    if len(r) == 0:
        return 0, 0.0, 0.0
    return len(r), 100 * (r > 0).mean(), r.mean()


def main() -> None:
    ev = pd.read_pickle("data/events.pkl")
    ev = ev[ev.bars_since_break <= 3].reset_index(drop=True)  # breakout still fresh
    split = ev.t.quantile(0.6)
    train = ev.t < split
    print(f"{len(ev)} events, train {train.sum()}, test {(~train).sum()}, "
          f"split {pd.to_datetime(split, unit='s'):%Y-%m-%d}\n")

    long = ev.side == "long"
    filters = {
        "none": np.ones(len(ev), bool),
        "btc4h": np.where(long, ev.btc_trend_4h >= 0, ev.btc_trend_4h <= 0),
        "btc4h_strict": np.where(long, ev.btc_trend_4h > 0, ev.btc_trend_4h < 0),
        "btc1d": np.where(long, ev.btc_trend_1d >= 0, ev.btc_trend_1d <= 0),
        "coin1d": np.where(long, ev.coin_d1 > 0, ev.coin_d1 < 0),
        "breadth": np.where(long, ev.breadth > 0.5, ev.breadth < 0.5),
        "btc4h+coin1d": None, "btc4h+breadth": None, "btc4h+btc1d+coin1d": None,
        "all": None,
    }
    filters["btc4h+coin1d"] = filters["btc4h"] & filters["coin1d"]
    filters["btc4h+breadth"] = filters["btc4h"] & filters["breadth"]
    filters["btc4h+btc1d+coin1d"] = filters["btc4h"] & filters["btc1d"] & filters["coin1d"]
    filters["all"] = filters["btc4h+btc1d+coin1d"] & filters["breadth"]
    score_f = {"any": np.ones(len(ev), bool), "s60": ev.score >= 60, "s70": ev.score >= 70}
    vol_f = {"any": np.ones(len(ev), bool), "vol1.5": ev.vol_ratio >= 1.5}

    exits = list(itertools.product(
        ["close", "retest"],
        ["pattern", 1.0, 1.5, 2.0, 3.0],
        [("m", 0.25), ("m", 0.382), ("m", 0.5), ("m", 1.0), ("a", 0.5), ("a", 1.0), ("a", 1.5)],
    ))
    results = []
    kinds = sorted(ev.kind.unique())
    for ex in exits:
        r = simulate(ev, *ex)
        for (fn, fm), (sn, sm), (vn, vm) in itertools.product(filters.items(), score_f.items(), vol_f.items()):
            mask = fm & sm & vm
            for kn in ["all"] + kinds:
                km = mask if kn == "all" else mask & (ev.kind == kn).to_numpy()
                ntr, wtr, atr_ = stats(r[km & train])
                nte, wte, ate = stats(r[km & ~train])
                results.append(dict(entry=ex[0], stop=ex[1], tp=f"{ex[2][0]}{ex[2][1]}", filt=fn,
                                    score=sn, vol=vn, kind=kn, n_tr=ntr, win_tr=wtr, R_tr=atr_,
                                    n_te=nte, win_te=wte, R_te=ate))
    res = pd.DataFrame(results)
    res.to_pickle("data/experiment.pkl")
    ok = res[(res.n_tr >= 80) & (res.R_tr > 0.03)]
    cols = ["kind", "entry", "stop", "tp", "filt", "score", "vol", "n_tr", "win_tr", "R_tr", "n_te", "win_te", "R_te"]
    pd.set_option("display.width", 200)
    print("Best train win rate with positive expectancy (train) -> test:")
    print(ok.sort_values("win_tr", ascending=False)[cols].head(25).round(2).to_string(index=False))
    print("\nBest train expectancy -> test:")
    print(ok.sort_values("R_tr", ascending=False)[cols].head(15).round(2).to_string(index=False))


if __name__ == "__main__":
    main()
