from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from io import BytesIO
from urllib.error import HTTPError, URLError
from pathlib import Path
import sqlite3

import pytest
from pydantic import ValidationError

from mexc_scanner import ai_bridge, mcp_server, pending_delivery
from mexc_scanner import pending_revalidation as revalidation
from mexc_scanner import pending_setups as pending
from mexc_scanner.exchange.models import Candle
from mexc_scanner.runtime_scan import outcome

CLOSE_4H = 1_800_000_000
OPEN = CLOSE_4H + 900
SYMBOL = "BTC_USDT"
CANDLE = [OPEN, "100", "108", "99", "106", "500"]


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


def arrays(*rows):
    return dict(zip(("time", "open", "high", "low", "close", "vol"),
                    (list(values) for values in zip(*rows)), strict=True))


class Exchange:
    def __init__(self, clock, *rows):
        self.clock = clock
        self.rows = rows
        self.calls = []

    async def get(self, path, params=None):
        if path.endswith("/ping"):
            return self.clock[0] * 1000
        self.calls.append((path, params))
        return arrays(*self.rows)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    clock = [CLOSE_4H + 100]
    monkeypatch.setattr(pending.time, "time", lambda: clock[0])
    snapshot = dict(as_of=iso(CLOSE_4H + 60), ai_eligible=[SYMBOL],
                    dashboard_candles={SYMBOL: [[iso(CLOSE_4H - 14400), "100", "108", "90", "104"]]},
                    contract_risk={SYMBOL: {"priceUnit": "0.5"}}, timeframes={SYMBOL: {"1H": {}, "1D": {}}})
    (tmp_path / "summary.json").write_text(json.dumps(snapshot))
    with closing(sqlite3.connect(tmp_path / "runtime.db")) as db, db:
        db.execute("CREATE TABLE signals(id TEXT PRIMARY KEY,payload TEXT,outcome TEXT)")
    spec = dict(request_id="test-btc-01", snapshot=ai_bridge.snapshot(tmp_path)[0],
                symbol=SYMBOL, direction="bullish", category="Breakout",
                entry_low="104", entry_high="107", rule=dict(kind="breakout", level="105"),
                invalidation="95", expires=CLOSE_4H + 14400, reason="Explicit scenario")
    pending.submit(tmp_path, spec)
    return tmp_path, clock, spec


async def detect(setup, *candles):
    path, clock, spec = setup
    clock[0] = OPEN + 950
    exchange = Exchange(clock, [CLOSE_4H, "100", "104", "99", "102", "450"], *candles)
    errors = await pending.monitor(path, exchange)
    assert len(exchange.calls) == 1
    return errors, revalidation.context(path, spec["request_id"])


def approval(context):
    return dict(decision="APPROVE", reason="Independent evaluation.",
                event_id=context["confirmation"]["id"], evidence_id=context["evidence_id"],
                signal=dict(direction="bullish", entry="106", stop="95",
                            targets=["111", "117", "124"], risk_assessment="Liquidation unavailable."))


def count(path, db_name, table):
    with closing(sqlite3.connect(path / db_name)) as db:
        return db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def test_submit_idempotency_and_duplicate(setup):
    path, _, spec = setup
    assert pending.submit(path, spec)["state"] == "PENDING"
    with pytest.raises(ValueError, match="immutable"):
        pending.submit(path, dict(spec, reason="different"))
    with pytest.raises(sqlite3.IntegrityError):
        pending.submit(path, dict(spec, request_id="test-btc-02"))
    assert count(path, "ai-review.db", "pending_history") == 1
    assert count(path, "runtime.db", "signals") == 0


@pytest.mark.parametrize("change", [
    {"invalidation": "105"}, {"reason": ""}, {"entry_low": "NaN"},
    {"targets": ["110", "109"]}, {"extra": True}, {"expires": "1800000000"},
    {"rule": {"kind": "eval", "level": 100}},
    {"rule": {"kind": "bearish_retest", "level": 100}},
    {"rule": {"kind": "breakout", "level": 100, "min_volume": -1}},
])
def test_setup_validation(setup, change):
    with pytest.raises(ValidationError):
        pending.Setup.model_validate(dict(setup[2], **change))


