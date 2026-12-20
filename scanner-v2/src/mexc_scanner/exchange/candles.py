"""Read-only 4H candle retrieval; eligibility is not confirmation."""
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from mexc_scanner.exchange.models import Candle
from mexc_scanner.exchange.http_client import MexcHttpClient, ExchangeResponseError


def parse_candles(symbol: str, data: dict) -> tuple[Candle, ...]:
    keys = ("time", "open", "high", "low", "close", "vol")
    try:
        if not isinstance(data, dict) or any(not isinstance(data.get(k), list) for k in keys):
            raise ValueError("Expected candle arrays")
        if not data["time"] or len({len(data[k]) for k in keys}) != 1:
            raise ValueError("Empty or unequal candle arrays")
        result = []
        for t, o, h, l, c, v in zip(*(data[k] for k in keys), strict=True):
            if type(t) is not int or t <= 0:
                raise ValueError("Expected positive epoch seconds")
            result.append(Candle(symbol=symbol, open_time=datetime.fromtimestamp(t, timezone.utc),
                                 open=Decimal(str(o)), high=Decimal(str(h)), low=Decimal(str(l)),
                                 close=Decimal(str(c)), volume_contracts=Decimal(str(v))))
        if any(a.open_time >= b.open_time for a, b in zip(result, result[1:])):
            raise ValueError("Duplicate or unordered candles")
        return tuple(result)
    except (ValueError, TypeError, OverflowError, OSError, InvalidOperation) as exc:
        raise ExchangeResponseError("Invalid candle response") from exc


async def fetch_candles(client: MexcHttpClient, symbol: str) -> tuple[Candle, ...]:
    if not re.fullmatch(r"[A-Z0-9]+_[A-Z0-9]+", symbol):
        raise ValueError("Invalid contract symbol")
    data = await client.get(f"/api/v1/contract/kline/{symbol}", params={"interval": "Hour4"})
    return parse_candles(symbol, data)


def eligible_candles(candles: tuple[Candle, ...], exchange_time: datetime,
                     delay_seconds: int = 30) -> tuple[Candle, ...]:
    if exchange_time.utcoffset() is None or delay_seconds < 0:
        raise ValueError("Invalid verification clock or delay")
    return tuple(c for c in candles if c.eligible_for_verification(exchange_time, delay_seconds))
