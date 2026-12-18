from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class AppSettings(StrictModel):
    environment: Literal["development", "research", "shadow", "production"]
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class MarketSettings(StrictModel):
    exchange: Literal["MEXC"]
    timeframe: Literal["4h"]
    rest_base_url: HttpUrl


class StorageSettings(StrictModel):
    directory: str = Field(min_length=1)


class Settings(StrictModel):
    app: AppSettings
    market: MarketSettings
    storage: StorageSettings


def load_settings(path: str | Path) -> Settings:
    with Path(path).open(encoding="utf-8") as stream:
        return Settings.model_validate(yaml.safe_load(stream))
