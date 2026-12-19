import json

import numpy as np
import pandas as pd

from app import db, regime
from app.alerts import dispatch, moves
from app.alerts import patterns as pa
from app.patterns import engine
from tests.shapes import H4, path
from tests.test_patterns import CASES

BEAR = {"regime": "bear"}


def _first_near(df):
    """Shortest prefix where a double top is forming within 1 ATR of its trigger."""
    for end in range(30, len(df)):
        sub = df.iloc[:end]
        arr = engine.prepare(sub)
        c, a = arr["close"][-1], arr["atr"][-1]
        for m in engine.detect(sub):
            if m.kind == "double_top" and m.status == "forming" and c > m.trigger_level \
                    and c - m.trigger_level <= pa.NEAR_ATR * a:
                return sub
    raise AssertionError("no near state found")


def test_near_then_breakout_alerts_once_each(conn):
    df = path(CASES["double_top"])
    near = _first_near(df)
    ids = pa.alerts_for(conn, "DT_USDT", "4h", near, engine.detect(near), BEAR)
    rows = conn.execute("SELECT kind, payload_json FROM alerts").fetchall()
    assert [r["kind"] for r in rows] == ["pattern_near"] and len(ids) == 1
    p = json.loads(rows[0]["payload_json"])
    assert p["side"] == "short" and p["regime_fits"] and p["stats"]["trades"] > 0
    # same data again: no duplicate
    assert pa.alerts_for(conn, "DT_USDT", "4h", near, engine.detect(near), BEAR) == []
    # run forward bar by bar until the breakout alert appears
    t_break = next(m.breakout_idx for m in engine.detect(df) if m.kind == "double_top")
    for end in range(len(near) + 1, t_break + 2):
        sub = df.iloc[:end]
        pa.alerts_for(conn, "DT_USDT", "4h", sub, engine.detect(sub), BEAR)
    kinds = [r["kind"] for r in conn.execute("SELECT kind FROM alerts ORDER BY id")]
    assert kinds.count("pattern_breakout") == 1


def _flat(n=60, seed=3):
    rng = np.random.default_rng(seed)
    c = 100 + np.cumsum(rng.normal(0, 0.2, n))
    o = np.r_[c[0], c[:-1]]
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) + 0.2, "low": np.minimum(o, c) - 0.2, "close": c,
                         "volume": np.full(n, 1000.0)}, index=pd.Index(1_700_000_000 + np.arange(n) * 3600))


def test_strong_move_needs_body_and_volume():
    df = _flat()
    assert moves.strong_move(df) is None
    big = df.copy()
    big.iloc[-1, big.columns.get_loc("close")] = big.open.iloc[-1] + 3.0
    big.iloc[-1, big.columns.get_loc("high")] = big.close.iloc[-1] + 0.1
    assert moves.strong_move(big) is None  # no volume spike
    big.iloc[-1, big.columns.get_loc("volume")] = 5000.0
    mv = moves.strong_move(big)
    assert mv and mv["direction"] == "up" and mv["volume_x"] >= 3


def test_dispatch_sends_with_chart_and_marks_sent(conn):
    df = _flat()
    df.iloc[-1, df.columns.get_loc("close")] = df.open.iloc[-1] - 3.0
    df.iloc[-1, df.columns.get_loc("low")] = df.close.iloc[-1] - 0.1
    df.iloc[-1, df.columns.get_loc("volume")] = 6000.0
    db.save_candles(conn, "MV_USDT", "1h", df)
    now = float(df.index[-1]) + 3600
    db.add_alert(conn, "strong_move", "MV_USDT", "1h", "k1", {"symbol": "MV_USDT", "timeframe": "1h",
                                                             **moves.strong_move(df)}, now=now)
    got = []

    async def sender(png, text):
        got.append((png, text))

    import asyncio
    assert asyncio.run(dispatch.send_pending(conn, sender, now=now)) == 1
    assert got[0][0][:4] == b"\x89PNG" and "MV" in got[0][1] and "🔻" in got[0][1]
    assert asyncio.run(dispatch.send_pending(conn, sender, now=now)) == 0


def test_pattern_caption_has_levels():
    a = {"symbol": "ETH_USDT", "timeframe": "4h", "kind": "double_top", "side": "short", "score": 81,
         "close": 101.0, "trigger": 100.0, "stop": 106.0, "target": 94.0, "distance_atr": 0.5,
         "regime": "bear", "regime_fits": True, "stats": {"trades": 197, "win": 64.0, "avg_r": 0.197}}
    text = dispatch.caption("pattern_near", a)
    assert "ETH" in text and "SHORT" in text and "SL 106" in text and "TP 94" in text and "64.0% win" in text


def test_regime_bear_when_everything_down(conn):
    n = 260
    days = 1_600_000_000 + np.arange(n) * 86400
    c = np.linspace(200, 100, n)
    df = pd.DataFrame({"open": c, "high": c + 1, "low": c - 1, "close": c, "volume": 1.0}, index=pd.Index(days))
    db.save_candles(conn, "BTC_USDT", "1d", df)
    h = pd.DataFrame({"open": np.linspace(200, 100, 300)}, index=pd.Index(1_600_000_000 + np.arange(300) * H4))
    h["close"] = h.open; h["high"] = h.open + 1; h["low"] = h.open - 1; h["volume"] = 1.0
    db.save_candles(conn, "BTC_USDT", "4h", h)
    r = regime.compute(conn, ["BTC_USDT"])
    assert r["regime"] == "bear" and regime.side_fits("bear", "short") and not regime.side_fits("bear", "long")
