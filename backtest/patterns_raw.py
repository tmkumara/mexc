"""Raw pattern backtest: every confirmed breakout, no market gate or confluence
filters yet. Entry at the close of the bar where the breakout is first known,
fixed stop and measured-move target, 30-bar time limit.

    python -m backtest.patterns_raw --db data/history.db
"""

from __future__ import annotations

import argparse
from collections import defaultdict

import numpy as np
import pandas as pd

from app import db
from app.indicators import rsi
from app.patterns import engine
from app.patterns.detectors import Params
from app.patterns.geometry import PivotTracker

MAX_HOLD = 30        # bars (5 days on 4h)
RSI_LOOKBACK = 20    # watchlist window


def simulate(df: pd.DataFrame, prm: Params) -> list[dict]:
    arr = engine.prepare(df)
    high, low, close = arr["high"], arr["low"], arr["close"]
    r = rsi(df["close"]).to_numpy()
    tracker = PivotTracker(high, low, arr["atr"], engine.PIVOT_LEFT, engine.PIVOT_RIGHT)
    pending: dict[tuple, engine.Candidate] = {}
    done: set[tuple] = set()
    trades = []
    version = -1
    n = len(close)
    for t in range(30, n - 1):
        tracker.advance(t)
        if tracker.version != version:
            version = tracker.version
            for m in engine.detect(arrays=arr, as_of=t, prm=prm, pivots=tracker.pivots):
                k = m.key()
                if k not in done and k not in pending:
                    pending[k] = m.cand
        for k, cand in list(pending.items()):
            m = engine._track(cand, arr, t, prm)
            if m is None or m.status in ("failed", "expired"):
                pending.pop(k); done.add(k)
                continue
            if m.status != "broken_out":
                continue
            pending.pop(k); done.add(k)
            engine._score(m, arr)
            entry, stop, target = close[t], m.stop, m.target
            long = m.side == "long"
            risk = (entry - stop) if long else (stop - entry)
            reward = (target - entry) if long else (entry - target)
            if risk <= 0 or reward <= 0:
                continue  # already past target or stop: stale
            lo = max(0, t - RSI_LOOKBACK)
            rsi_ok = (np.nanmin(r[lo:t + 1]) < 30) if long else (np.nanmax(r[lo:t + 1]) > 70)
            result, bars = None, 0
            for j in range(t + 1, min(n, t + 1 + MAX_HOLD)):
                bars = j - t
                hit_stop = low[j] <= stop if long else high[j] >= stop
                hit_tp = high[j] >= target if long else low[j] <= target
                if hit_stop:
                    result = -1.0; break
                if hit_tp:
                    result = reward / risk; break
            if result is None:
                j = min(n - 1, t + MAX_HOLD)
                result = ((close[j] - entry) if long else (entry - close[j])) / risk
            trades.append(dict(kind=m.kind, side=m.side, score=m.score, rr=reward / risk,
                               r=result, bars=bars, rsi_ok=bool(rsi_ok), t=int(arr["times"][t])))
    return trades


def report(trades: pd.DataFrame, title: str) -> str:
    if trades.empty:
        return f"{title}: no trades\n"
    g = trades.groupby("kind")
    out = pd.DataFrame({
        "trades": g.size(),
        "win%": g["r"].apply(lambda x: 100 * (x > 0).mean()).round(1),
        "avg_R": g["r"].mean().round(2),
        "total_R": g["r"].sum().round(1),
        "avg_RR": g["rr"].mean().round(2),
    }).sort_values("avg_R", ascending=False)
    all_ = trades["r"]
    return (f"{title}: {len(trades)} trades, win {100 * (all_ > 0).mean():.1f}%, "
            f"avg {all_.mean():.2f}R, total {all_.sum():.1f}R\n{out.to_string()}\n")


def main(db_path: str, tf: str) -> None:
    conn = db.connect(db_path)
    syms = [r[0] for r in conn.execute("SELECT DISTINCT symbol FROM candles WHERE timeframe=?", (tf,))]
    prm = Params()
    rows = []
    for s in syms:
        df = db.load_candles(conn, s, tf, limit=100_000)
        if len(df) < 200:
            continue
        for tr in simulate(df, prm):
            tr["symbol"] = s
            rows.append(tr)
    trades = pd.DataFrame(rows)
    print(f"{len(syms)} symbols, timeframe {tf}\n")
    print(report(trades, "ALL breakouts"))
    if not trades.empty:
        print(report(trades[trades.rsi_ok], "With RSI watchlist filter"))
        print(report(trades[trades.rr >= 2], "RR >= 2"))
        print(report(trades[trades.rsi_ok & (trades.rr >= 2)], "RSI filter + RR >= 2"))
        print(report(trades[trades.score >= 60], "Score >= 60"))
        trades.to_csv("data/raw_trades.csv", index=False)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/history.db")
    p.add_argument("--tf", default="4h")
    a = p.parse_args()
    main(a.db, a.tf)
