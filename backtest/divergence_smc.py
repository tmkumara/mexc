"""RSI divergence and SMC/ICT-style (break of structure + fair value gap retest)
on 4h, fixed 1:2 risk/reward, same data, fees and gate as the other tests.

  rsi_div   regular divergence between two confirmed swing points (3 bars each
            side), 5-40 bars apart; bearish: higher high in price, lower RSI and
            first RSI > 60; entry at the close of the confirming bar, stop beyond
            the second swing + 0.2 ATR.
  smc_fvg   a candle closes beyond the last confirmed swing (BOS) and the move
            left a fair value gap (3-candle gap); limit order at the gap's near
            edge (up to 6 bars), stop beyond the gap's far edge + 0.2 ATR.
Target = 2 x risk.

    python -m backtest.divergence_smc
"""

import numpy as np
import pandas as pd

from app import db
from app.indicators import atr as atr_fn, rsi
from backtest.ablation import load
from backtest.events import H4, PATH, coin_daily_trend, market_context
from backtest.experiment import simulate
from backtest.standard import summary, trend_filters

K = 3


def swings(x: np.ndarray, kind: str) -> np.ndarray:
    """Indices of swing highs/lows (K bars each side). Known at index + K."""
    n = len(x)
    out = []
    for i in range(K, n - K):
        w = x[i - K:i + K + 1]
        if (kind == "H" and x[i] == w.max()) or (kind == "L" and x[i] == w.min()):
            out.append(i)
    return np.array(out, int)


def collect(conn) -> pd.DataFrame:
    syms = [r[0] for r in conn.execute("SELECT DISTINCT symbol FROM candles WHERE timeframe='4h'")]
    rows = []
    for s in syms:
        df = db.load_candles(conn, s, "4h", limit=100_000)
        if len(df) < 300:
            continue
        a = np.asarray(atr_fn(df), float)
        hi, lo, cl = (df[k].to_numpy(float) for k in ("high", "low", "close"))
        r = rsi(df["close"]).to_numpy()
        times = df.index.to_numpy()
        n = len(cl)
        d50, d200 = coin_daily_trend(conn, s, times + H4)
        sh, sl = swings(hi, "H"), swings(lo, "L")

        def add(strategy, t, side, entry, stop, line):
            if t < 200 or t >= n - 1 or not a[t] > 0:
                return
            risk = abs(entry - stop)
            j1 = min(n, t + 1 + PATH)
            sg = 1 if side == "long" else -1
            rows.append(dict(strategy=strategy, symbol=s, t=int(times[t]), side=side, entry=entry,
                             stop=stop, trigger=entry, target=entry + sg * 2 * risk, atr=a[t],
                             coin_d1=d50[t], coin_d1_200=d200[t], fut_line=np.full(j1 - t - 1, line),
                             fut_high=hi[t + 1:j1].copy(), fut_low=lo[t + 1:j1].copy(),
                             fut_close=cl[t + 1:j1].copy()))

        # RSI divergence
        for idx, kind in ((sh, "H"), (sl, "L")):
            for p1, p2 in zip(idx[:-1], idx[1:]):
                if not 5 <= p2 - p1 <= 40:
                    continue
                t = p2 + K
                if t >= n:
                    continue
                if kind == "H" and hi[p2] > hi[p1] and r[p2] < r[p1] and r[p1] > 60:
                    add("rsi_div", t, "short", cl[t], hi[p2] + 0.2 * a[t], cl[t])
                if kind == "L" and lo[p2] < lo[p1] and r[p2] > r[p1] and r[p1] < 40:
                    add("rsi_div", t, "long", cl[t], lo[p2] - 0.2 * a[t], cl[t])

        # SMC: BOS + FVG
        last_bos = {"long": -999, "short": -999}
        for t in range(200, n - 1):
            kh = sh[sh + K <= t]
            kl = sl[sl + K <= t]
            if len(kh) and cl[t] > hi[kh[-1]] >= cl[t - 1] and t - last_bos["long"] > 6:
                for j in range(t, max(kh[-1], t - 6), -1):  # newest gap in the breakout leg
                    if lo[j] > hi[j - 2]:
                        top, bot = lo[j], hi[j - 2]
                        add("smc_fvg", t, "long", top, bot - 0.2 * a[t], top)
                        last_bos["long"] = t
                        break
            if len(kl) and cl[t] < lo[kl[-1]] <= cl[t - 1] and t - last_bos["short"] > 6:
                for j in range(t, max(kl[-1], t - 6), -1):
                    if hi[j] < lo[j - 2]:
                        bot, top = hi[j], lo[j - 2]
                        add("smc_fvg", t, "short", bot, top + 0.2 * a[t], bot)
                        last_bos["short"] = t
                        break
    return pd.DataFrame(rows)


def main() -> None:
    pd.set_option("display.width", 220)
    try:
        ev = pd.read_pickle("data/events_div_smc.pkl")
    except FileNotFoundError:
        conn = db.connect("data/history.db")
        ev = collect(conn).join(market_context(conn), on="t").sort_values("t").reset_index(drop=True)
        ev.to_pickle("data/events_div_smc.pkl")
    split = load("base").t.quantile(0.6)
    test = (ev.t >= split).to_numpy()
    f = trend_filters(ev)
    rows = []
    for strat, entry in (("rsi_div", "close"), ("smc_fvg", "retest")):
        r = simulate(ev, entry, "pattern", ("m", 1.0))
        m = (ev.strategy == strat).to_numpy()
        for gname in ("none", "longterm_all+btc4h"):
            for side in ("both", "short", "long"):
                sm = m & f[gname] & (np.ones(len(ev), bool) if side == "both" else (ev.side == side).to_numpy())
                a, b = summary(r[sm & ~test]), summary(r[sm & test])
                rows.append(dict(strategy=strat, gate=gname, side=side, n_old=a["n"], win_old=a["win"],
                                 R_old=a["avgR"], n_new=b["n"], win_new=b["win"], R_new=b["avgR"],
                                 tot_new=b["totR"], dd_new=b["dd"]))
    res = pd.DataFrame(rows)
    res.to_csv("backtest/reports/divergence_smc.csv", index=False)
    print(res.to_string(index=False))


if __name__ == "__main__":
    main()
