from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class AppSettings(StrictModel):
    environment: Literal["development", "research", "shadow", "production"]
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class WebSocketSettings(StrictModel):
    url: Literal["wss://contract.mexc.com/edge"] = "wss://contract.mexc.com/edge"
    heartbeat_seconds: int = Field(default=15, ge=1, le=30)
    pong_timeout_seconds: int = Field(default=10, ge=1, le=30)
    connect_timeout_seconds: int = Field(default=10, ge=1, le=60)
    reconnect_initial_seconds: int = Field(default=1, ge=1, le=60)
    reconnect_max_seconds: int = Field(default=60, ge=1, le=60)

    @model_validator(mode="after")
    def validate_backoff(self):
        if self.reconnect_initial_seconds > self.reconnect_max_seconds:
            raise ValueError("Invalid reconnect delay range")
        return self


class MarketSettings(StrictModel):
    websocket: WebSocketSettings = Field(default_factory=WebSocketSettings)
    exchange: Literal["MEXC"]
    timeframe: Literal["4h"]
    rest_base_url: HttpUrl
    requests_per_second: int = Field(default=5, ge=1, le=5)
    request_timeout_seconds: int = Field(default=10, ge=1, le=60)
    close_verification_delay_seconds: int = Field(default=30, ge=0, le=300)


class StorageSettings(StrictModel):
    directory: str = Field(min_length=1)
    market_db: str = Field(default="market.db", pattern=r"^[A-Za-z0-9_-]+\.db$")
    research_db: str = Field(default="research.db", pattern=r"^[A-Za-z0-9_-]+\.db$")
    backup_directory: str = Field(default="backups", pattern=r"^[A-Za-z0-9_-]+$")
    journal_mode: Literal["WAL"] = "WAL"
    synchronous: Literal["FULL"] = "FULL"
    busy_timeout_ms: int = Field(default=5000, ge=1, le=60000)
    foreign_keys: Literal[True] = True
    writer_queue_capacity: int = Field(default=1000, ge=1, le=100000)
    priority_snapshot_retention_days: int = Field(default=90, ge=1, le=3650)

    @model_validator(mode="after")
    def validate_storage(self):
        if self.market_db.casefold() == self.research_db.casefold():
            raise ValueError("Database filenames must differ")
        if not self.directory.strip():
            raise ValueError("Storage directory must not be blank")
        return self


class UniverseSettings(StrictModel):
    turnover: str = "1000000"
    oi: str = "500000"
    spread_pct: str = "0.20"
    candles: int = Field(default=200, ge=200, le=2000)
    age_seconds: int = Field(default=120, ge=1, le=3600)
    overrides: dict[str, Literal["crypto", "non_crypto", "review"]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_thresholds(self):
        from decimal import Decimal, InvalidOperation
        try:
            values = [Decimal(v) for v in (self.turnover, self.oi, self.spread_pct)]
        except InvalidOperation as exc:
            raise ValueError("Invalid universe threshold") from exc
        if any(not v.is_finite() or v < 0 for v in values):
            raise ValueError("Invalid universe threshold")
        return self


class Settings(StrictModel):
    universe: UniverseSettings = Field(default_factory=UniverseSettings)
    app: AppSettings
    market: MarketSettings
    storage: StorageSettings


def load_settings(path: str | Path) -> Settings:
    with Path(path).open(encoding="utf-8") as stream:
        return Settings.model_validate(yaml.safe_load(stream))
