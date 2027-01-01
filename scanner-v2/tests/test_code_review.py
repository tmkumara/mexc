"""Offline end-to-end code-first review. Real pattern detector and SQLite, fake Telegram."""
from contextlib import closing
from datetime import datetime
from io import BytesIO
import json
import sqlite3
from types import SimpleNamespace

import pytest

from mexc_scanner import ai_bridge as bridge, ai_first, code_review as cr, pattern_paper
from mexc_scanner import pending_delivery, pending_revalidation, pending_setups
from test_pattern_first import fixture, S


@pytest.fixture
def run(tmp_path, monkeypatch):
    s = fixture()
    now = [datetime.fromisoformat(s["as_of"]).timestamp()]
    monkeypatch.setattr(bridge.time, "time", lambda: now[0])
    monkeypatch.setenv("MEXC_TELEGRAM_CHAT_ID", "-555")
    monkeypatch.setenv("MEXC_TELEGRAM_BOT_TOKEN", "dummy")
    chat = dict(id=-555, type="group", title="Test alerts")
    sent = []

    def telegram(req, timeout):
        body = json.loads(req.data)
        assert body["chat_id"] == "-555"
        if req.full_url.endswith("/getChat"):
            result = chat
        else:
            assert req.full_url.endswith("/sendMessage")
            sent.append(body["text"])
            result = dict(message_id=15, chat=chat)
        return BytesIO(json.dumps(dict(ok=True, result=result)).encode())

    monkeypatch.setattr(bridge, "urlopen", telegram)
    with closing(sqlite3.connect(tmp_path/"runtime.db")) as db:
        db.execute("CREATE TABLE signals(id TEXT PRIMARY KEY, payload TEXT, outcome TEXT)")
    cr.enable(tmp_path, "Test alerts")
    cr.publish(tmp_path, s)
    (tmp_path/"summary.json").write_text(bridge.canonical(s))
    digest, view = bridge.snapshot(tmp_path)
    c, = bridge.compact_candidates(view)["new_signals"]
    body = dict(snapshot=digest, signal_id=c["id"], decision="APPROVE", reason="Evidence reviewed.")
    return SimpleNamespace(d=tmp_path, data=s, c=c, body=body, now=now, chat=chat, sent=sent)


def ledger(run):
    with closing(sqlite3.connect(run.d/"runtime.db")) as db:
        return [json.loads(p) for p, in db.execute("SELECT payload FROM signals")]


def test_plan_is_not_an_approval(run):
    assert run.data["signal_flow"] == cr.FLOW and run.c["trade_eligible"] is False
    assert run.c["entry"] == "100.0"
    assert bridge.signal_delivery(run.d, run.c["id"]) is None
    bridge.dispatch(run.d)
    assert not ledger(run) and not run.sent


@pytest.mark.parametrize("short", [True,False])
def test_real_levels_immutable_idempotent_and_confirmed(run, short):
    s = fixture(short)
    cr.publish(run.d, s)
    (run.d/"summary.json").write_text(bridge.canonical(s))
    digest, loaded = bridge.snapshot(run.d)
    c, = loaded["new_signals"]
    body = dict(run.body, snapshot=digest, signal_id=c["id"])
    assert bridge.review(run.d, dict(body, decision="WATCH")) == "watching"
    bridge.dispatch(run.d)
    assert not ledger(run) and not run.sent
    assert bridge.review(run.d, body) == "queued"
    assert bridge.review(run.d, body) == "queued"
    with pytest.raises(ValueError, match="immutable"):
        bridge.review(run.d, dict(body, decision="REJECT"))
    plan, = ledger(run)
    assert plan["targets"] == c["targets"] and plan["review"]["status"] == "AI_APPROVED"
    bridge.dispatch(run.d)
    bridge.dispatch(run.d)
    message, = run.sent
    assert ("SHORT" if short else "LONG") in message and "AI reviewed" in message
    assert all(x in message for x in (c["entry"], c["stop"], *c["targets"]))
    assert bridge.signal_delivery(run.d, c["id"])["state"] == "sent"
    assert bridge.review(run.d, body) == "sent"


