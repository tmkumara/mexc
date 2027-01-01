"""Persistent AI-authored conditional setups and completed-candle monitoring."""
import argparse
import asyncio
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import time
import sqlite3
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import ai_bridge as bridge
from .exchange.http_client import ExchangeResponseError, MexcHttpClient
from .validation_evidence import check_tick, require_action_evidence

INTERVAL = 900
PUBLICATION_DELAY = 45
ACTIVE = ("PENDING", "MONITORING", "CONFIRMATION_DETECTED", "AWAITING_AI_REVALIDATION")
ACTIVE_SQL = "','".join(ACTIVE)
LIMIT = 24
MAX_LIFETIME = 7 * 86400
RETENTION = 90 * 86400
CONFIRMATION_MAX_AGE = 3600


def price(value):
    result = Decimal(str(value))
    if not result.is_finite() or result <= 0 or not -18 <= result.adjusted() <= 12:
        raise ValueError("invalid price")
    return result


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["breakout", "breakdown", "bullish_retest", "bearish_retest",
                  "bullish_rejection", "bearish_rejection"]
    level: Decimal
    min_volume: Decimal | None = None

    @model_validator(mode="after")
    def check_levels(self):
        price(self.level)
        if self.min_volume is not None:
            price(self.min_volume)
        return self


