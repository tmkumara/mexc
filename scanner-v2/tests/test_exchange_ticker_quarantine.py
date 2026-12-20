import asyncio
from unittest.mock import AsyncMock
import pytest
from mexc_scanner.exchange.tickers import fetch_ticker_snapshot, fetch_tickers
from mexc_scanner.exchange.http_client import ExchangeResponseError

ROW = dict(symbol="BTC_USDT", timestamp=1797613281391, lastPrice="45000")

def run(rows):
    client = AsyncMock()
    client.get.return_value = rows
    return asyncio.run(fetch_ticker_snapshot(client))

@pytest.mark.parametrize("bad", [{"lastPrice": 0}, {"lastPrice": -1}, {"lastPrice": None}, {"timestamp": 0}])
def test_quarantine(bad):
    result = run([ROW, ROW | {"symbol": "ALT_USDT"} | bad])
    assert len(result.tickers) == len(result.rejected) == 1
    assert result.rejected[0].symbol == "ALT_USDT"
    assert result.rejected[0].reason
    assert result.benchmark_available

def test_missing_btc():
    assert not run([ROW | {"symbol": "ALT_USDT"}]).benchmark_available

def test_all_invalid():
    with pytest.raises(ExchangeResponseError):
        run([ROW | {"lastPrice": 0}])

def test_duplicate_invalid():
    with pytest.raises(ExchangeResponseError):
        run([ROW, ROW | {"lastPrice": 0}])

def test_recovery():
    assert len(run([ROW, ROW | {"symbol": "ALT_USDT"}]).tickers) == 2

def test_malformed_row():
    result = run([ROW, None])
    assert result.rejected[0].row_index == 1

def test_strict_compatibility():
    client = AsyncMock()
    client.get.return_value = [ROW, None]
    with pytest.raises(ExchangeResponseError):
        asyncio.run(fetch_tickers(client))
