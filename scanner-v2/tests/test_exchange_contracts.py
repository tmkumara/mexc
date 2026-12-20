import asyncio
from decimal import Decimal
from unittest.mock import AsyncMock

import pytest
from mexc_scanner.exchange.contracts import discover_contracts, parse_contract
from mexc_scanner.exchange.http_client import ExchangeResponseError

ROW = dict(symbol="BTC_USDT", baseCoin="BTC", quoteCoin="USDT", settleCoin="USDT",
           contractSize=0.0001, futureType=1, state=0, conceptPlate=["mainly"])


def test_mapping():
    c = parse_contract(ROW)
    assert c.contract_size == Decimal("0.0001") and c.categories == ("mainly",)
    assert c.future_type == 1 and c.state == 0


def test_missing_tags():
    assert parse_contract(ROW | {"conceptPlate": None}).categories == ()


@pytest.mark.parametrize("changes", [{"contractSize": 0}, {"state": "0"}, {"conceptPlate": 123}])
def test_invalid_row(changes):
    with pytest.raises(ExchangeResponseError):
        parse_contract(ROW | changes)


def test_missing_field():
    with pytest.raises(ExchangeResponseError):
        parse_contract({})


def test_discovery():
    client = AsyncMock()
    client.get.return_value = [ROW | {"symbol": "Z_USDT", "state": 1}, ROW]
    result = asyncio.run(discover_contracts(client))
    assert [c.symbol for c in result] == ["BTC_USDT", "Z_USDT"]
    client.get.assert_awaited_once_with("/api/v1/contract/detail/country")


@pytest.mark.parametrize("data", [[], {}, [ROW, ROW]])
def test_invalid_discovery(data):
    client = AsyncMock()
    client.get.return_value = data
    with pytest.raises(ExchangeResponseError):
        asyncio.run(discover_contracts(client))
