"""REST-authoritative confirmation, with process-local deduplication."""
from datetime import datetime, timedelta, timezone
from mexc_scanner.exchange.candles import fetch_candles, eligible_candles
from mexc_scanner.exchange.integrity import validate_series
from mexc_scanner.exchange.http_client import ExchangeResponseError


def expected_open(clock, delay_seconds=30):
    if clock.utcoffset() is None or delay_seconds < 0:
        raise ValueError("Invalid clock or delay")
    shifted = clock.astimezone(timezone.utc) - timedelta(seconds=delay_seconds)
    boundary = shifted.replace(hour=shifted.hour // 4 * 4, minute=0, second=0, microsecond=0)
    return boundary - timedelta(hours=4)


class CandleReconciler:
    def __init__(self):
        self.confirmed = {}

    async def reconcile(self, client, symbol, *, min_count=200, delay_seconds=30):
        ms = await client.get("/api/v1/contract/ping")
        if type(ms) is not int or ms <= 0:
            raise ExchangeResponseError("Invalid exchange clock")
        clock = datetime.fromtimestamp(ms / 1000, timezone.utc)
        target = expected_open(clock, delay_seconds)
        rows = eligible_candles(await fetch_candles(client, symbol), clock, delay_seconds)
        validate_series(rows, symbol, clock, min_count, delay_seconds)
        if rows[-1].open_time != target:
            raise ValueError("Expected closed candle missing")
        previous = self.confirmed.get(symbol)
        if previous is not None and target <= previous:
            return None
        self.confirmed[symbol] = target
        return rows
