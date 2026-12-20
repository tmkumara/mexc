import asyncio
from datetime import timedelta
from decimal import Decimal
from unittest.mock import AsyncMock
import pytest
from mexc_scanner.exchange.candles import parse_candles, fetch_candles, eligible_candles
from mexc_scanner.exchange.http_client import ExchangeResponseError

DATA = dict(time=[1797609600, 1797624000], open=[100, 101], high=[110, 111],
            low=[90, 91], close=[105, 106], vol=[0, 12])


def test_mapping():
    rows = parse_candles("BTC_USDT", DATA)
    assert len(rows) == 2 and rows[0].close == Decimal("105")
    assert rows[0].volume_contracts == 0


@pytest.mark.parametrize("data", [{}, DATA | {"vol": []}, DATA | {"time": [1797609600]*2},
    DATA | {"time": [1797624000, 1797609600]}, DATA | {"time": [1797609601, 1797624000]},
    DATA | {"high": [99, 111]}, DATA | {"vol": [-1, 12]}, DATA | {"close": ["NaN", 106]}])
def test_invalid(data):
    with pytest.raises(ExchangeResponseError):
        parse_candles("BTC_USDT", data)


def test_eligibility():
    rows = parse_candles("BTC_USDT", DATA)
    assert eligible_candles(rows, rows[0].close_time) == ()
    assert eligible_candles(rows, rows[0].close_time + timedelta(seconds=30)) == rows[:1]


def test_fetch():
    client = AsyncMock()
    client.get.return_value = DATA
    assert len(asyncio.run(fetch_candles(client, "BTC_USDT"))) == 2
    client.get.assert_awaited_once_with("/api/v1/contract/kline/BTC_USDT", params={"interval": "Hour4"})


def test_invalid_symbol():
    with pytest.raises(ValueError):
        asyncio.run(fetch_candles(AsyncMock(), "../BTC"))