def test_reject_is_final_and_silent(run):
    assert bridge.review(run.d, dict(run.body,decision="REJECT")) == "invalidated"
    with pytest.raises(ValueError, match="immutable"):
        bridge.review(run.d, run.body)
    bridge.dispatch(run.d)
    assert not ledger(run) and not run.sent


@pytest.mark.parametrize("case", ["stop","targets","reason","decision","id","digest","stale","missing","renamed"])
def test_cannot_author_or_change_candidate(run, case):
    body = run.body.copy()
    if case in ("stop","targets"): body[case] = "1"
    if case == "reason": body["reason"] = " "
    if case == "decision": body["decision"] = "OK"
    if case == "digest": body["snapshot"] = "0"*64
    if case == "id": body["signal_id"] = "0"*64
    if case == "stale": run.now[0] += 901
    if case in ("missing","renamed"):
        if case == "missing": run.data.pop("signal_flow")
        else: run.data["new_signals"][0]["entry"] = "99.9"
        (run.d/"summary.json").write_text(bridge.canonical(run.data))
        body["snapshot"] = bridge.snapshot(run.d)[0]
    with pytest.raises(ValueError):
        bridge.review(run.d, body)
    assert not ledger(run) and not run.sent


@pytest.mark.parametrize("case", ["stale","changed","public","wrong_id","not_approved","legacy","missing_marker"])
def test_delivery_rechecks_outbox_and_group(run, case, monkeypatch):
    bridge.review(run.d, run.body)
    if case == "stale": run.now[0] += 901
    if case == "changed": (run.d/"summary.json").write_text(bridge.canonical(run.data)+" ")
    if case == "public": run.chat["username"] = "public"
    if case == "wrong_id": monkeypatch.setenv("MEXC_TELEGRAM_CHAT_ID", "-333")
    if case == "missing_marker": (run.d/cr.MARKER).unlink()
    with closing(bridge.connect(run.d)) as db, db:
        if case == "not_approved": db.execute("UPDATE reviews SET decision='WATCH'")
        if case == "legacy":
            c = dict(run.c,source="chatgpt_ai")
            db.execute("UPDATE reviews SET payload=?",(bridge.canonical(dict(candidate=c)),))
    if case in ("public","wrong_id","missing_marker"):
        with pytest.raises(ValueError):
            bridge.dispatch(run.d)
    else:
        bridge.dispatch(run.d)
    assert not run.sent


@pytest.mark.parametrize("bad", [{"type":"channel"}, {"username":"public"},
                                 {"title":"other"}, {"type":"private"}, {"id":-77}])
def test_group_identity_required(run, bad):
    (run.d/cr.MARKER).unlink()
    run.chat.update(bad)
    with pytest.raises(ValueError):
        cr.enable(run.d, "Test alerts")
    assert not cr.enabled(run.d) and not run.sent


def test_cutover_and_bypass_guards(run):
    with pytest.raises(ValueError): pattern_paper.enable(run.d)
    with pytest.raises(ValueError): ai_first.submit(run.d,{})
    with pytest.raises(ValueError): pending_setups.submit(run.d,{})
    with pytest.raises(ValueError): pending_revalidation.resolve(run.d,"x",{})
    pending_delivery.dispatch(run.d, lambda _: pytest.fail("direct delivery"))
    bridge.review(run.d, run.body)
    (run.d/cr.MARKER).unlink()
    with pytest.raises(ValueError, match="outstanding"): cr.enable(run.d, "Test alerts")
    assert not cr.enabled(run.d) and not run.sent


def test_no_weakening_for_empty_result(run):
    s = fixture()
    s["coverage"]["errors"][S] = "missing"
    cr.publish(run.d, s)
    assert s["new_signals"] == []
    s = fixture()
    s["contract_risk"][S].pop("priceUnit")
    cr.publish(run.d,s)
    assert not s["new_signals"]