@pytest.mark.parametrize("kind,direction,prior,candle", [
    ("breakout", "bullish", "100", [OPEN, "100", "112", "99", "109", "500"]),
    ("breakdown", "bearish", "108", [OPEN, "110", "111", "99", "102", "500"]),
    ("bullish_retest", "bullish", "108", [OPEN, "110", "112", "104", "109", "500"]),
    ("bearish_retest", "bearish", "101", [OPEN, "101", "106", "99", "102", "500"]),
    ("bullish_rejection", "bullish", None, [OPEN, "107", "112", "104", "109", "500"]),
    ("bearish_rejection", "bearish", None, [OPEN, "104", "106", "98", "102", "500"]),
])
def test_rule_parameters(setup, kind, direction, prior, candle):
    spec = pending.Setup.model_validate(dict(setup[2], direction=direction,
              invalidation="95" if direction == "bullish" else "115",
              rule={"kind": kind, "level": "105", "min_volume": "500"}))
    previous = [0, "", "", "", prior, ""] if prior else None
    assert pending.evaluate(spec, candle, previous) == (True, False)
    assert pending.evaluate(spec, [*candle[:5], "499"], previous) == (False, False)


def test_parser_orders_deduplicates_and_excludes_future():
    future = [OPEN + 1800, *CANDLE[1:]]
    older = [OPEN - 900, *CANDLE[1:]]
    assert list(pending.parse_completed(arrays(future, CANDLE, older, CANDLE), OPEN)) == [OPEN - 900, OPEN]
    with pytest.raises(ValueError, match="conflicting"):
        pending.parse_completed(arrays(CANDLE, [*CANDLE[:5], "42"]), OPEN)
    with pytest.raises(ValueError):
        pending.parse_completed(arrays([OPEN + 1, *CANDLE[1:]]), OPEN)


@pytest.mark.asyncio
async def test_confirm_and_atomic_approval(setup):
    path, clock, setup_spec = setup
    errors, context = await detect(setup, CANDLE)
    assert errors == 0
    assert context["state"] == "AWAITING_AI_REVALIDATION"
    assert context["history"][1]["state"] == "CONFIRMATION_DETECTED"
    assert context["notification"]["state"] == "queued"
    assert not ai_bridge.read_snapshot(path)[1]["action_fresh"]
    assert count(path, "runtime.db", "signals") == 0
    result = revalidation.resolve(path, setup_spec["request_id"], approval(context))
    assert result["state"] == "APPROVED"
    with closing(sqlite3.connect(path / "runtime.db")) as db:
        payload = json.loads(db.execute("SELECT payload FROM signals").fetchone()[0])
    assert payload["signal_time"] == iso(clock[0])
    assert payload["trade_eligible"] is False and payload["liquidation_verified"] is False
    result = revalidation.context(path, setup_spec["request_id"])
    assert result["signal_delivery"] == "queued"
    assert result["notification"]["state"] == "obsolete"
    with pytest.raises(ValueError):
        revalidation.resolve(path, setup_spec["request_id"], approval(context))


@pytest.mark.asyncio
@pytest.mark.parametrize("fail", ["reused_id", "review_trigger", "mismatch", "tick", "stop", "stale", "wal"])
async def test_approval_fail_closed(setup, fail):
    path, clock, spec = setup
    _, context = await detect(setup, CANDLE)
    body = approval(context)
    expected_reviews = 0
    if fail == "reused_id":
        with closing(pending.connect(path)) as db, db:
            plan = revalidation.candidate(db.execute("SELECT * FROM pending_setup").fetchone(),
                                          revalidation.Resolution.model_validate(body), context, clock[0])
            db.execute("INSERT INTO reviews(id) VALUES(?)", (plan["id"],))
        expected_reviews = 1
    if fail == "review_trigger":
        with closing(pending.connect(path)) as db, db:
            db.execute("CREATE TRIGGER fail_review BEFORE INSERT ON reviews "
                       "BEGIN SELECT RAISE(ABORT,'forced rollback'); END")
    if fail == "mismatch":
        body["evidence_id"] = "a" * 64
    if fail == "tick":
        body["signal"]["entry"] = "105.1"
    if fail == "stop":
        body["signal"]["stop"] = "96"
    if fail == "stale":
        clock[0] += 900
    if fail == "wal":
        with closing(sqlite3.connect(path / "runtime.db")) as db:
            assert db.execute("PRAGMA journal_mode=wal").fetchone()[0] == "wal"
    with pytest.raises((ValueError, sqlite3.IntegrityError)):
        revalidation.resolve(path, spec["request_id"], body)
    assert count(path, "runtime.db", "signals") == 0
    assert count(path, "ai-review.db", "reviews") == expected_reviews
    assert revalidation.context(path, spec["request_id"])["state"] == "AWAITING_AI_REVALIDATION"


