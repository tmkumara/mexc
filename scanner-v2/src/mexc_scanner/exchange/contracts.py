"""Read-only contract discovery; classification belongs to the universe layer."""
from decimal import Decimal, InvalidOperation

from mexc_scanner.exchange.http_client import MexcHttpClient, ExchangeResponseError
from mexc_scanner.exchange.models import Contract


def parse_contract(row: dict) -> Contract:
    try:
        if not isinstance(row, dict):
            raise ValueError("Expected contract object")
        tags = row.get("conceptPlate")
        if tags is None:
            tags = []
        if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
            raise ValueError("Unexpected conceptPlate format")
        return Contract(symbol=row["symbol"], base_coin=row["baseCoin"],
                        quote_coin=row["quoteCoin"], settle_coin=row["settleCoin"],
                        contract_size=Decimal(str(row["contractSize"])),
                        future_type=row["futureType"], state=row["state"],
                        categories=tuple(tags))
    except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
        raise ExchangeResponseError("Invalid contract metadata") from exc


async def discover_contracts(client: MexcHttpClient) -> tuple[Contract, ...]:
    data = await client.get("/api/v1/contract/detail/country")
    if not isinstance(data, list) or not data:
        raise ExchangeResponseError("Expected nonempty contract list")
    contracts = tuple(parse_contract(row) for row in data)
    if len({c.symbol for c in contracts}) != len(contracts):
        raise ExchangeResponseError("Duplicate contract symbols")
    return tuple(sorted(contracts, key=lambda c: c.symbol))
