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


class Settings(StrictModel):
    app: AppSettings
    market: MarketSettings
    storage: StorageSettings


def load_settings(path: str | Path) -> Settings:
    with Path(path).open(encoding="utf-8") as stream:
        return Settings.model_validate(yaml.safe_load(stream))
