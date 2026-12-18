import json

from app.config import Settings
from app.scanner import heatmap_job
from tests.test_rsi import H4, _store, _trend


def test_heatmap_job_4h_stores_watchlist_and_breadth(conn):
    _store(conn, "UP_USDT", _trend(150, 2.0))
    _store(conn, "DOWN_USDT", _trend(150, -2.0))
    _store(conn, "FLAT_USDT", _trend(150, 0.0))
    s = Settings(watchlist_expiry_candles=10**6)  # synthetic timestamps are near epoch 0
    out = heatmap_job.run(conn, ["UP_USDT", "DOWN_USDT", "FLAT_USDT"], ("4h",), s)

    assert {(w["symbol"], w["side_hint"]) for w in out["watchlist"]} == {
        ("UP_USDT", "short"), ("DOWN_USDT", "long")}
    row = conn.execute("SELECT * FROM market_snapshots").fetchone()
    assert row["at"] == 149 * H4
    assert row["breadth_4h"] == out["4h"]["above_50"]
    assert json.loads(row["data_json"])["4h"]["coins"] == 3


def test_heatmap_job_1h_only_skips_watchlist(conn):
    out = heatmap_job.run(conn, ["X_USDT"], ("1h",), Settings())
    assert "watchlist" not in out
    assert conn.execute("SELECT COUNT(*) FROM market_snapshots").fetchone()[0] == 0
