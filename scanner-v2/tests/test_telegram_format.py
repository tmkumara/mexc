import copy
from contextlib import closing
import json
from io import BytesIO

import pytest

from mexc_scanner import ai_bridge
from mexc_scanner.telegram_format import format_signal


@pytest.fixture
def plan():
    return dict(id="a" * 64, symbol="BTC_USDT", direction="bullish",
                signal_time="2026-12-20T20:00:00+00:00", entry="100", stop="95",
                targets=["105", "110", "120"], reason="Research <test>")


def test_compact_long_preserves_plan(plan):
    before = copy.deepcopy(plan)
    message = format_signal(plan)
    assert message.splitlines() == [
        "🟢 LONG | BTC/USDT | 4H", "Close: 21 Dec 2026 01:30 LK", "",
        "Entry: 100 USDT", "SL: 95 (5.00%)", "",
        "TP1: 105 | 1.00R", "TP2: 110 | 2.00R", "TP3: 120 | 4.00R", "",
        "Check full plan for entry rules & expiry.",
        "⚠ Research only · No auto-orders", "Liq. unverified · #aaaaaaaaaa",
    ]
    assert plan == before
    assert plan["id"] not in message and plan["reason"] not in message


def test_compact_short_keeps_entry_rules_not_analysis(plan):
    plan.update(symbol="AAVE_USDT", direction="bearish", entry="92.84", stop="94.07",
                targets=["91.25", "90.75", "90.14"],
                signal_time="2026-12-28T16:00:00+00:00",
                reason="4H RSI 42.06. Model a limit on a return to 92.84, not a market entry. "
                       "Unfilled if not revisited; cancel on reclaim or if 90.64 breaks before entry, expire at next 4H close. "
                       "Additional analysis. " + "x" * 1300)
    message = format_signal(plan)
    for value in ("🔴 SHORT | AAVE/USDT | 4H", "Close: 28 Dec 2026 21:30 LK",
                  "Entry: 92.84 USDT", "SL: 94.07 (1.32%)", "TP1: 91.25 | 1.29R",
                  "TP2: 90.75 | 1.70R", "TP3: 90.14 | 2.20R",
                  "limit on a return to 92.84, not a market entry.",
                  "Unfilled if not revisited; cancel on reclaim or if 90.64 breaks before entry, expire at next 4H close."):
        assert value in message
    assert "RSI" not in message and "Additional analysis" not in message
    assert len(message) < 430


def test_pending_approval_and_small_ticks(plan):
    plan.update(setup_id="pending", entry="1.00E-7", stop="9E-8",
                targets=["1.1E-7", "1.2E-7", "1.3E-7"],
                reason="Conditions: Retest only.\nRisk assessment: sample")
    message = format_signal(plan)
    assert "4H + 15M\nApproved: 21 Dec 2026 01:30 LK" in message
    assert "Close:" not in message
    assert "Entry: 0.000000100 USDT" in message
    assert "TP3: 0.00000013 | 3.00R" in message
    assert "Retest only." in message and "Risk assessment" not in message


def test_long_conditions_are_not_cut_in_half(plan):
    plan["reason"] = "Cancel if " + "x" * 250 + " unless confirmed."
    message = format_signal(plan)
    assert "Check full plan" in message and "Cancel if" not in message


def test_timezone_required(plan):
    with pytest.raises(ValueError, match="timezone"):
        format_signal(dict(plan, signal_time="2026-12-20T20:00:00"))


def test_telegram_utf16_size_guard(plan):
    with pytest.raises(ValueError, match="too long"):
        format_signal(dict(plan, symbol="🟢" * 2050))


def test_dispatch_sends_compact_text_but_keeps_full_ledger(tmp_path, monkeypatch, plan):
    plan.update(source="chatgpt_ai", reason="Internal rationale. Limit only.")
    raw = ai_bridge.canonical({"candidate": plan, "reason": plan["reason"]})
    with closing(ai_bridge.connect(tmp_path)) as db, db:
        db.execute("INSERT INTO reviews VALUES(?,?,?,?,?,?)",
                   (plan["id"], "snapshot", raw, "APPROVE", "queued", ai_bridge.time.time()))
    monkeypatch.setenv("MEXC_TELEGRAM_BOT_TOKEN", "fake-token")
    monkeypatch.setenv("MEXC_TELEGRAM_CHAT_ID", "123")
    sent = []

    def send(request, timeout):
        sent.append(json.loads(request.data)["text"])
        return BytesIO(b'{"ok":true,"result":{"message_id":321}}')

    monkeypatch.setattr(ai_bridge, "urlopen", send)
    ai_bridge.dispatch(tmp_path)
    ai_bridge.dispatch(tmp_path)
    assert sent == [format_signal(plan)]
    assert "Internal rationale" not in sent[0] and "Limit only." in sent[0]
    with closing(ai_bridge.connect(tmp_path)) as db, db:
        assert db.execute("SELECT id,payload,state FROM reviews").fetchone() == (plan["id"], raw, "sent")
        assert db.execute("SELECT telegram_message_id FROM confirmed_delivery").fetchone()[0] == 321
