import asyncio
from decimal import Decimal
from unittest.mock import AsyncMock
import pytest
from mexc_scanner.exchange.tickers import parse_ticker, fetch_tickers
from mexc_scanner.exchange.http_client import ExchangeResponseError

ROW = dict(symbol="BTC_USDT", timestamp=1797613281391, lastPrice="45000.1",
           amount24="1000000", holdVol="12345", bid1="45000", ask1="45001")


def test_mapping():
    t = parse_ticker(ROW)
    assert t.last_price == Decimal("45000.1")
    assert t.open_interest_contracts == Decimal("12345")
    assert t.turnover_24h == Decimal("1000000")
    assert t.bid == Decimal("45000") and t.ask == Decimal("45001")


def test_missing_optional():
    t = parse_ticker({k: ROW[k] for k in ("symbol", "timestamp", "lastPrice")})
    assert t.open_interest_contracts is None and t.bid is None


@pytest.mark.parametrize("changes", [{"lastPrice": 0}, {"holdVol": -1}, {"timestamp": 0}, {"lastPrice": "bad"}])
def test_invalid(changes):
    with pytest.raises(ExchangeResponseError):
        parse_ticker(ROW | changes)


def test_fetch():
    client = AsyncMock()
    client.get.return_value = [ROW | {"symbol": "SOL_USDT"}, ROW]
    assert [t.symbol for t in asyncio.run(fetch_tickers(client))] == ["BTC_USDT", "SOL_USDT"]
    client.get.assert_awaited_once_with("/api/v1/contract/ticker")


@pytest.mark.parametrize("data", [[], {}, [ROW, ROW]])
def test_invalid_response(data):
    client = AsyncMock()
    client.get.return_value = data
    with pytest.raises(ExchangeResponseError):
        asyncio.run(fetch_tickers(client))
