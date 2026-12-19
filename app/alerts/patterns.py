"""Pattern alerts: a forming pattern whose price is near the trigger line,
and a fresh breakout."""

from __future__ import annotations

import json
import logging
import sqlite3


from app import db
from app.alerts.stats import PATTERN_STATS
from app.patterns import engine, store
from app.regime import side_fits

logger = logging.getLogger(__name__)

NEAR_ATR = 1.0  # forming pattern: close within 1 ATR of the trigger


def _payload(symbol, tf, m, close, atr, times, regime):
    stats = PATTERN_STATS.get(m.kind)
    return {
        "symbol": symbol, "timeframe": tf, "kind": m.kind, "side": m.side, "status": m.status,
        "close": close, "trigger": m.trigger_level, "stop": m.stop, "target": m.target,
        "score": round(m.score, 1), "distance_atr": round(abs(close - m.trigger_level) / atr, 2) if atr else None,
        "regime": regime.get("regime", "mixed"), "regime_fits": side_fits(regime.get("regime", ""), m.side),
        "stats": {"trades": stats[0], "win": stats[1], "avg_r": stats[2]} if stats else None,
        "geometry": json.loads(engine.geometry_json(m, times, extend_to=len(times) - 1)),
    }


def alerts_for(conn: sqlite3.Connection, symbol: str, tf: str, df, matches, regime: dict) -> list[int]:
    """Save patterns and create near / breakout alerts. Returns new alert ids."""
    fresh = {(f["kind"], f["breakout_time"]) for f in store.save(conn, symbol, tf, df, matches)}
    arr = engine.prepare(df)
    close, atr, times = float(arr["close"][-1]), float(arr["atr"][-1]), arr["times"]
    ids = []
    for m in matches:
        start = int(times[m.cand.start_idx])
        if m.status == "forming" and m.trigger_level is not None and atr > 0:
            beyond = close > m.trigger_level if m.side == "long" else close < m.trigger_level
            if not beyond and abs(close - m.trigger_level) <= NEAR_ATR * atr:
                key = f"near:{symbol}:{tf}:{m.kind}:{start}"
                i = db.add_alert(conn, "pattern_near", symbol, tf, key,
                                 _payload(symbol, tf, m, close, atr, times, regime))
                ids += [i] if i else []
        elif m.status == "broken_out" and m.breakout_idx is not None:
            if (m.kind, int(times[m.breakout_idx])) in fresh:
                key = f"break:{symbol}:{tf}:{m.kind}:{start}"
                i = db.add_alert(conn, "pattern_breakout", symbol, tf, key,
                                 _payload(symbol, tf, m, close, atr, times, regime))
                ids += [i] if i else []
    return ids


def scan(conn: sqlite3.Connection, symbols: list[str], regime: dict, tf: str = "4h", history: int = 300) -> list[int]:
    ids = []
    for s in symbols:
        df = db.load_candles(conn, s, tf, limit=history)
        if len(df) < 60:
            continue
        try:
            ids += alerts_for(conn, s, tf, df, engine.detect(df), regime)
        except Exception:
            logger.exception("pattern alerts failed for %s", s)
    logger.info("Pattern alerts %s: %d symbols, %d new alerts", tf, len(symbols), len(ids))
    return ids


def scan_moves(conn: sqlite3.Connection, symbols: list[str], tf: str = "1h") -> list[int]:
    from app.alerts.moves import strong_move

    ids = []
    for s in symbols:
        df = db.load_candles(conn, s, tf, limit=100)
        mv = strong_move(df)
        if mv:
            i = db.add_alert(conn, "strong_move", s, tf, f"move:{s}:{tf}:{mv['candle_time']}",
                             {"symbol": s, "timeframe": tf, **mv})
            ids += [i] if i else []
    logger.info("Strong moves %s: %d new alerts", tf, len(ids))
    return ids
