"""Fresh revalidation context and atomic final research approval."""
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import re
import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from . import ai_bridge as bridge
from . import pending_setups as pending
from .exchange.models import Candle
from .market_structure import structure
from .telegram_format import format_signal


def check_id(setup_id):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{8,64}", setup_id):
        raise ValueError("invalid setup ID")


def record(db, row):
    result = {key: row[key] for key in ("id", "state", "created", "checkpoint",
                                        "signal_id", "monitor_error")}
    result["setup"] = json.loads(row["spec"])
    result["confirmation"] = json.loads(row["evidence"]) if row["evidence"] else None
    result["decision"] = json.loads(row["decision"]) if row["decision"] else None
    delivery = db.execute("SELECT state,attempts,message_id FROM pending_outbox WHERE setup_id=?",
                          (row["id"],)).fetchone()
    result["notification"] = dict(delivery) if delivery else None
    if row["signal_id"]:
        review = db.execute("SELECT state FROM reviews WHERE id=?", (row["signal_id"],)).fetchone()
        result["signal_delivery"] = review["state"] if review else None
    return result


def list_setups(directory, state="active", limit=20, offset=0):
    states = (*pending.ACTIVE, "APPROVED", "REJECTED", "INVALIDATED", "EXPIRED", "RULE_CONFIRMED")
    if state not in (*states, "active", "all") or not 1 <= limit <= 50 or not 0 <= offset <= 5000:
        raise ValueError("invalid filters")
    with closing(pending.connect(directory)) as db:
        db.execute("BEGIN")
        if state == "active":
            filter_sql, args = f"WHERE state IN ('{pending.ACTIVE_SQL}') AND expires>?", [time.time()]
        elif state == "all":
            filter_sql, args = "", []
        else:
            filter_sql, args = "WHERE state=?", [state]
        rows = db.execute(f"SELECT * FROM pending_setup {filter_sql} ORDER BY "
                          "CASE WHEN state='AWAITING_AI_REVALIDATION' THEN 0 ELSE 1 END,"
                          "created DESC,id LIMIT ? OFFSET ?", (*args, limit + 1, offset)).fetchall()
        health = db.execute("SELECT observed,errors FROM pending_monitor_health WHERE id=1").fetchone()
        return {"setups": [record(db, row) for row in rows[:limit]],
                "next_offset": offset + limit if len(rows) > limit else None,
                "monitor": dict(health) if health else None,
                "direct_telegram": {"stop_field": "direct_stop", "target_count": 3,
                                    "entry": "completed_15m_close_in_zone"}}


def read_structure(symbol, bars, now):
    candles = [Candle(symbol=symbol, open_time=datetime.fromisoformat(opened), open=Decimal(o),
                      high=Decimal(h), low=Decimal(l), close=Decimal(c), volume_contracts=Decimal(0))
               for opened, o, h, l, c in bars]
    result = structure(candles, datetime.fromtimestamp(now, timezone.utc), pending.PUBLICATION_DELAY)
    result["swings"] = result["swings"][-10:]
    result["events"] = result["events"][-10:]
    return json.loads(json.dumps(result, default=str))


