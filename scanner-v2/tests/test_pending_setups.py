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


@pytest.fixture
def direct_body(setup):
    path, clock, original = setup
    # A current, continuous 4H snapshot is mandatory even for rule-only alerts.
    summary = path / "summary.json"
    snapshot = json.loads(summary.read_text())
    snapshot["publication_delay_seconds"] = 45
    snapshot["dashboard_candles"][SYMBOL] = [
        [iso(CLOSE_4H - 14400 * i), "100", "108", "90", "104"] for i in range(210, 0, -1)]
    summary.write_text(json.dumps(snapshot))
    return dict(original, request_id="pending-direct-01", snapshot=ai_bridge.snapshot(path)[0],
                direct_stop="94.5", targets=["111", "117", "124"])


def register_direct(setup, body):
    path, clock, _ = setup
    with closing(pending.connect(path)) as db, db:
        db.execute("DELETE FROM pending_setup")
    assert pending.submit(path, body)["state"] == "PENDING"
    return path, clock, body


@pytest.mark.parametrize("change", [
    {"targets": []}, {"targets": ["111", "117"]}, {"targets": ["112", "112", "114"]},
    {"targets": ["106", "115", "120"]}, {"direct_stop": "96"}, {"direct_stop": "94.75"},
    {"direct_stop": "-1"}, {"direct_stop": "NaN"}, {"direct_stop": "0"}
])
def test_direct_incomplete_or_invalid_plan_fails_closed(setup, direct_body, change):
    with pytest.raises(ValueError):
        register_direct(setup, dict(direct_body, **change))
    assert not revalidation.list_setups(setup[0])["setups"]


@pytest.mark.parametrize("missing", ["priceUnit", "publication_delay_seconds"])
def test_direct_requires_tick_and_evidence(setup, direct_body, missing):
    path = setup[0] / "summary.json"
    snapshot = json.loads(path.read_text())
    if missing == "priceUnit":
        snapshot["contract_risk"][SYMBOL].pop(missing)
    else:
        snapshot.pop(missing)
    path.write_text(json.dumps(snapshot))
    with pytest.raises(ValueError, match="direct Telegram"):
        register_direct(setup, dict(direct_body, snapshot=ai_bridge.snapshot(setup[0])[0]))


@pytest.mark.asyncio
@pytest.mark.parametrize("short", [False, True])
async def test_direct_rule_to_telegram_once_without_ai(setup, direct_body, short):
    row = CANDLE
    if short:
        direct_body.update(direction="bearish", entry_low="99", entry_high="101",
                           rule=dict(kind="breakdown", level="101"), invalidation="109",
                           direct_stop="110", targets=["94", "90", "84"])
        row = [OPEN, "102", "103", "98", "100", "500"]
    path, clock, spec = args = register_direct(setup, direct_body)
    assert pending.submit(path, spec)["state"] == "PENDING"
    with pytest.raises(ValueError, match="immutable"):
        pending.submit(path, dict(spec, targets=["91", "88", "80"] if short else ["112", "119", "125"]))
    errors, ctx = await detect(args, row)
    assert not errors and ctx["state"] == "RULE_CONFIRMED"
    assert ctx["notification"]["state"] == "queued" and ctx["signal_id"] is None
    assert revalidation.list_setups(path, "RULE_CONFIRMED")["setups"][0]["id"] == spec["request_id"]
    assert not revalidation.list_setups(path, "AWAITING_AI_REVALIDATION")["setups"]
    assert not revalidation.list_setups(path)["setups"]
    with pytest.raises(ValueError, match="cannot be resolved"):
        revalidation.resolve(path, spec["request_id"], {
            "decision": "CONTINUE", "event_id": ctx["confirmation"]["id"], "reason": "Not an AI plan"})
    calls = []
    def deliver(message):
        calls.append(message)
        return "sent", 0, 730
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda _: pending_delivery.dispatch(path, deliver), range(2)))
    assert await pending.monitor(path, Exchange(clock, row)) == 0
    pending_delivery.dispatch(path, deliver)
    assert len(calls) == 1
    alert = calls[0]
    assert ("SHORT" if short else "LONG") in alert
    assert "BTC/USDT" in alert and "4H + 15M" in alert
    assert "AI REVALIDATION REQUIRED" not in alert and "ChatGPT" not in alert
    assert "Approved" not in alert and "Research only" in alert and "No AI recheck" in alert
    assert f"SL: {spec['direct_stop']}" in alert and f"reference): {row[4]}" in alert
    for i, value in enumerate(spec["targets"], 1):
        assert f"TP{i}: {value}" in alert
    assert revalidation.context(path, spec["request_id"])["notification"] == {
        "state": "sent", "attempts": 1, "message_id": 730}
    assert count(path, "runtime.db", "signals") == 0
    assert count(path, "ai-review.db", "reviews") == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("candle,state", [
    ([OPEN, "104", "107", "99", "105", "501"], "MONITORING"),  # touch only
    ([OPEN, "104", "110", "99", "109", "501"], "MONITORING"),  # close outside
    ([OPEN, "104", "109", "99", "106", "499"], "MONITORING"),  # no volume
    ([OPEN, "104", "108", "95", "106", "501"], "INVALIDATED"),
    ([OPEN, "104", "111", "99", "106", "501"], "INVALIDATED"),
])
async def test_direct_monitor_rejects_unsafe_triggers(setup, direct_body, candle, state):
    direct_body["rule"]["min_volume"] = "500"
    path, _, spec = args = register_direct(setup, direct_body)
    _, ctx = await detect(args, candle)
    assert ctx["state"] == state
    assert ctx["notification"] is None
    pending_delivery.dispatch(path, lambda _: pytest.fail("unexpected Telegram"))


