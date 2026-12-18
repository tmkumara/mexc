"""Read-only market ticker retrieval."""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from mexc_scanner.exchange.models import Ticker
from mexc_scanner.exchange.http_client import MexcHttpClient, ExchangeResponseError


def parse_ticker(row: dict) -> Ticker:
    try:
        if not isinstance(row, dict):
            raise ValueError("Expected ticker object")
        def optional(key):
            value = row.get(key)
            return None if value is None else Decimal(str(value))
        return Ticker(symbol=row["symbol"], timestamp_ms=row["timestamp"],
                      last_price=Decimal(str(row["lastPrice"])),
                      turnover_24h=optional("amount24"),
                      open_interest_contracts=optional("holdVol"),
                      bid=optional("bid1"), ask=optional("ask1"))
    except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
        raise ExchangeResponseError("Invalid ticker metadata") from exc


@dataclass(frozen=True)
class RejectedTicker:
    symbol: str | None
    reason: str
    row_index: int


@dataclass(frozen=True)
class TickerSnapshot:
    tickers: tuple[Ticker, ...]
    rejected: tuple[RejectedTicker, ...]

    @property
    def benchmark_available(self) -> bool:
        return any(t.symbol == "BTC_USDT" for t in self.tickers)


async def fetch_ticker_snapshot(client: MexcHttpClient) -> TickerSnapshot:
    data = await client.get("/api/v1/contract/ticker")
    if not isinstance(data, list) or not data:
        raise ExchangeResponseError("Expected nonempty ticker list")
    seen = set()
    valid, rejected = [], []
    for index, row in enumerate(data):
        symbol = row.get("symbol") if isinstance(row, dict) else None
        symbol = symbol if isinstance(symbol, str) and symbol else None
        if symbol is not None:
            if symbol in seen:
                raise ExchangeResponseError("Duplicate ticker symbols")
            seen.add(symbol)
        try:
            if symbol is None:
                raise ExchangeResponseError("Missing or invalid symbol")
            valid.append(parse_ticker(row))
        except ExchangeResponseError as exc:
            cause = exc.__cause__
            rejected.append(RejectedTicker(symbol, str(cause or exc), index))
    if not valid:
        raise ExchangeResponseError("No valid tickers in snapshot")
    return TickerSnapshot(tuple(sorted(valid, key=lambda t: t.symbol)), tuple(rejected))


async def fetch_tickers(client: MexcHttpClient) -> tuple[Ticker, ...]:
    # Strict compatibility API; callers needing partial data must inspect snapshot.
    snapshot = await fetch_ticker_snapshot(client)
    if snapshot.rejected:
        raise ExchangeResponseError("Snapshot contains rejected tickers; use fetch_ticker_snapshot")
    return snapshot.tickers
