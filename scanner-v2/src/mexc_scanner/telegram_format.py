"""Compact, plain-text Telegram notifications for AI research signals."""
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal


_COLOMBO = timezone(timedelta(hours=5, minutes=30))
# Older signals only have free-text reasons. Never infer a trigger from a price
# or silently truncate a condition (e.g. the second half of an invalidation).
_CONDITION = re.compile(
    r"\b(?:conditions?|limit|retest|revisit\w*|cancel\w*|expir\w*|"
    r"before entry|unfilled|invalidat\w*|valid until|only if|not a market|do not chase)\b",
    re.IGNORECASE,
)


def _entry_notes(reason):
    sentences = re.split(r"(?<=[.!?])\s+|[\r\n]+", reason.strip())
    notes = " ".join(part for part in sentences if _CONDITION.search(part))
    if not notes or len(notes) > 240:
        return "Check full plan for entry rules & expiry."
    return notes


def format_signal(c):
    def price(value):
        return format(Decimal(str(value)), "f")

    entry, stop = Decimal(c["entry"]), Decimal(c["stop"])
    risk = abs(entry - stop)
    direction = "🟢 LONG" if c["direction"] == "bullish" else "🔴 SHORT"
    timeframe, label = ("4H + 15M", "Approved") if c.get("setup_id") else ("4H", "Close")
    timestamp = datetime.fromisoformat(c["signal_time"])
    if timestamp.tzinfo is None:
        raise ValueError("signal time must include timezone")
    local = timestamp.astimezone(_COLOMBO)
    lines = [
        f"{direction} | {c['symbol'].replace('_', '/')} | {timeframe}",
        f"{label}: {local:%d %b %Y %H:%M} LK",
        "",
        f"Entry: {price(entry)} USDT",
        f"SL: {price(stop)} ({risk / entry * 100:.2f}%)",
        "",
    ]
    for i, target in enumerate(c["targets"], 1):
        rr = abs(Decimal(target) - entry) / risk
        lines.append(f"TP{i}: {price(target)} | {rr:.2f}R")
    lines += [
        "",
        _entry_notes(c.get("reason", "")),
        "⚠ Research only · No auto-orders",
        f"Liq. unverified · #{c['id'][:10]}",
    ]
    message = "\n".join(lines)
    if len(message.encode("utf-16-le")) // 2 > 4096:
        raise ValueError("Telegram message too long")
    return message