def evidence(row, directory, now):
    digest, snapshot = bridge.snapshot(directory, bridge.READ_MAX_AGE)
    symbol = row["symbol"]
    bars = snapshot.get("dashboard_candles", {}).get(symbol, [])
    four_hour_close = datetime.fromisoformat(bars[-1][0]).timestamp() + 14400 if bars else None
    expected_4h = int(now - pending.PUBLICATION_DELAY) // 14400 * 14400
    expected_15m = (int(now - pending.PUBLICATION_DELAY) // pending.INTERVAL - 1) * pending.INTERVAL
    event = json.loads(row["evidence"]) if row["evidence"] else None
    limitations = []
    structure_4h = None
    if symbol in snapshot.get("ai_eligible", []) and four_hour_close == expected_4h:
        try:
            structure_4h = read_structure(symbol, bars[-48:], now)
        except (ValueError, ArithmeticError):
            pass
    if structure_4h is None:
        limitations.append("Latest completed 4H structure unavailable")
    if row["checkpoint"] != expected_15m or row["monitor_error"]:
        limitations.append("Latest completed 15M chain unavailable")
    if not event or now - event["candle"][0] - pending.INTERVAL > pending.CONFIRMATION_MAX_AGE:
        limitations.append("No confirmation within the last hour")
    if row["state"] != "AWAITING_AI_REVALIDATION" or row["expires"] <= now:
        limitations.append("Setup is ineligible for approval")
    evidence_id = None
    if not limitations:
        version = [row["id"], digest, row["checkpoint"], event["id"], json.loads(row["candles"])]
        evidence_id = hashlib.sha256(bridge.canonical(version).encode()).hexdigest()
    timeframes = snapshot.get("timeframes", {}).get(symbol, {})
    risk = snapshot.get("contract_risk", {}).get(symbol, {})
    return dict(evidence_id=evidence_id, latest_snapshot=digest, snapshot_as_of=snapshot["as_of"],
                candles_4h=bars[-48:], latest_4h_close=four_hour_close, structure_4h=structure_4h,
                market_regime=snapshot.get("market_regime"), benchmarks=snapshot.get("benchmarks", {}),
                market_coverage=snapshot.get("coverage"),
                patterns=snapshot.get("geometric_patterns", {}).get(symbol, []),
                timeframes=timeframes, risk=risk, liquidation_verified=False,
                approval_blockers=limitations,
                missing_context=[frame for frame in ("1H", "1D") if frame not in timeframes],
                expires_at=min(row["expires"], expected_15m + 2 * pending.INTERVAL + pending.PUBLICATION_DELAY,
                               event["candle"][0] + pending.INTERVAL + pending.CONFIRMATION_MAX_AGE) if evidence_id else None)


def context(directory, setup_id):
    check_id(setup_id)
    with closing(pending.connect(directory)) as db:
        db.execute("BEGIN")
        row = db.execute("SELECT * FROM pending_setup WHERE id=?", (setup_id,)).fetchone()
        if row is None:
            raise ValueError("unknown setup")
        result = record(db, row)
        result["candles_15m"] = json.loads(row["candles"])
        result["candle_columns"] = ["open_epoch", "open", "high", "low", "close", "volume"]
        result["history"] = [dict(item) for item in db.execute(
            "SELECT state,at,detail FROM pending_history WHERE setup_id=? ORDER BY sequence DESC LIMIT 30",
            (setup_id,))]
        try:
            result.update(evidence(row, directory, time.time()))
        except (OSError, ValueError, KeyError):
            result.update(evidence_id=None, approval_blockers=["4H snapshot unavailable"])
        return result


class FinalSignal(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    direction: Literal["bullish", "bearish"]
    entry: Decimal
    stop: Decimal
    targets: list[Decimal] = Field(min_length=3, max_length=3)
    risk_assessment: str = Field(min_length=1, max_length=700)


class Resolution(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    decision: Literal["APPROVE", "REJECT", "CONTINUE"]
    reason: str = Field(min_length=1, max_length=1000)
    event_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    evidence_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    signal: FinalSignal | None = None


def candidate(row, decision, current, now):
    setup = pending.Setup.model_validate_json(row["spec"])
    signal = decision.signal
    entry, stop, *targets = map(pending.price, [signal.entry, signal.stop, *signal.targets])
    if signal.direction != setup.direction or not setup.entry_low <= entry <= setup.entry_high:
        raise ValueError("approval conflicts with setup direction or zone")
    if (signal.direction == "bullish" and stop > setup.invalidation
            or signal.direction == "bearish" and stop < setup.invalidation):
        raise ValueError("stop lies inside structural invalidation")
    tick = current["risk"].get("priceUnit")
    if tick is not None:
        unit = pending.price(tick)
        if any(number % unit for number in (entry, stop, *targets)):
            raise ValueError("price is off tick")
    candle_close = datetime.fromtimestamp(current["latest_4h_close"], timezone.utc)
    key = hashlib.sha256(f"AI|{setup.symbol}|{candle_close.isoformat()}".encode()).hexdigest()
    plan = dict(id=key, symbol=setup.symbol, direction=signal.direction,
                signal_time=datetime.fromtimestamp(now, timezone.utc).isoformat(),
                entry=str(entry), stop=str(stop), targets=list(map(str, targets)),
                source="chatgpt_ai", status="research_only", trade_eligible=False,
                liquidation_verified=False, liquidation=None, patterns=[],
                reason=decision.reason + "\nRisk assessment: " + signal.risk_assessment,
                setup_id=row["id"], evidence_id=current["evidence_id"],
                confirmation_id=decision.event_id)
    bridge.notification_integrity(plan)
    risk = abs(entry - stop)
    plan.update(rr=[str(abs(target-entry)/risk) for target in targets], stop_pct=str(risk/entry*100))
    format_signal(plan)
    return plan


def attach_ledger(db, directory):
    # A file-backed SQLite super-journal commits the two databases as a unit.
    # WAL, memory and OFF journal modes cannot provide that guarantee.
    ledger = directory / "runtime.db"
    if not ledger.is_file():
        raise ValueError("runtime ledger missing")
    db.execute("ATTACH DATABASE ? AS runtime", (str(ledger),))
    for schema in ("main", "runtime"):
        if db.execute(f"PRAGMA {schema}.journal_mode").fetchone()[0] != "delete":
            raise ValueError("approval requires DELETE journaling in both ledgers")
        db.execute(f"PRAGMA {schema}.synchronous=FULL")


def resolve(directory, setup_id, body):
    from . import code_review
    if code_review.enabled(directory):
        raise ValueError("scanner-authored plans only")
    check_id(setup_id)
    decision = Resolution.model_validate(body)
    approval = decision.decision == "APPROVE"
    if approval != bool(decision.signal) or approval != bool(decision.evidence_id):
        raise ValueError("approval requires evidence ID and signal")
    with closing(pending.connect(directory)) as db, db:
        if approval:
            attach_ledger(db, directory)
        db.execute("BEGIN IMMEDIATE")
        now = time.time()
        row = db.execute("SELECT * FROM pending_setup WHERE id=?", (setup_id,)).fetchone()
        if not row or row["state"] != "AWAITING_AI_REVALIDATION" or row["expires"] <= now:
            raise ValueError("setup cannot be resolved")
        event = json.loads(row["evidence"])
        if event["id"] != decision.event_id:
            raise ValueError("superseded confirmation")
        signal_id = None
        state = {"APPROVE": "APPROVED", "REJECT": "REJECTED", "CONTINUE": "MONITORING"}[decision.decision]
        details = decision.model_dump(mode="json")
        if approval:
            current = evidence(row, directory, now)
            if current["evidence_id"] != decision.evidence_id:
                raise ValueError("stale or mismatched evidence")
            plan = candidate(row, decision, current, now)
            signal_id = plan["id"]
            details["revalidation"] = dict(current, candles_15m=json.loads(row["candles"]),
                                           confirmation=event)
            db.execute("INSERT INTO runtime.signals VALUES(?,?,?)",
                       (signal_id, bridge.canonical(plan),
                        bridge.canonical({"state": "pending", "targets_hit": 0})))
            db.execute("INSERT INTO reviews VALUES(?,?,?,?,?,?)",
                       (signal_id, current["evidence_id"],
                        bridge.canonical(dict(candidate=plan, reason=plan["reason"])),
                        "APPROVE", "queued", now))
            if evidence(row, directory, time.time())["evidence_id"] != decision.evidence_id:
                raise ValueError("evidence changed during approval")
        db.execute("UPDATE pending_setup SET decision=?,signal_id=?,evidence=? WHERE id=?",
                   (bridge.canonical(details), signal_id, None if state == "MONITORING" else row["evidence"],
                    setup_id))
        pending.transition(db, setup_id, state, now, details)
    return {"id": setup_id, "state": state, "signal_id": signal_id,
            "signal_delivery": "queued" if approval else None}