@pytest.mark.asyncio
async def test_same_candle_invalidation_is_ambiguous(setup):
    ambiguous = [OPEN, "100", "108", "94", "106", "500"]
    _, context = await detect(setup, ambiguous)
    assert context["state"] == "INVALIDATED"
    assert context["notification"] is None
    assert json.loads(context["history"][0]["detail"])["ambiguous"]


@pytest.mark.asyncio
async def test_missing_then_restart_and_invalidation_after_confirmation(setup):
    path, clock, spec = setup
    errors, result = await detect(setup)
    assert errors == 1 and "missing completed candle" in result["monitor_error"]
    clock[0] += 900
    invalidating = [OPEN + 900, "106", "108", "94", "102", "500"]
    assert await pending.monitor(path, Exchange(clock, invalidating, CANDLE, CANDLE)) == 0
    result = revalidation.context(path, spec["request_id"])
    assert result["state"] == "INVALIDATED"
    assert result["notification"]["state"] == "obsolete"


@pytest.mark.asyncio
async def test_publication_delay_and_expiry(setup):
    path, clock, spec = setup
    clock[0] = OPEN + 930
    await pending.monitor(path, Exchange(clock, [CLOSE_4H, "100", "104", "99", "102", "500"], CANDLE))
    assert revalidation.context(path, spec["request_id"])["confirmation"] is None
    clock[0] = spec["expires"]
    await pending.monitor(path, Exchange(clock, CANDLE))
    assert revalidation.context(path, spec["request_id"])["state"] == "EXPIRED"


@pytest.mark.asyncio
async def test_concurrent_cycles_produce_one_confirmation(setup):
    path, clock, spec = setup
    clock[0] = OPEN + 950
    def cycle():
        import asyncio
        return asyncio.run(pending.monitor(path, Exchange(clock, CANDLE,
                           [CLOSE_4H, "100", "104", "99", "102", "500"])))
    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(lambda _: cycle(), range(2))) == [0, 0]
    context = revalidation.context(path, spec["request_id"])
    assert [h["state"] for h in context["history"]].count("CONFIRMATION_DETECTED") == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("decision,state", [("CONTINUE", "MONITORING"), ("REJECT", "REJECTED")])
async def test_non_approval_resolution(setup, decision, state):
    path, _, spec = setup
    _, ctx = await detect(setup, CANDLE)
    result = revalidation.resolve(path, spec["request_id"], {
        "decision": decision, "event_id": ctx["confirmation"]["id"], "reason": "Review complete"})
    assert result["state"] == state
    assert revalidation.context(path, spec["request_id"])["notification"]["state"] == "obsolete"
    assert count(path, "runtime.db", "signals") == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("first", ["retry_pending", "delivery_unknown", "sent"])
async def test_notification_durable_and_duplicate_safe(setup, first):
    path, clock, spec = setup
    await detect(setup, CANDLE)
    calls = []
    def deliver(message):
        calls.append(message)
        if len(calls) > 1:
            return "sent", 0, 42
        return first, 5, 42 if first == "sent" else None
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda _: pending_delivery.dispatch(path, deliver), range(2)))
    assert len(calls) == 1
    assert "AI REVALIDATION REQUIRED" in calls[0]
    assert "NOT a trade signal" in calls[0]
    assert "Manually run the MEXC 4H Pattern Watch" in calls[0]
    pending_delivery.dispatch(path, deliver)
    assert len(calls) == 1
    clock[0] += 5
    pending_delivery.dispatch(path, deliver)
    result = revalidation.context(path, spec["request_id"])["notification"]
    if first == "retry_pending":
        assert len(calls) == 2 and result == {"state": "sent", "attempts": 2, "message_id": 42}
    else:
        assert len(calls) == 1 and result["state"] == first


@pytest.mark.parametrize("status,state,delay", [
    (429, "retry_pending", 8), (403, "delivery_failed", 0), (503, "delivery_unknown", 0),
    (None, "delivery_unknown", 0),
])
def test_actual_telegram_transport_classifies_without_disclosing_credentials(monkeypatch, status, state, delay):
    monkeypatch.setenv("MEXC_TELEGRAM_BOT_TOKEN", "fake-test-token")
    monkeypatch.setenv("MEXC_TELEGRAM_CHAT_ID", "test-only")
    def fail(request, timeout):
        assert timeout == 15
        if status is None:
            raise URLError("network timeout")
        raise HTTPError(request.full_url, status, "Test", {},
                        BytesIO(b'{"parameters":{"retry_after":8}}'))
    monkeypatch.setattr(pending_delivery, "urlopen", fail)
    assert pending_delivery.send("TEST") == (state, delay, None)


