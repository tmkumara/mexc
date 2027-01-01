"""One code-authored 4H research plan per symbol/close. Never submit orders."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import time

from . import ai_bridge as bridge, pattern_first
from .validation_evidence import BAR, expected_open

FLOW = "pattern-code-ai-v1"
MARKER = "code-review-only"


def enabled(directory):
    try:
        (directory / MARKER).lstat()
    except FileNotFoundError:
        return False
    return True  # malformed markers must still block other writers


def binding(directory):
    from . import pattern_paper
    flag = directory / MARKER
    if pattern_paper.enabled(directory) or flag.is_symlink() or not flag.is_file():
        raise ValueError("invalid signal mode")
    lines = flag.read_text().splitlines()
    if len(lines) != 3 or not lines[-1].strip() or lines[0] != FLOW or not re.fullmatch(r"-[1-9][0-9]{0,18}", lines[1]):
        raise ValueError("invalid review destination")
    return lines[1], lines[2]


def verify_group(title):
    """Read-only Telegram identity check. Never log tokens or the request URL."""
    chat = os.environ.get("MEXC_TELEGRAM_CHAT_ID", "")
    token = os.environ.get("MEXC_TELEGRAM_BOT_TOKEN")
    if not title.strip() or title.splitlines() != [title] or len(title) > 128:
        raise ValueError("single-line Telegram group name required")
    if not re.fullmatch(r"-[1-9][0-9]{0,18}", chat) or not token:
        raise ValueError("configured Telegram group required")
    try:
        req = bridge.Request("https://api.telegram.org/bot" + token + "/getChat",
                             data=bridge.canonical({"chat_id": chat}).encode(),
                             headers={"Content-Type": "application/json"})
        with bridge.urlopen(req, timeout=8) as response:
            result = json.load(response)
        info = result["result"]
        if (result.get("ok") is True and info.get("id") == int(chat)
                and info.get("type") == "group" and info.get("title") == title
                and not info.get("username") and not info.get("active_usernames")):
            return chat
    except Exception:
        pass
    raise ValueError("cannot verify selected group")


def enable(directory, title):
    """Operator action with all scanner writers quiescent. No alerts or replay."""
    from . import pattern_paper
    if pattern_paper.enabled(directory):
        raise ValueError("private test mode active")
    chat = verify_group(title)
    if enabled(directory):
        if binding(directory) != (chat, title):
            raise ValueError("group changed")
        return
    pattern_paper.require_idle(directory)
    with (directory / MARKER).open("x") as flag:
        flag.write(FLOW + "\n" + chat + "\n" + title + "\n")


def proposals(snapshot, *, diagnostics=None):
    """Pure projection from the full scan, never from the truncated MCP shortlist."""
    report = pattern_first.screen(snapshot)
    if diagnostics is not None:
        for field in ("close", "unique_symbols", "matches", "watch_symbols", "review_symbols",
                      "global_blockers", "blockers"):
            diagnostics[field] = report[field]
    plans = {}
    for item in report["items"]:
        if not item["review_only"] or item["blockers"] or item["state"] != "CONFIRMED":
            continue
        symbol = item["symbol"]
        if symbol in plans:
            # The screen already rejects different directions or conflicting levels.
            plans[symbol]["patterns"].append(item["pattern"])
            continue
        h = item["hypothesis"]
        # Same immutable symbol/bar identity as the existing approved ledger.
        key = sha256(f"AI|{symbol}|{report['close']}".encode()).hexdigest()
        candidate = dict(id=key, source=FLOW, symbol=symbol, direction=item["direction"],
                         signal_time=report["close"], entry=h["reference"], stop=h["stop"],
                         targets=h["targets"], patterns=[item["pattern"]], rr=h["gross_r"],
                         stop_pct=h["risk_pct"], invalidation_pivot=h["invalidation_pivot"],
                         status="research_only", trade_eligible=False, liquidation_verified=False,
                         review={"status": "AI_REVIEW_PENDING"})
        bridge.notification_integrity(candidate)
        plans[symbol] = candidate
    return list(plans.values())


def publish(directory, summary):
    """Called before atomic snapshot replacement. No candidate is an approved signal."""
    if not enabled(directory):
        return
    binding(directory)
    summary["signal_flow"] = FLOW
    stats = {}
    summary["new_signals"] = proposals(summary, diagnostics=stats)
    summary["screen_summary"] = stats


def validate(directory, digest, candidate):
    """Rebuild the selected symbol against the pinned scan including both benchmarks."""
    binding(directory)
    current, scan = bridge.snapshot(directory)
    if current != digest or scan.get("signal_flow") != FLOW:
        raise ValueError("snapshot mismatch")
    if candidate.get("source") != FLOW or candidate not in scan["new_signals"]:
        raise ValueError("not a scanner plan")
    for group in ("ranked", "research_alerts"):
        scan[group] = [r for r in scan[group] if r.get("symbol") == candidate["symbol"]]
    if proposals(scan) != [candidate]:
        raise ValueError("plan no longer verified")
    now = datetime.fromtimestamp(time.time(), timezone.utc)
    close = expected_open(now, scan["publication_delay_seconds"]) + BAR
    if close.isoformat() != candidate["signal_time"]:
        raise ValueError("latest candle missing")
    # A changed file or an overlong computation may not spend a fresh approval.
    if bridge.snapshot(directory)[0] != digest:
        raise ValueError("snapshot changed")
    return now.isoformat()


def record(db, directory, digest, candidate, decision):
    approved = validate(directory, digest, candidate)
    if decision == "APPROVE":
        plan = dict(candidate, approved_at=approved, review={"status": "AI_APPROVED"})
        initial = dict(state="pending", targets_hit=0)
        db.execute("INSERT INTO runtime.signals VALUES(?,?,?)",
                   (candidate["id"], bridge.canonical(plan), bridge.canonical(initial)))


def deliverable(directory, key, candidate, digest, decision):
    if decision != "APPROVE" or not isinstance(candidate, dict) or key != candidate.get("id"):
        return False
    try:
        validate(directory, digest, candidate)
    except (OSError, *pattern_first.INPUT_ERRORS):
        return False
    return True


def format_alert(c):
    side = {"bullish": "LONG", "bearish": "SHORT"}[c["direction"]]
    targets = " | ".join(f"TP{i} {value}" for i, value in enumerate(c["targets"], 1))
    return (f"4H • {c['symbol']} {side} • AI reviewed\n"
            f"{', '.join(c['patterns'])} • {c['signal_time']}\n"
            f"Retest {c['entry']} | SL {c['stop']}\n{targets}\n"
            "Research only • No order or verified fill. Liquidation unverified.\n"
            f"ID {c['id']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--group-title", required=True)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--enable-group-review-only", action="store_true", required=True)
    args = parser.parse_args()
    enable(args.directory.resolve(strict=True), args.group_title)
    print("Code-first review gate enabled. Fresh scan and AI review required.")
