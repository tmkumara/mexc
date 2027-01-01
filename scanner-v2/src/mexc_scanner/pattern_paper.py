"""Private, opt-in Pattern First paper observations. No orders or real fills."""
import argparse
import asyncio
import httpx
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal as D
import json
import os
from pathlib import Path
import re
import sqlite3
import time

from . import ai_bridge as bridge, pending_setups as pending
from .exchange.http_client import ExchangeResponseError

MARKER = "pattern-paper-only"
DATABASE = "pattern-paper.db"
BAR = pending.INTERVAL
HORIZON = 96  # 24h, including waiting for the retest
MAX_ACTIVE = 24
WINDOW = 4 * 3600
VERSION = "pf-paper-1"


def enabled(directory):
    # A permissions error must not silently restore legacy signal delivery.
    try:
        (directory / MARKER).lstat()
    except FileNotFoundError:
        return False
    return True


def recipient():
    chat = os.environ.get("MEXC_TELEGRAM_CHAT_ID", "")
    if not re.fullmatch(r"[1-9][0-9]{0,18}", chat) or not os.environ.get("MEXC_TELEGRAM_BOT_TOKEN"):
        raise ValueError("private Telegram user chat required")
    return chat


def connect(directory):
    db = sqlite3.connect(directory / DATABASE, timeout=5)
    db.row_factory = sqlite3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS cohort(
        bar INTEGER PRIMARY KEY, digest TEXT NOT NULL, created INTEGER NOT NULL,
        evidence TEXT NOT NULL, exclusions TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS paper(
        id TEXT PRIMARY KEY, symbol TEXT NOT NULL, bar INTEGER NOT NULL REFERENCES cohort(bar),
        pattern TEXT NOT NULL, direction TEXT NOT NULL, plan TEXT NOT NULL,
        start INTEGER NOT NULL, cursor INTEGER NOT NULL, expires INTEGER NOT NULL,
        state TEXT NOT NULL, highest INTEGER NOT NULL DEFAULT 0, outcome TEXT,
        terminal INTEGER NOT NULL DEFAULT 0, problem TEXT, UNIQUE(symbol, bar));
    CREATE UNIQUE INDEX IF NOT EXISTS one_open ON paper(symbol) WHERE terminal=0;
    CREATE TABLE IF NOT EXISTS event(
        seq INTEGER PRIMARY KEY, id TEXT NOT NULL REFERENCES paper(id), tag TEXT NOT NULL,
        at_close INTEGER NOT NULL, evidence TEXT, body TEXT NOT NULL,
        delivery TEXT NOT NULL DEFAULT 'queued', next_at REAL NOT NULL DEFAULT 0,
        attempts INTEGER NOT NULL DEFAULT 0, message_id INTEGER, sent_at REAL,
        UNIQUE(id,tag));
    CREATE TABLE IF NOT EXISTS replay(
        id TEXT NOT NULL REFERENCES paper(id), bar INTEGER NOT NULL, reason TEXT NOT NULL,
        evidence TEXT NOT NULL, PRIMARY KEY(id,bar));
    CREATE INDEX IF NOT EXISTS paper_delivery ON event(delivery,seq);
    """)
    db.execute("PRAGMA foreign_keys=ON")
    return db


def require_mode(directory):
    if (directory / MARKER).read_text().splitlines()[:1] != [VERSION] or not (directory / DATABASE).is_file():
        raise ValueError("invalid paper-only mode; old paths remain blocked")


def enable(directory):
    """Explicit operator cutover only while the old writers and delivery are stopped."""
    from . import code_review
    if code_review.enabled(directory):
        raise ValueError("code review mode active")
    recipient()
    if enabled(directory):
        require_mode(directory)
        if (directory / MARKER).read_text().splitlines() != [VERSION, recipient()]:
            raise ValueError("paper recipient changed")
        return
    require_idle(directory)
    with closing(connect(directory)):
        pass
    with (directory / MARKER).open("x") as flag:
        flag.write(VERSION + "\n" + recipient() + "\n")


def require_idle(directory):
    legacy = directory / "ai-review.db"
    if legacy.exists():
        with closing(sqlite3.connect(legacy.as_uri() + "?mode=ro", uri=True)) as db:
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "reviews" in tables and db.execute(
                    "SELECT 1 FROM reviews WHERE state IN ('queued','retry_pending','sending')").fetchone():
                raise ValueError("legacy signal delivery outstanding; inspect before switching")
            if "pending_outbox" in tables and db.execute(
                    "SELECT 1 FROM pending_outbox WHERE state IN ('queued','retry_pending','sending')").fetchone():
                raise ValueError("pending delivery outstanding; inspect before switching")
            if "pending_setup" in tables and db.execute(
                    f"SELECT 1 FROM pending_setup WHERE state IN ('{pending.ACTIVE_SQL}') AND expires>?",
                    (time.time(),)).fetchone():
                raise ValueError("legacy setup active; wait for expiry or resolve separately")


def stamp(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%d %b %H:%M UTC")


def log(db, key, tag, at, candle=None, timeframe="15M"):
    r = db.execute("SELECT * FROM paper WHERE id=?", (key,)).fetchone()
    plan = json.loads(r["plan"])
    side = {"bullish": "LONG", "bearish": "SHORT"}[r["direction"]]
    lines = [f"🧪 PAPER ONLY • PF {key} • {r['symbol']} {side}", tag + " | " + stamp(at)]
    if tag == "WAIT_ENTRY":
        lines += [f"4H {r['pattern']} | 15M closed bars", f"Reference {plan['reference']} | SL {plan['stop']}",
                  " • ".join(f"TP{i} {p}" for i, p in enumerate(plan["targets"], 1)),
                  f"Start {stamp(r['start'])} → {stamp(r['expires'])}"]
    else:
        lines += [f"Highest TP: {r['highest']} | First result: {r['outcome'] or 'PENDING'}",
                  f"{timeframe} OHLC • not an exchange fill"]
    lines.append("Simulation only • No order • No leverage or liquidation check")
    db.execute("INSERT INTO event(id,tag,at_close,evidence,body) VALUES(?,?,?,?,?)",
               (key, tag, at, bridge.canonical(candle) if candle else None, "\n".join(lines)))


def register(directory):
    """Freeze first fresh EOD-independent cohort per 4H close, including zero matches."""
    from . import pattern_report as worker
    require_mode(directory)
    report = worker.build(directory)
    with closing(connect(directory)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        clock = datetime.now(timezone.utc)
        close = int(datetime.fromisoformat(report["close"]).timestamp())
        if (report["version"] != worker.VERSION or report["shadow_only"] is not True
                or report["trade_eligible"] is not False or report["matches"] != len(report["items"])
                or not worker.current(report, clock) or bridge.snapshot(directory)[0] != report["snapshot"]):
            raise ValueError("invalid paper snapshot")
        if db.execute("SELECT 1 FROM cohort WHERE bar=?", (close,)).fetchone():
            return {"duplicate": True, "created": 0}
        now = int(clock.timestamp())
        start = (now // BAR + 1) * BAR
        # Do not publish plans with under one minute left for delivery before observation.
        if start - now < 60:
            start += BAR
        excluded = Counter()
        active = {r[0] for r in db.execute("SELECT symbol FROM paper WHERE terminal=0")}
        todo = {}
        for row in report["items"]:
            if (row["review_only"] is not True or report["global_blockers"] or row["blockers"]
                    or row["state"] != "CONFIRMED" or "hypothesis" not in row):
                continue
            symbol = row["symbol"]
            if not re.fullmatch("[A-Z0-9]+_USDT", symbol):
                raise ValueError("unexpected contract")
            if symbol in active:
                excluded["already_open"] += 1
                continue
            if symbol in todo:
                if any(todo[symbol][k] != row[k] for k in ("direction", "hypothesis")):
                    raise ValueError("conflicting plans")
                continue
            validate(row)
            todo[symbol] = row
        db.execute("INSERT INTO cohort VALUES(?,?,?,?,?)",
                   (close, report["snapshot"], now, bridge.canonical(report), "{}"))
        created = 0
        for symbol, row in sorted(todo.items()):
            if len(active) + created >= MAX_ACTIVE:
                excluded["capacity"] += 1
                continue
            key = f"{close // WINDOW}-{symbol.split('_')[0]}"
            db.execute("INSERT INTO paper(id,symbol,bar,pattern,direction,plan,start,cursor,expires,state) "
                       "VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (key, symbol, close, row["pattern"], row["direction"],
                        bridge.canonical(row["hypothesis"]), start, start, start + BAR * HORIZON, "WAIT_ENTRY"))
            log(db, key, "WAIT_ENTRY", now)
            created += 1
        db.execute("UPDATE cohort SET exclusions=? WHERE bar=?", (bridge.canonical(excluded), close))
        return dict(created=created, excluded=dict(excluded), matches=report["matches"])


def levels(plan, direction):
    if direction not in ("bullish", "bearish") or len(plan["targets"]) != 3:
        raise ValueError("invalid plan")
    sign = 1 if direction == "bullish" else -1
    values = [pending.price(x) * sign for x in (plan["stop"], plan["reference"], *plan["targets"])]
    if any(x >= y for x, y in zip(values, values[1:])):
        raise ValueError("invalid price ordering")
    return sign, values


def validate(row):
    sign, (stop, entry, tp1, *_) = levels(row["hypothesis"], row["direction"])
    if tp1-entry < entry-stop or (entry-stop)*100 >= abs(entry)*5:
        raise ValueError("inconsistent shadow gates")


def step(row, candle):
    """One immutable completed bar. Reflect shorts to share all chronological rules."""
    sign, (sl, entry, *targets) = levels(json.loads(row["plan"]), row["direction"])
    _, op, hi, lo, _, volume = candle
    if D(volume) <= 0:
        return ["UNKNOWN"], True
    opening = sign * D(op)
    low, high = sorted((sign*D(lo), sign*D(hi)))
    waiting = row["state"] == "WAIT_ENTRY"
    n = row["highest"]
    hit = sum(high >= target for target in targets)
    stopped = low <= sl
    if waiting:
        if opening < entry:
            return ["GAP_UNKNOWN"], True
        if low > entry:
            return (["MISSED_BEFORE_ENTRY"], True) if hit else ([], False)
        # At the open the reference is first. Inside one bar the high/low order
        # versus a later retest is unknown. Never guess an entry or a win.
        if opening != entry and (hit or stopped):
            return ["AMBIGUOUS_ENTRY"], True
    events = ["ENTRY"] if waiting else []
    if hit > n and stopped:
        return events + ["AMBIGUOUS"], True
    if stopped:
        return events + ["SL" if not n else f"SL_AFTER_TP{n}"], True
    events += [f"TP{i}" for i in range(n + 1, hit + 1)]
    return events, hit == 3


class MinuteNeeded(Exception):
    """Roll back provisional changes before any external I/O."""


def minute_chain(data, parent):
    """Accept only a complete 15x1M partition of this exact last-price 15M candle."""
    start = parent[0]
    rows = pending.parse_completed(data, start+BAR-60, interval=60, exact=True)
    if list(rows) != list(range(start, start+BAR, 60)):
        raise ValueError("1M sequence incomplete")
    parts = list(rows.values())
    if any(D(x[5]) <= 0 for x in parts):
        raise ValueError("1M has unverified volume")
    aggregate = (D(parts[0][1]), max(D(x[2]) for x in parts), min(D(x[3]) for x in parts),
                 D(parts[-1][4]), sum(D(x[5]) for x in parts))
    if aggregate != tuple(map(D, parent[1:])):
        raise ValueError("1M/15M mismatch")
    return parts


def update(row, tag):
    row["state"] = tag
    if tag.startswith("TP"):
        row["highest"] = int(tag[-1])
        row["outcome"] = row["outcome"] or "TP1_FIRST"
    elif tag == "SL":
        row["outcome"] = "SL_FIRST"
    elif tag != "ENTRY":
        row["outcome"] = row["outcome"] or tag


def replay(row, parent, minutes):
    """Pure chronological sub-bar replay, preserving the information available at the open."""
    events, done = step(row, parent)
    t = parent[0]
    if not any(e.startswith("AMBIGUOUS") for e in events):
        return [(tag, t + BAR, parent, "15M") for tag in events], done, None
    if minutes is not None and t not in minutes:
        raise MinuteNeeded(t)
    raw = minutes.get(t) if minutes else None
    try:
        parts = minute_chain(raw, parent)
    except (ValueError, TypeError, KeyError, AttributeError, ArithmeticError, IndexError):
        return ([(tag, t+BAR, parent, "15M • 1M UNVERIFIED") for tag in events], True,
                ("DATA_UNVERIFIED", dict(parent=parent)))
    copy = dict(row)
    trail = []
    for bar in parts:
        changes, done = step(copy, bar)
        for tag in changes:
            update(copy, tag)
            trail.append((tag, bar[0]+60, bar, "1M"))
        if done:
            break
    reason = "SAME_MINUTE" if any(x[0].startswith("AMBIGUOUS") for x in trail) else "REPLAYED"
    return trail, done, (reason, dict(parent=parent, minutes=parts))


def advance(db, key, bars, last, minutes=None):
    """Persist checkpoints and the corresponding outbox records as a single transaction."""
    db.execute("BEGIN IMMEDIATE")
    row = dict(db.execute("SELECT * FROM paper WHERE id=?", (key,)).fetchone())
    if row["terminal"] or row["cursor"] > last:
        return 0
    initial = db.execute("SELECT delivery,sent_at FROM event WHERE id=? AND tag='WAIT_ENTRY'", (key,)).fetchone()
    if initial["delivery"] != "sent" or not initial["sent_at"] or initial["sent_at"] >= row["start"]:
        db.execute("UPDATE paper SET terminal=1,state='UNANNOUNCED',outcome='UNANNOUNCED' WHERE id=?", (key,))
        db.execute("UPDATE event SET delivery='expired' WHERE id=? AND delivery IN ('queued','retry_pending')", (key,))
        return 0
    problem = None
    end = min(last + BAR, row["expires"])
    for opened in range(row["cursor"], end, BAR):
        bar = bars.get(opened)
        if not bar or bar[0] != opened:
            problem = "MISSING_15M"
            if last < row["expires"]:
                break
            trail, done = [("MISSING_HISTORY", opened+BAR, None, "15M")], True
        else:
            trail, done, detail = replay(row, bar, minutes)
            if detail:
                why, evidence = detail
                db.execute("INSERT INTO replay VALUES(?,?,?,?)",
                           (key, opened, why, bridge.canonical(evidence)))
        if not done and opened + BAR == row["expires"]:
            entered = row["state"] != "WAIT_ENTRY" or any(evt[0] == "ENTRY" for evt in trail)
            trail.append(("TIMEOUT" if entered else "NO_RETEST", opened+BAR, bar, "15M"))
            done = True
        for tag, at, proof, interval in trail:
            update(row, tag)
            db.execute("UPDATE paper SET state=?,highest=?,outcome=? WHERE id=?",
                       (tag, row["highest"], row["outcome"], key))
            log(db, key, tag, at, proof, interval)
        db.execute("UPDATE paper SET cursor=?,terminal=? WHERE id=?", (opened + BAR, int(done), key))
        if done:
            break
    db.execute("UPDATE paper SET problem=? WHERE id=?", (problem, key))
    return int(bool(problem))


async def monitor(directory, client):
    """Use the existing public exchange client, publication lag and strict 15M parser."""
    require_mode(directory)
    with closing(connect(directory)) as db:
        plans = db.execute("SELECT * FROM paper WHERE terminal=0 ORDER BY cursor,id").fetchall()
        if not plans:
            return 0
        try:
            ms = await client.get("/api/v1/contract/ping")
            if type(ms) is not int or abs(ms/1000-time.time()) > 60:
                raise ValueError("clock skew")
        except (ExchangeResponseError, httpx.HTTPError, ValueError, OSError, TimeoutError):
            with db:
                db.execute("UPDATE paper SET problem='CLOCK_UNKNOWN' WHERE terminal=0")
            return len(plans)
        last = ((ms//1000 - pending.PUBLICATION_DELAY)//BAR - 1) * BAR
        lock = asyncio.Semaphore(3)

        async def check(r):
            if last < r["cursor"]:
                return 0
            bars = {}
            if r["cursor"] < r["expires"]:
                try:
                    async with lock, asyncio.timeout(16):
                        data = await client.get("/api/v1/contract/kline/" + r["symbol"],
                                                params={"interval": "Min15", "start": r["cursor"],
                                                        "end": min(last+BAR, r["expires"])})
                    bars = pending.parse_completed(data, last)
                except (AttributeError, ValueError, ArithmeticError, TypeError, KeyError, IndexError,
                        TimeoutError, OSError, httpx.HTTPError, ExchangeResponseError):
                    bars = {}
            minutes = {}
            while True:
                try:
                    with db:
                        return advance(db, r["id"], bars, last, minutes)
                except MinuteNeeded as need:
                    # No SQLite lock while waiting on the public exchange API.
                    opened, = need.args
                    minutes[opened] = None
                    if (opened + BAR > ms//1000 - pending.PUBLICATION_DELAY
                            or len(minutes) > 4):
                        continue
                    try:
                        async with lock, asyncio.timeout(7):
                            minutes[opened] = await client.get(
                                "/api/v1/contract/kline/" + r["symbol"],
                                params={"interval": "Min1", "start": opened, "end": opened+BAR-1})
                    except (ValueError, TypeError, TimeoutError, OSError, httpx.HTTPError,
                            ExchangeResponseError):
                        pass

        # Leave time under systemd's 120s timeout. Each plan's checkpoint is
        # atomic; unprocessed windows will be fetched from their last committed open.
        try:
            async with asyncio.timeout(90):
                return sum(await asyncio.gather(*(check(r) for r in plans)))
        except TimeoutError:
            with db:
                db.execute("UPDATE paper SET problem='BUDGET_EXCEEDED' WHERE terminal=0 AND cursor<=?",
                           (last,))
            return len(plans)


def deliver(directory, transport=None):
    """Durable private Telegram queue. Never automatically replay an uncertain POST."""
    from .pending_delivery import send
    require_mode(directory)
    if (directory / MARKER).read_text().splitlines() != [VERSION, recipient()]:
        raise ValueError("paper recipient changed")
    transport = transport or send
    with closing(connect(directory)) as db:
        for _ in range(8):
            with db:
                db.execute("BEGIN IMMEDIATE")
                now = time.time()
                db.execute("UPDATE event SET delivery='delivery_unknown' "
                           "WHERE delivery='sending' AND next_at<=?", (now,))
                db.execute("""UPDATE event SET delivery='expired'
                    WHERE tag='WAIT_ENTRY' AND delivery IN ('queued','retry_pending')
                    AND id IN (SELECT id FROM paper WHERE start<=? OR terminal=1)""", (now + 5,))
                event = db.execute("""SELECT * FROM event WHERE delivery IN ('queued','retry_pending','sending')
                                     ORDER BY seq LIMIT 1""").fetchone()
                if not event or event["delivery"] == "sending" or now < event["next_at"]:
                    return
                db.execute("UPDATE event SET delivery='sending',next_at=?,attempts=attempts+1 WHERE seq=?",
                           (now + 120, event["seq"]))
            try:
                state, delay, msg = transport(event["body"])
                if state not in ("sent", "retry_pending", "delivery_failed") or (
                        state == "sent" and (type(msg) is not int or msg <= 0)):
                    state, delay, msg = "delivery_unknown", 0, None
            except Exception:
                state, delay, msg = "delivery_unknown", 0, None
            if state == "retry_pending" and event["attempts"] >= 4:
                state = "delivery_failed"
            with db:
                completed = time.time()
                db.execute("UPDATE event SET delivery=?,next_at=?,message_id=?,sent_at=? "
                           "WHERE seq=? AND delivery='sending'",
                           (state, completed + delay, msg, completed if state == "sent" else None, event["seq"]))
            if state == "retry_pending":
                break
            time.sleep(1.1)  # bound bursts to the single private recipient


def status(directory, limit=20):
    if not enabled(directory):
        return dict(mode="OFF")
    require_mode(directory)
    with closing(sqlite3.connect((directory / DATABASE).as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        cohort = db.execute("SELECT * FROM cohort ORDER BY bar DESC LIMIT 1").fetchone()
        last = None
        if cohort:
            evidence = json.loads(cohort["evidence"])
            last = dict(close=evidence["close"], snapshot=cohort["digest"], matches=evidence["matches"],
                        eligible=evidence["review_symbols"], exclusions=json.loads(cohort["exclusions"]),
                        blockers=evidence["blockers"], global_blockers=evidence["global_blockers"])
        outcomes = dict(db.execute("SELECT coalesce(outcome,'PENDING'),count(*) FROM paper GROUP BY 1"))
        resolved = outcomes.get('TP1_FIRST', 0) + outcomes.get('SL_FIRST', 0)
        reached = [db.execute("SELECT count(*) FROM paper WHERE highest>=?", (i,)).fetchone()[0]
                   for i in (1, 2, 3)]
        recent = [dict(row) for row in db.execute(
            """SELECT e.seq,e.id,p.symbol,p.direction,e.tag,e.at_close,e.delivery,e.message_id
               FROM event e JOIN paper p ON p.id=e.id ORDER BY seq DESC LIMIT ?""", (limit,))]
        return dict(mode=VERSION, paper_only=True,
                    minute_replays=dict(db.execute("SELECT reason,count(*) FROM replay GROUP BY reason")), orders=False, last_screen=last, outcomes=outcomes,
                    first_touch_resolved=resolved, first_touch_total=sum(outcomes.values()),
                    tp1_first_fraction=outcomes.get("TP1_FIRST", 0)/resolved if resolved else None,
                    targets_touched=reached,
                    touched_stop=db.execute("SELECT count(*) FROM event WHERE tag GLOB 'SL*'").fetchone()[0],
                    unresolved_data=db.execute("SELECT count(*) FROM paper WHERE terminal=0 AND problem IS NOT NULL").fetchone()[0],
                    delivery=dict(db.execute("SELECT delivery,count(*) FROM event GROUP BY delivery")),
                    open_count=db.execute("SELECT count(*) FROM paper WHERE terminal=0").fetchone()[0],
                    recent=recent, interpretation="Simulated touches only; no fill, liquidation or PnL verification.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["screen", "status", "enable-private-test"])
    parser.add_argument("--directory", type=Path, required=True)
    args = parser.parse_args()
    directory = args.directory.resolve()
    if args.action == "enable-private-test":
        enable(directory)
    if args.action == "screen":
        if not enabled(directory):
            return
        try:
            print(bridge.canonical(register(directory)))
        except Exception as exc:
            # The scan service stays independent. Never print snapshot or secrets.
            print(bridge.canonical(dict(paper_error=type(exc).__name__)))
            raise SystemExit(1) from None
    else:
        print(bridge.canonical(status(directory)))


if __name__ == "__main__":
    main()
