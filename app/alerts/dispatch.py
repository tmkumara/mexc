"""Turn stored alerts into Telegram messages with a chart image."""

from __future__ import annotations

import json
import logging
import sqlite3
import time
from typing import Awaitable, Callable

from app import charts, db

logger = logging.getLogger(__name__)

MAX_AGE = 2 * 3600  # never send alerts older than this (e.g. after a token is added)
NAMES = {
    "double_top": "Double Top", "double_bottom": "Double Bottom", "head_shoulders": "Head & Shoulders",
    "inverse_head_shoulders": "Inverse H&S", "rising_wedge": "Rising Wedge", "falling_wedge": "Falling Wedge",
    "bullish_rectangle": "Bullish Rectangle", "bearish_rectangle": "Bearish Rectangle",
    "bullish_pennant": "Bullish Pennant", "bearish_pennant": "Bearish Pennant",
}


def _p(x) -> str:
    return "-" if x is None else f"{x:.6g}"


def caption(kind: str, a: dict) -> str:
    sym = a["symbol"].replace("_USDT", "")
    if kind == "strong_move":
        arrow = "🚀" if a["direction"] == "up" else "🔻"
        return (f"{arrow} <b>{sym}</b> strong move {a['timeframe']}: {a['change_pct']:+.2f}%\n"
                f"Body {a['body_atr']}x ATR, volume {a['volume_x']}x avg\nClose {_p(a['close'])}")
    head = "🟡 Forming, near trigger" if kind == "pattern_near" else "✅ Breakout"
    side = "SHORT" if a["side"] == "short" else "LONG"
    fit = "fits regime" if a.get("regime_fits") else "against regime"
    lines = [
        f"{head}: <b>{sym}</b> {a['timeframe']}",
        f"{NAMES.get(a['kind'], a['kind'])} → {side} (score {a['score']:.0f})",
        f"Close {_p(a['close'])} | Trigger {_p(a['trigger'])}"
        + (f" ({a['distance_atr']} ATR away)" if kind == "pattern_near" and a.get("distance_atr") is not None else ""),
        f"SL {_p(a['stop'])} | TP {_p(a['target'])}",
        f"Regime: {a.get('regime', '?')} ({fit})",
    ]
    if a.get("stats"):
        s = a["stats"]
        lines.append(f"Backtest: {s['trades']} trades, {s['win']}% win, {s['avg_r']:+.2f}R avg")
    lines.append("Check the chart before trading.")
    return "\n".join(lines)


def image(conn: sqlite3.Connection, kind: str, a: dict) -> bytes:
    df = db.load_candles(conn, a["symbol"], a["timeframe"], limit=150)
    title = f"{a['symbol']} {a['timeframe']}"
    if kind == "strong_move":
        return charts.render(df, title + " strong move", bars=100)
    return charts.render(df, f"{title}  {NAMES.get(a['kind'], a['kind'])}", geometry=a.get("geometry"),
                         levels={"Trigger": (a["trigger"], "#f5c542"), "SL": (a["stop"], "#ef5350"),
                                 "TP": (a["target"], "#26a69a")})


Sender = Callable[[bytes, str], Awaitable[None]]


async def send_pending(conn: sqlite3.Connection, sender: Sender | None, now: float | None = None) -> int:
    """Send unsent recent alerts. Without a sender (no Telegram token) alerts stay
    in the database for the dashboard and are only logged."""
    now = time.time() if now is None else now
    sent = 0
    for row in db.unsent_alerts(conn, int(now - MAX_AGE)):
        a = json.loads(row["payload_json"])
        text = caption(row["kind"], a)
        if sender is None:
            logger.info("Alert (Telegram not configured): %s", text.replace("\n", " | "))
            continue
        try:
            await sender(image(conn, row["kind"], a), text)
        except Exception:
            logger.exception("sending alert %s failed", row["id"])
            continue
        db.mark_alert_sent(conn, row["id"], now)
        sent += 1
    return sent
