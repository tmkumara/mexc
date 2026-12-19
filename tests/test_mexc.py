import asyncio
import time

from app.exchanges.mexc import RateLimiter, parse_klines
from tests.fakes import H4, FakeMexc, kline_payload


def test_parse_klines_drops_forming_candle():
    start = 1_700_000_000 - (1_700_000_000 % H4)
    data = kline_payload(start, 5)
    now = start + 4 * H4 + 60  # 5th candle opened 60 s ago: still forming
    df = parse_klines(data, "4h", now=now)
    assert list(df.index) == [start + i * H4 for i in range(4)]
    assert df["close"].iloc[-1] == 103.0
    assert df["volume"].iloc[0] == 1000.0


def test_parse_klines_empty():
    assert parse_klines({}, "4h").empty
    assert parse_klines(None, "4h").empty


async def test_usdt_perpetuals_filters():
    fake = FakeMexc({"/contract/detail": [
        {"symbol": "BTC_USDT", "baseCoin": "BTC", "quoteCoin": "USDT", "settleCoin": "USDT", "state": 0, "futureType": 1},
        {"symbol": "OLD_USDT", "baseCoin": "OLD", "quoteCoin": "USDT", "settleCoin": "USDT", "state": 3, "futureType": 1},
        {"symbol": "BTC_USD", "baseCoin": "BTC", "quoteCoin": "USD", "settleCoin": "BTC", "state": 0, "futureType": 1},
        {"symbol": "BTC_USDT_Q", "baseCoin": "BTC", "quoteCoin": "USDT", "settleCoin": "USDT", "state": 0, "futureType": 2},
    ]})
    got = await fake.usdt_perpetuals()
    assert [c.symbol for c in got] == ["BTC_USDT"]


async def test_tickers_skip_bad_rows():
    fake = FakeMexc({"/contract/ticker": [
        {"symbol": "BTC_USDT", "lastPrice": 97000, "amount24": 1.5e9},
        {"symbol": "BAD_USDT", "lastPrice": "x"},
    ]})
    t = await fake.tickers()
    assert list(t) == ["BTC_USDT"]
    assert t["BTC_USDT"].turnover_24h == 1.5e9


async def test_rate_limiter_spaces_calls():
    rl = RateLimiter(per_second=20)  # 50 ms apart
    t0 = time.monotonic()
    await asyncio.gather(*(rl.wait() for _ in range(5)))
    assert time.monotonic() - t0 >= 0.19