@pytest.mark.asyncio
async def test_direct_catchup_is_not_a_new_confirmation(setup, direct_body):
    path, clock, spec = register_direct(setup, direct_body)
    clock[0] = OPEN + 1850
    first = [CLOSE_4H, "100", "104", "99", "102", "450"]
    last = [OPEN + 900, "106", "108", "100", "107", "500"]
    assert await pending.monitor(path, Exchange(clock, CANDLE, last)) == 1
    assert await pending.monitor(path, Exchange(clock, first, CANDLE, last)) == 0
    ctx = revalidation.context(path, spec["request_id"])
    assert ctx["state"] == "MONITORING" and ctx["notification"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["expired", "late", "bad_tick", "4h_gap", "ineligible", "missing_snapshot"])
async def test_direct_rechecks_evidence_before_sending(setup, direct_body, case):
    if case == "expired":
        direct_body["expires"] = OPEN + 970
    path, clock, spec = args = register_direct(setup, direct_body)
    _, ctx = await detect(args, CANDLE)
    assert ctx["notification"]["state"] == "queued"
    report = path / "summary.json"
    original = report.read_text()
    snapshot = json.loads(original)
    if case == "expired":
        clock[0] = spec["expires"]
    elif case == "late":
        clock[0] = OPEN + 1800  # already another close, even before publication
    elif case == "bad_tick":
        snapshot["contract_risk"][SYMBOL]["priceUnit"] = "2"
    elif case == "ineligible":
        snapshot["ai_eligible"] = []
    elif case == "4h_gap":
        snapshot["dashboard_candles"][SYMBOL].pop(-2)
    report.write_text(json.dumps(snapshot))
    if case == "missing_snapshot":
        report.unlink()
    pending_delivery.dispatch(path, lambda _: pytest.fail("invalid send"))
    current = revalidation.context(path, spec["request_id"])
    if case in ("expired", "late"):
        assert current["notification"]["state"] == "obsolete"
    else:
        assert current["notification"]["attempts"] == 0
        report.write_text(original)
        pending_delivery.dispatch(path, lambda _: ("sent", 0, 4))
        assert revalidation.context(path, spec["request_id"])["notification"]["message_id"] == 4


@pytest.mark.asyncio
async def test_direct_does_not_replay_unknown_or_late_retry(setup, direct_body):
    path, clock, spec = args = register_direct(setup, direct_body)
    await detect(args, CANDLE)
    pending_delivery.dispatch(path, lambda _: ("retry_pending", 60, None))
    clock[0] += 61
    pending_delivery.dispatch(path, lambda _: ("delivery_unknown", 0, None))
    pending_delivery.dispatch(path, lambda _: pytest.fail("unknown send replayed"))
    status = revalidation.context(path, spec["request_id"])["notification"]
    assert status["attempts"] == 2 and status["state"] == "delivery_unknown"