class Setup(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    request_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{8,64}$")
    snapshot: str = Field(pattern=r"^[a-f0-9]{64}$")
    symbol: str = Field(pattern=r"^[A-Z0-9]{1,32}_USDT$")
    direction: Literal["bullish", "bearish"]
    category: str = Field(min_length=1, max_length=100)
    entry_low: Decimal
    entry_high: Decimal
    rule: Rule
    invalidation: Decimal
    targets: list[Decimal] = Field(default_factory=list, max_length=3)
    # Explicit opt-in. Never turn a legacy watchlist or a free-text SL into a signal.
    direct_stop: Decimal | None = None
    expires: int = Field(strict=True)
    reason: str = Field(min_length=1, max_length=1800)

    @model_validator(mode="after")
    def check_geometry(self):
        levels = [self.invalidation, self.entry_low, self.entry_high, self.rule.level,
                  *self.targets]
        for level in levels:
            price(level)
        bullish = self.direction == "bullish"
        kinds = {"breakout", "bullish_retest", "bullish_rejection"}
        if (self.rule.kind in kinds) != bullish or self.entry_low > self.entry_high:
            raise ValueError("invalid direction or entry zone")
        if bullish:
            if not self.invalidation < min(self.entry_low, self.rule.level):
                raise ValueError("invalid bullish invalidation")
            ordered = [self.entry_high, *self.targets]
        else:
            if not self.invalidation > max(self.entry_high, self.rule.level):
                raise ValueError("invalid bearish invalidation")
            ordered = [-self.entry_low, *(-target for target in self.targets)]
        if any(a >= b for a, b in zip(ordered, ordered[1:])):
            raise ValueError("invalid proposed targets")
        if self.direct_stop is not None:
            price(self.direct_stop)
            if len(self.targets) != 3:
                raise ValueError("direct Telegram requires three targets")
            if (bullish and self.rule.level >= self.entry_high
                    or not bullish and self.rule.level <= self.entry_low):
                raise ValueError("confirmation cannot close in entry zone")
            if (bullish and self.direct_stop > self.invalidation
                    or not bullish and self.direct_stop < self.invalidation):
                raise ValueError("stop inside structural invalidation")
        return self

    def validate_market(self, snapshot, now, entry=None):
        if self.symbol not in snapshot.get("ai_eligible", []):
            raise ValueError("symbol not eligible")
        evidence = require_action_evidence(snapshot, self.symbol, datetime.fromtimestamp(now, timezone.utc))
        levels = [self.entry_low, self.entry_high, self.rule.level, self.invalidation, *self.targets]
        if self.direct_stop is not None:
            if evidence is None:
                raise ValueError("direct Telegram requires V2.3 candle evidence")
            levels.append(self.direct_stop)
        if entry is not None:
            levels.append(entry)
        if not check_tick(snapshot, self.symbol, levels) and self.direct_stop is not None:
            raise ValueError("direct Telegram requires verified tick")


def connect(directory):
    db = bridge.connect(directory)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript(f"""
        CREATE TABLE IF NOT EXISTS pending_setup(
            id TEXT PRIMARY KEY, symbol TEXT NOT NULL, direction TEXT NOT NULL,
            spec TEXT NOT NULL, created REAL NOT NULL, expires INTEGER NOT NULL,
            state TEXT NOT NULL, checkpoint INTEGER NOT NULL, candles TEXT NOT NULL DEFAULT '[]',
            evidence TEXT, updated REAL NOT NULL, decision TEXT, signal_id TEXT,
            monitor_error TEXT
        );
        CREATE UNIQUE INDEX IF NOT EXISTS pending_active_symbol_direction
            ON pending_setup(symbol,direction) WHERE state IN ('{ACTIVE_SQL}');
        CREATE TABLE IF NOT EXISTS pending_history(
            sequence INTEGER PRIMARY KEY, setup_id TEXT NOT NULL
                REFERENCES pending_setup(id) ON DELETE CASCADE,
            state TEXT NOT NULL, at REAL NOT NULL, detail TEXT
        );
        CREATE TABLE IF NOT EXISTS pending_outbox(
            setup_id TEXT PRIMARY KEY REFERENCES pending_setup(id) ON DELETE CASCADE,
            event TEXT NOT NULL, state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
            next_at REAL NOT NULL DEFAULT 0, message_id INTEGER
        );
        CREATE TABLE IF NOT EXISTS pending_monitor_health(
            id INTEGER PRIMARY KEY CHECK(id=1), observed REAL NOT NULL, errors INTEGER NOT NULL
        );
    """)
    return db


def transition(db, setup_id, state, now, detail=None):
    db.execute("UPDATE pending_setup SET state=?,updated=? WHERE id=?", (state, now, setup_id))
    db.execute("INSERT INTO pending_history(setup_id,state,at,detail) VALUES(?,?,?,?)",
               (setup_id, state, now, bridge.canonical(detail) if detail is not None else None))
    if state in {"INVALIDATED", "EXPIRED", "REJECTED", "APPROVED", "MONITORING"}:
        db.execute("UPDATE pending_outbox SET state='obsolete' WHERE setup_id=? "
                   "AND state IN ('queued','retry_pending')", (setup_id,))


def expire(db, now):
    rows = db.execute(f"SELECT id FROM pending_setup WHERE state IN ('{ACTIVE_SQL}') AND expires<=?",
                      (now,))
    for row in rows.fetchall():
        transition(db, row["id"], "EXPIRED", now)


def submit(directory, body):
    from . import code_review
    if code_review.enabled(directory):
        raise ValueError("scanner-authored plans only")
    setup = Setup.model_validate(body)
    # Preserve canonical request bytes on idempotent pre-upgrade submissions.
    exclude = {"direct_stop"} if setup.direct_stop is None else set()
    spec = bridge.canonical(setup.model_dump(mode="json", exclude=exclude))
    with closing(connect(directory)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        old = db.execute("SELECT spec,state FROM pending_setup WHERE id=?", (setup.request_id,)).fetchone()
        if old:
            if old["spec"] != spec:
                raise ValueError("immutable setup conflict")
            return {"id": setup.request_id, "state": old["state"]}
        digest, snapshot = bridge.snapshot(directory)
        now = time.time()
        expire(db, now)
        if digest != setup.snapshot:
            raise ValueError("snapshot mismatch")
        setup.validate_market(snapshot, now)
        existing = db.execute(
            f"SELECT 1 FROM pending_setup WHERE symbol=? AND direction=? AND state IN ('{ACTIVE_SQL}')",
            (setup.symbol, setup.direction),
        ).fetchone()
        if existing:
            raise sqlite3.IntegrityError("duplicate setup")
        if not now + INTERVAL <= setup.expires <= now + MAX_LIFETIME:
            raise ValueError("invalid expiry")
        count = db.execute(f"SELECT count(*) FROM pending_setup WHERE state IN ('{ACTIVE_SQL}')").fetchone()[0]
        if count >= LIMIT:
            raise ValueError("active setup capacity reached")
        # The registration candle can invalidate, but cannot provide confirmation.
        checkpoint = (int(now) // INTERVAL - 1) * INTERVAL
        db.execute("INSERT INTO pending_setup(id,symbol,direction,spec,created,expires,state,checkpoint,updated) "
                   "VALUES(?,?,?,?,?,?,?,?,?)", (setup.request_id, setup.symbol, setup.direction,
                   spec, now, setup.expires, "PENDING", checkpoint, now))
        transition(db, setup.request_id, "PENDING", now)
    return {"id": setup.request_id, "state": "PENDING"}


def parse_completed(data, expected, *, interval=INTERVAL, exact=False):
    if interval not in (INTERVAL, 60):
        raise ValueError("unsupported completed bar size")
    keys = ("time", "open", "high", "low", "close", "vol")
    if any(type(data.get(key)) is not list for key in keys):
        raise ValueError("invalid candle arrays")
    result = {}
    for opened, o, h, l, c, v in zip(*(data[key] for key in keys), strict=True):
        if type(opened) is not int or opened <= 0 or opened % interval:
            raise ValueError("unaligned candle")
        if opened > expected and not exact:
            continue
        o, h, l, c = map(price, (o, h, l, c))
        v = Decimal(str(v))
        if not v.is_finite() or v < 0 or l > min(o, c) or h < max(o, c):
            raise ValueError("invalid OHLCV")
        candle = [opened, *(str(value) for value in (o, h, l, c, v))]
        if opened in result and (exact or result[opened] != candle):
            raise ValueError("conflicting duplicate candle")
        result[opened] = candle
    return dict(sorted(result.items()))


def evaluate(setup, candle, previous):
    _, o, h, l, c, v = candle
    o, h, l, c, v = map(Decimal, (o, h, l, c, v))
    rule = setup.rule
    level = rule.level
    bullish = setup.direction == "bullish"
    invalidated = l <= setup.invalidation if bullish else h >= setup.invalidation
    kind = rule.kind
    prior = Decimal(previous[4]) if previous else None
    if kind == "breakout":
        confirmed = (prior if prior is not None else o) <= level < c
    elif kind == "breakdown":
        confirmed = (prior if prior is not None else o) >= level > c
    elif kind == "bullish_retest":
        confirmed = prior is not None and prior > level and l <= level < c
    elif kind == "bearish_retest":
        confirmed = prior is not None and prior < level and h >= level > c
    elif kind == "bullish_rejection":
        confirmed = l <= level <= o < c
    else:
        confirmed = h >= level >= o > c
    return confirmed and (rule.min_volume is None or v >= rule.min_volume), invalidated


def advance(db, row, candles, expected, now):
    setup = Setup.model_validate_json(row["spec"])
    history = json.loads(row["candles"])
    state = row["state"]
    if state == "PENDING":
        state = "MONITORING"
        transition(db, row["id"], state, now)
    checkpoint = row["checkpoint"]
    error = None
    if state == "AWAITING_AI_REVALIDATION":
        event = json.loads(row["evidence"])
        if event["candle"][0] + INTERVAL + CONFIRMATION_MAX_AGE < now:
            transition(db, row["id"], "MONITORING", now, {"superseded": event["id"]})
            db.execute("UPDATE pending_setup SET evidence=NULL WHERE id=?", (row["id"],))
            state = "MONITORING"
    while checkpoint + INTERVAL <= expected:
        opened = checkpoint + INTERVAL
        candle = candles.get(opened)
        if candle is None:
            error = f"missing completed candle at {opened}"
            break
        confirmed, invalidated = evaluate(setup, candle, history[-1] if history else None)
        checkpoint = opened
        history = [*history[-31:], candle]
        if invalidated:
            transition(db, row["id"], "INVALIDATED", now,
                       {"candle": candle, "ambiguous": confirmed or opened < row["created"]})
            break
        if state != "MONITORING" or opened < row["created"]:
            continue
        direct = setup.direct_stop is not None
        if direct:
            # Do not alert on an already reached TP1, even during gap recovery.
            touched = (Decimal(candle[2]) >= setup.targets[0] if setup.direction == "bullish"
                       else Decimal(candle[3]) <= setup.targets[0])
            if touched:
                transition(db, row["id"], "INVALIDATED", now, {"candle": candle, "tp1_touched": True})
                break
            # A recovered past trigger or an out-of-zone close is not a new entry.
            if opened != expected or not setup.entry_low <= Decimal(candle[4]) <= setup.entry_high:
                continue
        if not confirmed:
            continue
        event = {"candle": candle, "detected": now, "rule": setup.rule.model_dump(mode="json")}
        event["id"] = hashlib.sha256(bridge.canonical([row["id"], event]).encode()).hexdigest()
        encoded = bridge.canonical(event)
        db.execute("UPDATE pending_setup SET evidence=? WHERE id=?", (encoded, row["id"]))
        transition(db, row["id"], "CONFIRMATION_DETECTED", now, event)
        if opened + INTERVAL + CONFIRMATION_MAX_AGE < now:
            transition(db, row["id"], "MONITORING", now, {"superseded": event["id"]})
            db.execute("UPDATE pending_setup SET evidence=NULL WHERE id=?", (row["id"],))
            continue
        db.execute("INSERT OR REPLACE INTO pending_outbox(setup_id,event,state) VALUES(?,?,'queued')",
                   (row["id"], event["id"]))
        state = "RULE_CONFIRMED" if direct else "AWAITING_AI_REVALIDATION"
        transition(db, row["id"], state, now)
    db.execute("UPDATE pending_setup SET checkpoint=?,candles=?,monitor_error=? WHERE id=?",
               (checkpoint, bridge.canonical(history), error, row["id"]))
    return error


async def monitor(directory, client):
    try:
        exchange_ms = await client.get("/api/v1/contract/ping")
        now = time.time()
        if type(exchange_ms) is not int or abs(exchange_ms / 1000 - now) > 60:
            raise ValueError("invalid or divergent exchange clock")
    except (ValueError, httpx.HTTPError, ExchangeResponseError):
        with closing(connect(directory)) as db, db:
            now = time.time()
            db.execute("BEGIN IMMEDIATE")
            expire(db, now)
            db.execute("INSERT OR REPLACE INTO pending_monitor_health VALUES(1,?,1)", (now,))
            db.execute(f"UPDATE pending_setup SET monitor_error=? WHERE state IN ('{ACTIVE_SQL}')",
                       ("exchange clock unavailable",))
        raise
    expected = ((exchange_ms // 1000 - PUBLICATION_DELAY) // INTERVAL - 1) * INTERVAL
    with closing(connect(directory)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        expire(db, now)
        db.execute(f"DELETE FROM pending_setup WHERE state NOT IN ('{ACTIVE_SQL}') AND updated<?",
                   (now - RETENTION,))
        symbols = db.execute(f"SELECT symbol,min(checkpoint) AS checkpoint FROM pending_setup "
                             f"WHERE state IN ('{ACTIVE_SQL}') GROUP BY symbol ORDER BY symbol").fetchall()
    errors = 0
    semaphore = asyncio.Semaphore(4)

    async def fetch(symbol, checkpoint):
        async with semaphore:
            try:
                async with asyncio.timeout(18):
                    data = await client.get(f"/api/v1/contract/kline/{symbol}",
                                            params={"interval": "Min15", "start": checkpoint + INTERVAL,
                                                    "end": expected + INTERVAL})
                return parse_completed(data, expected), None
            except (ValueError, ArithmeticError, AttributeError, TimeoutError, httpx.HTTPError,
                    ExchangeResponseError):
                return {}, "15M market data unavailable or malformed"

    due = [(symbol, checkpoint) for symbol, checkpoint in symbols if checkpoint < expected]
    results = await asyncio.gather(*(fetch(symbol, checkpoint) for symbol, checkpoint in due))
    for (symbol, checkpoint), (candles, error) in zip(due, results, strict=True):
        with closing(connect(directory)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            now = time.time()
            expire(db, now)
            rows = db.execute(f"SELECT * FROM pending_setup WHERE symbol=? AND state IN ('{ACTIVE_SQL}') "
                              "AND checkpoint<?", (symbol, expected)).fetchall()
            for row in rows:
                if error:
                    db.execute("UPDATE pending_setup SET monitor_error=? WHERE id=?", (error, row["id"]))
                    errors += 1
                elif row["checkpoint"] >= checkpoint:
                    errors += bool(advance(db, row, candles, expected, now))
    with closing(connect(directory)) as db, db:
        db.execute("INSERT OR REPLACE INTO pending_monitor_health VALUES(1,?,?)", (time.time(), errors))
    return errors


async def run(directory):
    from . import code_review
    if code_review.enabled(directory):
        return 0  # Never confirm or send a legacy 15M setup in code-review mode.
    async with MexcHttpClient(base_url="https://contract.mexc.com", timeout=5, requests_per_second=3, max_attempts=2) as client:
        from . import pattern_paper
        if pattern_paper.enabled(directory):
            return await pattern_paper.monitor(directory, client)
        return await monitor(directory, client)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    options = parser.parse_args()
    print(bridge.canonical({"monitor_errors": asyncio.run(run(options.directory))}))
