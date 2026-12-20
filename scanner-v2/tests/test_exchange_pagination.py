import asyncio
from unittest.mock import AsyncMock
import pytest
from mexc_scanner.exchange.pagination import fetch_history, INTERVAL
from mexc_scanner.exchange.http_client import ExchangeResponseError

START = 1797321600


def data(times):
    return dict(time=times, open=[100]*len(times), high=[110]*len(times), low=[90]*len(times), close=[105]*len(times), vol=[1]*len(times))


def test_pages():
    client = AsyncMock()
    client.get.side_effect = [data([START, START+INTERVAL]), data([START+2*INTERVAL])]
    rows = asyncio.run(fetch_history(client, "BTC_USDT", START, START+2*INTERVAL, page_size=2))
    assert len(rows) == 3
    assert client.get.await_args_list[1].kwargs["params"]["start"] == START+2*INTERVAL


@pytest.mark.parametrize("times", [[], [START], [START, START+2*INTERVAL], [START, START], [START-INTERVAL, START]])
def test_bad_page(times):
    client = AsyncMock()
    client.get.return_value = data(times)
    with pytest.raises(ExchangeResponseError):
        asyncio.run(fetch_history(client, "BTC_USDT", START, START+INTERVAL))


@pytest.mark.parametrize("start,end,size", [(START+1,START+INTERVAL,2),(START+INTERVAL,START,2),(START,START,0),(START,START,1001)])
def test_invalid_range(start,end,size):
    with pytest.raises(ValueError):
        asyncio.run(fetch_history(AsyncMock(), "BTC_USDT", start,end,page_size=size))
