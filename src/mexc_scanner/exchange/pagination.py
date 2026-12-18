"""Bounded inclusive historical range retrieval, without synthetic candles."""
import re
from mexc_scanner.exchange.candles import parse_candles
from mexc_scanner.exchange.http_client import ExchangeResponseError

INTERVAL = 14400


async def fetch_history(client, symbol, start, end, *, page_size=1000):
    if not re.fullmatch(r"[A-Z0-9]+_[A-Z0-9]+", symbol):
        raise ValueError("Invalid symbol")
    if any(type(t) is not int or t <= 0 or t % INTERVAL for t in (start, end)) or start > end:
        raise ValueError("Invalid inclusive epoch-second range")
    if type(page_size) is not int or not 1 <= page_size <= 1000:
        raise ValueError("Invalid page size")
    result = []
    for first in range(start, end + 1, page_size * INTERVAL):
        last = min(end, first + (page_size - 1) * INTERVAL)
        data = await client.get(f"/api/v1/contract/kline/{symbol}", params={"interval": "Hour4", "start": first, "end": last})
        rows = parse_candles(symbol, data)
        actual = [int(c.open_time.timestamp()) for c in rows]
        if actual != list(range(first, last + 1, INTERVAL)):
            raise ExchangeResponseError(f"Incomplete or unexpected candle page: {symbol} {first}..{last}")
        result.extend(rows)
    return tuple(result)
