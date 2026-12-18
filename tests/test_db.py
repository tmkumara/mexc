import pandas as pd

from app import db


def _df(times, base=1.0):
    return pd.DataFrame(
        {"open": base, "high": base + 1, "low": base - 1, "close": base, "volume": 10.0},
        index=pd.Index(times, name="open_time"),
    )


def test_schema_tables(conn):
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for t in ["symbols", "candles", "rsi_snapshots", "watchlist", "patterns", "signals",
              "signal_events", "market_snapshots", "news", "meta"]:
        assert t in names


def test_init_is_idempotent(conn):
    db.init_db(conn)
    assert conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] == str(db.SCHEMA_VERSION)


def test_candles_upsert_load_prune(conn):
    db.save_candles(conn, "BTC_USDT", "4h", _df([1, 2, 3]))
    db.save_candles(conn, "BTC_USDT", "4h", _df([3, 4], base=5.0))  # 3 is overwritten
    df = db.load_candles(conn, "BTC_USDT", "4h")
    assert list(df.index) == [1, 2, 3, 4]
    assert df.loc[3, "close"] == 5.0
    assert db.last_candle_time(conn, "BTC_USDT", "4h") == 4
    db.prune_candles(conn, "4h", keep=2)
    assert list(db.load_candles(conn, "BTC_USDT", "4h").index) == [3, 4]
    assert db.last_candle_time(conn, "ETH_USDT", "4h") is None


def test_symbols_active_and_delisted(conn):
    db.upsert_symbols(conn, [
        db.SymbolInfo("BTC_USDT", "BTC", "USDT", 2e9, 97000, True),
        db.SymbolInfo("SOL_USDT", "SOL", "USDT", 3e8, 200, True),
        db.SymbolInfo("TINY_USDT", "TINY", "USDT", 1e3, 0.1, False),
    ])
    assert db.active_symbols(conn) == ["BTC_USDT", "SOL_USDT"]
    db.mark_missing_inactive(conn, ["BTC_USDT", "TINY_USDT"])
    assert db.active_symbols(conn) == ["BTC_USDT"]
