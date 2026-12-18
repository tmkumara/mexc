from app import db
from app.patterns import engine, store
from tests.shapes import path
from tests.test_patterns import CASES


def test_save_reports_fresh_breakout_once(conn):
    df = path(CASES["double_bottom"])
    t_break = next(m.breakout_idx for m in engine.detect(df) if m.kind == "double_bottom")
    upto = df.iloc[:t_break + 1]

    # Before the breakout: stored as forming, nothing fresh.
    early = df.iloc[:t_break]
    assert store.save(conn, "X_USDT", "4h", early, engine.detect(early)) == []
    row = conn.execute("SELECT status FROM patterns WHERE kind='double_bottom'").fetchone()
    assert row["status"] == "forming"

    fresh = store.save(conn, "X_USDT", "4h", upto, engine.detect(upto))
    assert [f["kind"] for f in fresh] == ["double_bottom"]
    assert fresh[0]["side"] == "long" and fresh[0]["target"] > fresh[0]["breakout_close"]

    # Same data again: already broken out, not reported twice.
    assert store.save(conn, "X_USDT", "4h", upto, engine.detect(upto)) == []
    assert conn.execute("SELECT COUNT(*) FROM patterns WHERE kind='double_bottom'").fetchone()[0] == 1


def test_old_breakout_is_not_fresh(conn):
    df = path(CASES["double_bottom"])  # breakout happened many bars before the end
    assert store.save(conn, "X_USDT", "4h", df, engine.detect(df), fresh_bars=1) == []


def test_scan_reads_db(conn):
    df = path(CASES["head_shoulders"])
    db.save_candles(conn, "HS_USDT", "4h", df)
    store.scan(conn, ["HS_USDT", "NONE_USDT"], "4h")
    kinds = {r["kind"] for r in conn.execute("SELECT kind FROM patterns WHERE symbol='HS_USDT'")}
    assert "head_shoulders" in kinds