def test_authenticated_bridge_accepts_reviews_not_old_writers(run, monkeypatch):
    from http.server import ThreadingHTTPServer
    from threading import Thread
    import httpx
    monkeypatch.setenv("MEXC_AI_READ_TOKEN", "read-only")
    write = {"Authorization": "Bearer writer"}
    read = {"Authorization": "Bearer read-only"}
    with ThreadingHTTPServer(("127.0.0.1", 0), bridge.handler(run.d, "writer")) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}"
            with httpx.Client(base_url=url, trust_env=False) as client:
                q = client.get("/v1/candidates/compact", headers=read).json()
                assert q["snapshot"] == run.body["snapshot"]
                assert q["summary"]["new_signals"] == [run.c]
                for path in ("/v1/ai-signals","/v1/pending","/v1/pending/id"):
                    res = client.post(path, headers=write,json=run.body)
                    assert res.status_code == 409 and res.json()["code"] == "REVIEW_ONLY"
                assert client.post("/v1/reviews", headers=read, json=run.body).status_code == 401
                res = client.post("/v1/reviews", headers=write,json=run.body)
                assert res.status_code == 200 and res.json()["state"] == "queued"
        finally:
            server.shutdown()
            thread.join()
    assert len(ledger(run)) == 1 and not run.sent


def test_no_delivery_on_unconfirmed_transport(run,monkeypatch):
    bridge.review(run.d, run.body)
    transport = bridge.urlopen

    def unconfirmed(req, timeout):
        if req.full_url.endswith("/sendMessage"):
            run.sent.append("attempt")
            return BytesIO(b'{"ok":true,"result":{"message_id":12,"chat":{"id":-99}}}')
        return transport(req, timeout)

    monkeypatch.setattr(bridge, "urlopen", unconfirmed)
    bridge.dispatch(run.d)
    bridge.dispatch(run.d)
    assert bridge.signal_delivery(run.d, run.c["id"])["state"] == "delivery_unknown"
    assert run.sent == ["attempt"]


def test_review_id_cannot_be_reused_for_changed_plan_after_watch(run):
    bridge.review(run.d, dict(run.body,decision="WATCH"))
    changed = fixture(True)
    cr.publish(run.d, changed)
    (run.d/"summary.json").write_text(bridge.canonical(changed))
    with pytest.raises(ValueError,match="immutable"):
        bridge.review(run.d, dict(run.body,snapshot=bridge.snapshot(run.d)[0]))
    assert not ledger(run) and not run.sent


def test_invalid_marker_and_both_modes_fail_closed(run):
    bridge.review(run.d, run.body)
    flag = run.d/cr.MARKER
    original = flag.read_bytes()
    flag.write_text("broken")
    with pytest.raises(ValueError): bridge.dispatch(run.d)
    with pytest.raises(ValueError): ai_first.submit(run.d,{})
    flag.write_bytes(original)
    (run.d/pattern_paper.MARKER).touch()
    with pytest.raises(ValueError): bridge.dispatch(run.d)
    assert not run.sent


@pytest.mark.asyncio
async def test_old_monitor_is_not_a_publisher(run):
    assert await pending_setups.run(run.d) == 0
    assert not run.sent and not ledger(run)


def test_missing_marker_forbids_snapshot_approval(run):
    (run.d/cr.MARKER).unlink()
    with pytest.raises(ValueError): bridge.review(run.d, run.body)
    assert not ledger(run)


def test_empty_reason_cannot_approve(run):
    with pytest.raises(ValueError):
        bridge.review(run.d, dict(run.body, reason="   "))
    assert not ledger(run)


def test_no_candidates_reports_blockers(run):
    s = fixture()
    s["coverage"]["errors"][S] = "data unavailable"
    cr.publish(run.d,s)
    compact = bridge.compact_candidates(s)
    assert not compact["new_signals"]
    assert compact["screen_summary"]["global_blockers"]


def test_new_candle_same_snapshot_expires(run):
    # Keep age fresh relative to the snapshot while changing the current expected bar.
    from datetime import timedelta
    import mexc_scanner.code_review as flow
    original = flow.expected_open
    from unittest.mock import patch
    with patch.object(flow, "expected_open", side_effect=lambda now, d: original(now,d)+timedelta(hours=4)):
        with pytest.raises(ValueError,match="candle"):
            bridge.review(run.d, run.body)
    assert not ledger(run) and not run.sent