def test_direct_mcp_schema_and_forwarding(setup, direct_body, monkeypatch):
    monkeypatch.setattr(mcp_server, "require_review_permission", lambda: None)
    monkeypatch.setattr(mcp_server, "bridge", lambda route, body: (route, body))
    assert mcp_server.submit_pending_setup(**direct_body) == ("/v1/pending", direct_body)
    assert revalidation.list_setups(setup[0])["direct_telegram"]["stop_field"] == "direct_stop"


@pytest.mark.asyncio
async def test_targets_alone_do_not_silently_authorize_rule_alert(setup, direct_body):
    direct_body.pop("direct_stop")
    path, clock, spec = args = register_direct(setup, direct_body)
    assert pending.submit(path, dict(spec, direct_stop=None))["state"] == "PENDING"
    _, ctx = await detect(args, CANDLE)
    assert ctx["state"] == "AWAITING_AI_REVALIDATION"
    captured = []
    pending_delivery.dispatch(path, lambda m: (captured.append(m) or "sent", 0, 12))
    assert "AI REVALIDATION REQUIRED" in captured[0]


@pytest.mark.asyncio
async def test_direct_only_after_new_4h_publication_and_never_after_next_close(setup, direct_body):
    direct_body["expires"] += 14400
    path, clock, spec = register_direct(setup, direct_body)
    clock[0] = CLOSE_4H + 14455
    # Final 15M interval of the next 4H period. The scan is not published yet.
    candles = [[CLOSE_4H + n * 900, "100", "104", "99", "102", "450"] for n in range(15)]
    candles.append([CLOSE_4H + 13500, *CANDLE[1:]])
    assert not await pending.monitor(path, Exchange(clock, *candles))
    for _ in range(2):
        pending_delivery.dispatch(path, lambda _: pytest.fail("stale 4H release"))
    ctx = revalidation.context(path, spec["request_id"])
    assert ctx["notification"]["attempts"] == 0
    assert sum("DIRECT_EVIDENCE" in (event["detail"] or "") for event in ctx["history"]) == 1
    clock[0] += 60
    report = path / "summary.json"
    snapshot = json.loads(report.read_text())
    snapshot["as_of"] = iso(clock[0])
    snapshot["dashboard_candles"][SYMBOL].append([iso(CLOSE_4H), "104", "108", "99", "106"])
    report.write_text(json.dumps(snapshot))
    pending_delivery.dispatch(path, lambda _: ("retry_pending", 1200, None))
    assert revalidation.context(path, spec["request_id"])["notification"]["attempts"] == 1
    clock[0] += 1201
    pending_delivery.dispatch(path, lambda _: pytest.fail("rate-limit delay crossed next 15M close"))
    assert revalidation.context(path, spec["request_id"])["notification"]["state"] == "obsolete"


@pytest.mark.asyncio
async def test_direct_target_before_trigger_is_not_reusable(setup, direct_body):
    path, clock, spec = register_direct(setup, direct_body)
    clock[0] = OPEN + 1850
    rows = [[CLOSE_4H, "100", "104", "99", "102", "450"],
            [OPEN, "102", "111", "100", "103", "500"],
            [OPEN + 900, *CANDLE[1:]]]
    assert not await pending.monitor(path, Exchange(clock, *rows))
    ctx = revalidation.context(path, spec["request_id"])
    assert ctx["state"] == "INVALIDATED" and ctx["notification"] is None


def test_direct_rule_must_be_possible_in_zone(setup, direct_body):
    with pytest.raises(ValueError, match="entry zone"):
        register_direct(setup, dict(direct_body, rule={"kind": "breakout", "level": "107"}))


@pytest.mark.asyncio
async def test_direct_telegram_transport_local_only(setup, direct_body, monkeypatch):
    path, _, spec = args = register_direct(setup, direct_body)
    await detect(args, CANDLE)
    sent = []
    def fake_request(request, timeout):
        sent.append(json.loads(request.data))
        return BytesIO(b'{"ok":true,"result":{"message_id":628}}')
    monkeypatch.setattr(pending_delivery, "urlopen", fake_request)
    monkeypatch.setenv("MEXC_TELEGRAM_BOT_TOKEN", "unused-fake")
    monkeypatch.setenv("MEXC_TELEGRAM_CHAT_ID", "offline-only")
    pending_delivery.dispatch(path)
    assert len(sent) == 1 and sent[0]["chat_id"] == "offline-only"
    assert spec["request_id"] in sent[0]["text"] and "TP3:" in sent[0]["text"]
    assert revalidation.context(path, spec["request_id"])["notification"]["message_id"] == 628
