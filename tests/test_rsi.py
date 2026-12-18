import math

import pandas as pd
import pytest

from app import db
from app.config import Settings
from app.scanner import rsi as R
from app import indicators
from app.scanner import watchlist as W

H4 = 4 * 3600

# StockCharts' worked RSI(14) example (Wilder's method). Their sheet rounds the
# intermediate averages, so exact math lands within about 0.07 of their figures.
CLOSES = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08, 45.89, 46.03,
          45.61, 46.28, 46.28, 46.00, 46.03, 46.41, 46.22, 45.64]
EXPECTED = [70.53, 66.32, 66.55, 69.41, 66.36, 57.97]


def test_rsi_matches_wilder_reference():
    out = indicators.rsi(pd.Series(CLOSES), 14)
    assert out.iloc[:14].isna().all()
    got = [round(v, 2) for v in out.iloc[14:]]
    assert got == pytest.approx(EXPECTED, abs=0.1)


def test_rsi_edge_cases():
    assert indicators.rsi(pd.Series([float(i) for i in range(30)]), 14).iloc[-1] == 100.0
    assert indicators.rsi(pd.Series([5.0] * 30), 14).iloc[-1] == 50.0
    assert indicators.rsi(pd.Series([float(30 - i) for i in range(30)]), 14).iloc[-1] == 0.0


@pytest.mark.parametrize("value,zone", [
    (85, "overbought"), (70.01, "overbought"), (70, "strong"), (60, "strong"),
    (55, "neutral"), (40, "weak"), (30, "weak"), (29.9, "oversold"), (5, "oversold"),
])
def test_zones(value, zone):
    assert R.zone_of(value, Settings()) == zone


def _store(conn, symbol, closes, start=0):
    df = pd.DataFrame({"open": closes, "high": closes, "low": closes, "close": closes, "volume": 1.0},
                      index=pd.Index([start + i * H4 for i in range(len(closes))], name="open_time"))
    db.save_candles(conn, symbol, "4h", df)


def _trend(n, step):
    return [100 + step * i + (1.5 if i % 2 else -1.5) for i in range(n)]


def test_scan_breadth_and_save(conn):
    _store(conn, "UP_USDT", _trend(150, 2.0))
    _store(conn, "DOWN_USDT", _trend(150, -2.0))
    _store(conn, "NEW_USDT", _trend(50, 1.0))  # too little history: skipped
    s = Settings()
    readings = R.scan(conn, ["UP_USDT", "DOWN_USDT", "NEW_USDT"], "4h", s)
    by = {r.symbol: r for r in readings}
    assert set(by) == {"UP_USDT", "DOWN_USDT"}
    assert by["UP_USDT"].zone == "overbought" and by["DOWN_USDT"].zone == "oversold"
    assert by["UP_USDT"].open_time == 149 * H4

    b = R.breadth(readings, "4h")
    assert b.coins == 2 and b.above_50 == 0.5
    assert b.zone_counts["overbought"] == 1 and b.zone_counts["oversold"] == 1
    assert math.isnan(R.breadth([], "4h").avg_rsi)

    R.save_readings(conn, readings, keep=1)
    db.upsert_symbols(conn, [db.SymbolInfo("UP_USDT", "UP", "USDT", 1e7, 1, True),
                             db.SymbolInfo("DOWN_USDT", "DOWN", "USDT", 1e7, 1, True)])
    heat = R.latest_heatmap(conn, "4h")
    assert [h["symbol"] for h in heat] == ["UP_USDT", "DOWN_USDT"]


def _reading(sym, zone, t):
    return R.RsiReading(sym, "4h", t, 50.0, 50.0, zone, 1.0)


def test_watchlist_enter_keep_flip_expire(conn):
    s = Settings(watchlist_expiry_candles=20)
    t0 = 1000 * H4
    wl = W.update(conn, [_reading("A", "oversold", t0), _reading("B", "neutral", t0),
                         _reading("C", "overbought", t0)], s, now=t0 + H4)
    assert {(w.symbol, w.side_hint) for w in wl} == {("A", "long"), ("C", "short")}
    a = next(w for w in wl if w.symbol == "A")
    assert a.expires_at == t0 + 21 * H4

    # A is still oversold later: entry time kept, expiry pushed out.
    wl = W.update(conn, [_reading("A", "oversold", t0 + 5 * H4)], s, now=t0 + 6 * H4)
    a = next(w for w in wl if w.symbol == "A")
    assert a.entered_at == t0 and a.expires_at == t0 + 26 * H4

    # C flips to oversold: side becomes long, entry restarts.
    wl = W.update(conn, [_reading("C", "oversold", t0 + 6 * H4)], s, now=t0 + 7 * H4)
    c = next(w for w in wl if w.symbol == "C")
    assert c.side_hint == "long" and c.entered_at == t0 + 6 * H4

    # Neutral readings don't extend; past expiry, A is dropped.
    wl = W.update(conn, [_reading("A", "neutral", t0 + 25 * H4)], s, now=t0 + 26 * H4)
    assert "A" not in {w.symbol for w in wl}
    assert W.scan_targets(conn, s) == ["C", "BTC_USDT", "ETH_USDT"]
