from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

Positive = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]
NonNegative = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]


class ExchangeModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class Contract(ExchangeModel):
    symbol: str = Field(min_length=1)
    base_coin: str = Field(min_length=1)
    quote_coin: str = Field(min_length=1)
    settle_coin: str = Field(min_length=1)
    contract_size: Positive
    future_type: int
    state: int
    categories: tuple[str, ...] = ()


class Ticker(ExchangeModel):
    symbol: str = Field(min_length=1)
    timestamp_ms: int = Field(gt=0)
    last_price: Positive
    turnover_24h: NonNegative | None = None
    open_interest_contracts: NonNegative | None = None
    bid: Positive | None = None
    ask: Positive | None = None


class Candle(ExchangeModel):
    symbol: str = Field(min_length=1)
    open_time: datetime
    open: Positive
    high: Positive
    low: Positive
    close: Positive
    volume_contracts: NonNegative

    @model_validator(mode="after")
    def validate_candle(self):
        t = self.open_time
        if t.utcoffset() != timedelta(0) or t.hour % 4 or t.minute or t.second or t.microsecond:
            raise ValueError("Expected aligned UTC 4H open time")
        if self.high < max(self.open, self.close, self.low) or self.low > min(self.open, self.close):
            raise ValueError("Invalid OHLC range")
        return self

    @property
    def close_time(self) -> datetime:
        return self.open_time + timedelta(hours=4)

    def eligible_for_verification(self, exchange_time: datetime, delay_seconds: int = 30) -> bool:
        if exchange_time.utcoffset() is None or delay_seconds < 0:
            raise ValueError("Expected aware exchange time and nonnegative delay")
        return exchange_time >= self.close_time + timedelta(seconds=delay_seconds)
