"""Quality gate for closed-time-eligible 4H series, not exchange confirmation."""
from datetime import datetime, timedelta
from mexc_scanner.exchange.models import Candle


def validate_series(rows: tuple[Candle, ...], symbol: str, exchange_time: datetime,
                    min_count: int = 200, delay_seconds: int = 30) -> None:
    if exchange_time.utcoffset() is None or min_count < 1 or delay_seconds < 0:
        raise ValueError("Invalid quality policy")
    if len(rows) < min_count:
        raise ValueError("Insufficient history")
    for row in rows:
        Candle.model_validate(row.model_dump())
        if row.symbol != symbol:
            raise ValueError("Mixed symbols")
        if not row.eligible_for_verification(exchange_time, delay_seconds):
            raise ValueError("Ineligible candle")
    for a, b in zip(rows, rows[1:]):
        if b.open_time - a.open_time != timedelta(hours=4):
            raise ValueError("Gap, duplicate or unordered candle")
