"""Durable Telegram delivery for revalidation requests."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from . import ai_bridge as bridge
from . import pending_setups as pending


def format_notification(setup_id, setup, evidence):
    def utc(epoch):
        return datetime.fromtimestamp(epoch, timezone.utc).isoformat()
    direction = "LONG" if setup["direction"] == "bullish" else "SHORT"
    candle = evidence["candle"]
    lines = [
        "\U0001f514 AI REVALIDATION REQUIRED", "",
        f"Symbol: {setup['symbol'].replace('_', '/')}", f"Direction: {direction}",
        f"Setup: {setup['category']}", "Timeframe: 4H + 15M", "",
        f"Setup ID: {setup_id}", f"Confirmation price: {candle[4]}",
        f"Confirmation candle close: {utc(candle[0] + pending.INTERVAL)}",
        f"Expiration: {utc(setup['expires'])}", "",
        "Manually run the MEXC 4H Pattern Watch scheduled task in ChatGPT.", "",
        "\u26a0 This is NOT a trade signal. Await AI confirmation.",
    ]
    return "\n".join(lines)


def send(message):
    token = os.environ["MEXC_TELEGRAM_BOT_TOKEN"]
    chat = os.environ["MEXC_TELEGRAM_CHAT_ID"]
    request = Request("https://api.telegram.org/bot" + token + "/sendMessage",
                      data=bridge.canonical(dict(chat_id=chat, text=message)).encode(),
                      headers={"Content-Type": "application/json"})
    delay = 0
    try:
        with urlopen(request, timeout=15) as response:
            result = json.load(response)
        if result.get("ok") is True:
            message_id = result.get("result", {}).get("message_id")
            return "sent", delay, message_id if type(message_id) is int else None
    except HTTPError as exc:
        if exc.code == 429:
            try:
                delay = min(3600, max(1, int(json.load(exc)["parameters"]["retry_after"])))
            except (KeyError, TypeError, ValueError, OSError):
                delay = 60
            return "retry_pending", delay, None
        if exc.code in (400, 401, 403, 404):
            return "delivery_failed", delay, None
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return "delivery_unknown", delay, None


def dispatch(directory, deliver=send):
    with closing(pending.connect(directory)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        now = time.time()
        pending.expire(db, now)
        db.execute("UPDATE pending_outbox SET state='delivery_unknown' "
                   "WHERE state='sending' AND next_at<=?", (now,))
        ids = db.execute("SELECT setup_id,event FROM pending_outbox WHERE "
                         "state IN ('queued','retry_pending') AND next_at<=?", (now,)).fetchall()
    for setup_id, event_id in ids:
        with closing(pending.connect(directory)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            now = time.time()
            row = db.execute("SELECT p.*,o.attempts,o.state AS delivery,o.event,o.next_at "
                             "FROM pending_setup p JOIN pending_outbox o ON p.id=o.setup_id "
                             "WHERE p.id=?", (setup_id,)).fetchone()
            if (not row or row["event"] != event_id or row["delivery"] not in ("queued", "retry_pending")
                    or row["next_at"] > now):
                continue
            if row["state"] != "AWAITING_AI_REVALIDATION" or row["expires"] <= now:
                db.execute("UPDATE pending_outbox SET state='obsolete' WHERE setup_id=?", (setup_id,))
                continue
            evidence = json.loads(row["evidence"])
            if evidence["candle"][0] + pending.INTERVAL + pending.CONFIRMATION_MAX_AGE < now:
                db.execute("UPDATE pending_outbox SET state='obsolete' WHERE setup_id=?", (setup_id,))
                continue
            expected = (int(now - pending.PUBLICATION_DELAY) // pending.INTERVAL - 1) * pending.INTERVAL
            if row["monitor_error"] or row["checkpoint"] != expected:
                continue
            message = format_notification(setup_id, json.loads(row["spec"]), evidence)
            attempts = row["attempts"] + 1
            db.execute("UPDATE pending_outbox SET state='sending',attempts=?,next_at=? WHERE setup_id=?",
                       (attempts, now + 120, setup_id))
        with closing(pending.connect(directory)) as db, db:
            now = time.time()
            active = db.execute("SELECT 1 FROM pending_setup p JOIN pending_outbox o ON p.id=o.setup_id "
                                "WHERE p.id=? AND o.event=? AND o.state='sending' "
                                "AND p.state='AWAITING_AI_REVALIDATION' AND p.expires>?",
                                (setup_id, event_id, now)).fetchone()
        state, delay, message_id = deliver(message) if active else ("obsolete", 0, None)
        if state == "retry_pending" and attempts >= 5:
            state = "delivery_failed"
        with closing(pending.connect(directory)) as db, db:
            updated = db.execute("UPDATE pending_outbox SET state=?,next_at=?,message_id=? "
                       "WHERE setup_id=? AND event=? AND state='sending'",
                       (state, time.time() + delay, message_id, setup_id, event_id)).rowcount
            if updated:
                db.execute("INSERT INTO pending_history(setup_id,state,at,detail) "
                           "SELECT id,state,?,? FROM pending_setup WHERE id=?",
                           (time.time(), bridge.canonical(dict(event_id=event_id, delivery=state,
                            message_id=message_id, attempt=attempts)), setup_id))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-notification", required=True, action="store_true")
    parser.parse_args()
    state, _, message_id = send("TEST — MEXC V2.2 AI revalidation notification check. "
                                "No setup, research signal or order was created.")
    print(bridge.canonical(dict(state=state, message_id=message_id)))
    raise SystemExit(0 if state == "sent" else 1)