@pytest.mark.asyncio
async def test_registration_candle_cannot_confirm(setup):
    path, clock, spec = setup
    clock[0] = OPEN + 55
    exchange = Exchange(clock, [CLOSE_4H, "100", "108", "99", "106", "500"])
    assert await pending.monitor(path, exchange) == 0
    context = revalidation.context(path, spec["request_id"])
    assert context["state"] == "MONITORING" and not context["confirmation"]


@pytest.mark.asyncio
async def test_crashed_claim_is_never_replayed(setup):
    path, clock, spec = setup
    await detect(setup, CANDLE)
    with closing(pending.connect(path)) as db, db:
        db.execute("UPDATE pending_outbox SET state='sending',attempts=1,next_at=?", (clock[0]-1,))
    pending_delivery.dispatch(path, lambda _: pytest.fail("ambiguous send was replayed"))
    result = revalidation.context(path, spec["request_id"])
    assert result["notification"]["state"] == "delivery_unknown"


def test_pending_mcp_permissions(monkeypatch):
    from types import SimpleNamespace
    calls = []
    monkeypatch.setattr(mcp_server, "_oauth", True)
    monkeypatch.setattr(mcp_server, "bridge", lambda *args: calls.append(args) or {})
    monkeypatch.setenv("MEXC_MCP_ENABLE_WRITES", "1")
    monkeypatch.setattr(mcp_server, "get_access_token", lambda: None)
    with pytest.raises(PermissionError):
        mcp_server.get_pending_setups()
    monkeypatch.setattr(mcp_server, "get_access_token", lambda: SimpleNamespace(scopes=["mexc:read"]))
    mcp_server.get_pending_setups()
    with pytest.raises(PermissionError):
        mcp_server.resolve_pending_setup("test-btc-01", "REJECT", "Reason", "a"*64)
    monkeypatch.setattr(mcp_server, "get_access_token",
                        lambda: SimpleNamespace(scopes=["mexc:read", "mexc:review"]))
    mcp_server.resolve_pending_setup("test-btc-01", "REJECT", "Reason", "a"*64)
    monkeypatch.setenv("MEXC_MCP_ENABLE_WRITES", "0")
    with pytest.raises(PermissionError):
        mcp_server.resolve_pending_setup("test-btc-01", "REJECT", "Reason", "a"*64)
    assert len(calls) == 2


def test_intraperiod_outcomes_do_not_credit_partial_4h():
    boundary = datetime.fromtimestamp(CLOSE_4H, timezone.utc)
    signal = dict(signal_time=(boundary+timedelta(hours=1)).isoformat(),
                  entry="100", stop="90", targets=["110", "120", "130"], direction="bullish")
    def bar(open_time, low, high):
        return Candle(symbol=SYMBOL, open_time=open_time, open=Decimal(low), low=Decimal(low),
                      high=Decimal(high), close=Decimal(high), volume_contracts=Decimal(1))
    mixed = bar(boundary, "95", "140")
    assert outcome(signal, [mixed], mixed.close_time)["state"] == "ambiguous"
    no_entry = bar(boundary, "101", "140")
    post = bar(no_entry.close_time, "99", "103")
    assert outcome(signal, [no_entry, post], post.close_time)["state"] == "triggered"


def test_intraperiod_expiry_with_full_candle_coverage():
    boundary = datetime.fromtimestamp(CLOSE_4H, timezone.utc)
    signal = dict(signal_time=(boundary + timedelta(hours=1)).isoformat(),
                  entry="100", stop="90", targets=["110", "120", "130"], direction="bullish")
    bars = [Candle(symbol=SYMBOL, open_time=boundary+timedelta(hours=4*i),
                   open=Decimal(110), low=Decimal(110), high=Decimal(112),
                   close=Decimal(112), volume_contracts=Decimal(1)) for i in range(43)]
    assert outcome(signal, bars, bars[-1].close_time)["state"] == "expired_untriggered"
    bars[-1] = bars[-1].model_copy(update={"low": Decimal(95)})
    assert outcome(signal, bars, bars[-1].close_time)["state"] == "ambiguous"


def test_deploy_units():
    deploy = Path(__file__).resolve().parents[1] / "deploy"
    timer = (deploy / "mexc-v2-monitor.timer").read_text()
    service = (deploy / "mexc-v2-monitor.service").read_text()
    installer = (deploy / "install.sh").read_text()
    assert "00,15,30,45:55 UTC" in timer and "Persistent=true" in timer
    assert "User=mexcscanner" in service and "TimeoutStartSec=" in service
    assert "systemctl start mexc-v2-monitor.service" in installer
    assert "systemctl disable mexc-v2-monitor.timer" in installer
