from app import db
from app.collectors.candles import collect_candles, refresh_universe
from app.config import Settings
from tests.fakes import H4, FakeMexc, kline_payload

NOW = 1_700_006_400 + 60  # 1 minute after a 4h close
LAST_OPEN = NOW - 60 - H4  # open time of the last closed candle


def _contracts(*syms):
    return [{"symbol": s, "baseCoin": s.split("_")[0], "quoteCoin": "USDT",
             "settleCoin": "USDT", "state": 0, "futureType": 1} for s in syms]


async def test_refresh_universe_turnover_floor(conn):
    fake = FakeMexc({
        "/contract/detail": _contracts("BTC_USDT", "SOL_USDT", "TINY_USDT"),
        "/contract/ticker": [
            {"symbol": "BTC_USDT", "lastPrice": 1, "amount24": 1},  # low, but core symbol
            {"symbol": "SOL_USDT", "lastPrice": 1, "amount24": 9e6},
            {"symbol": "TINY_USDT", "lastPrice": 1, "amount24": 1e5},
        ],
    })
    active = await refresh_universe(fake, conn, Settings(min_turnover_24h_usdt=5e6))
    assert active == ["SOL_USDT", "BTC_USDT"]


async def test_refresh_universe_skips_tradfi(conn):
    detail = _contracts("SOL_USDT", "AMDSTOCK_USDT", "XAU_USDT")
    detail[1]["conceptPlate"] = ["mc-trade-zone-Stock", "mc-trade-zone-tradfi"]
    detail[2]["conceptPlate"] = ["mc-trade-zone-metals", "mc-trade-zone-tradfi"]
    tick = [{"symbol": s, "lastPrice": 1, "amount24": 9e6} for s in ("SOL_USDT", "AMDSTOCK_USDT", "XAU_USDT")]
    fake = FakeMexc({"/contract/detail": detail, "/contract/ticker": tick})
    assert await refresh_universe(fake, conn, Settings(min_turnover_24h_usdt=5e6)) == ["SOL_USDT"]
    fake = FakeMexc({"/contract/detail": detail, "/contract/ticker": tick})
    got = await refresh_universe(fake, conn, Settings(min_turnover_24h_usdt=5e6, crypto_only=False))
    assert set(got) == {"SOL_USDT", "AMDSTOCK_USDT", "XAU_USDT"}


async def test_collect_backfill_then_incremental(conn):
    def kl(params):
        start = params["start"]
        first = start - start % H4
        n = (params["end"] - first) // H4 + 1  # includes the forming candle
        return kline_payload(first, n)

    fake = FakeMexc({"/contract/kline/BTC_USDT": kl, "/contract/kline/ETH_USDT": kl},
                    fail_paths={"/contract/kline/ETH_USDT"})
    res = await collect_candles(fake, conn, ["BTC_USDT", "ETH_USDT"], "4h", history=10, now=NOW)
    assert res.failed == ["ETH_USDT"]
    df = db.load_candles(conn, "BTC_USDT", "4h", limit=100)
    assert len(df) == 10
    assert df.index[-1] == LAST_OPEN

    # Next cycle starts from the last stored candle, not a full backfill.
    fake.calls.clear()
    await collect_candles(fake, conn, ["BTC_USDT"], "4h", history=10, now=NOW + H4)
    assert fake.calls[0][1]["start"] == LAST_OPEN
    df = db.load_candles(conn, "BTC_USDT", "4h", limit=100)
    assert len(df) == 10 and df.index[-1] == LAST_OPEN + H4
