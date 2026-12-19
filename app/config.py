"""Settings loaded from environment variables (and an optional .env file)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

# Timeframes the app works with, mapped to MEXC futures kline intervals.
TIMEFRAMES: dict[str, str] = {
    "5m": "Min5",
    "15m": "Min15",
    "1h": "Min60",
    "4h": "Hour4",
    "1d": "Day1",
}

TIMEFRAME_SECONDS: dict[str, int] = {
    "5m": 300,
    "15m": 900,
    "1h": 3600,
    "4h": 4 * 3600,
    "1d": 24 * 3600,
}


def _int(name: str, default: int) -> int:
    raw = os.getenv(name)
    return int(raw) if raw not in (None, "") else default


def _float(name: str, default: float) -> float:
    raw = os.getenv(name)
    return float(raw) if raw not in (None, "") else default


@dataclass(frozen=True)
class Settings:
    telegram_token: str = ""
    telegram_chat_id: str = ""
    db_path: str = "data/patterns.db"
    mexc_base_url: str = "https://contract.mexc.com/api/v1"
    min_turnover_24h_usdt: float = 5_000_000
    candle_history: int = 300
    mexc_max_concurrency: int = 8
    mexc_requests_per_second: float = 8
    log_level: str = "INFO"
    # RSI heatmap (CoinGlass zones: >70 overbought, 60-70 strong, 40-60 neutral, 30-40 weak, <30 oversold)
    rsi_period: int = 14
    rsi_overbought: float = 70
    rsi_strong: float = 60
    rsi_weak: float = 40
    rsi_oversold: float = 30
    # A coin stays on the watchlist this many 4h candles after its last extreme reading.
    watchlist_expiry_candles: int = 20
    # Skip MEXC stock / index / commodity / metal contracts.
    crypto_only: bool = True
    # Dashboard: one shared password; the secret signs the login cookie.
    dashboard_password: str = ""
    dashboard_secret: str = ""
    dashboard_port: int = 8080
    # Always scanned, whatever their RSI zone.
    core_symbols: tuple[str, ...] = field(default=("BTC_USDT", "ETH_USDT"))


def load_settings(env_file: str | None = ".env") -> Settings:
    if env_file:
        load_dotenv(env_file, override=False)
    return Settings(
        telegram_token=os.getenv("TELEGRAM_TOKEN", ""),
        # TELEGRAM_CHANNEL_ID / WEBUI_* are the names the server's .env already uses.
        telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID") or os.getenv("TELEGRAM_CHANNEL_ID", ""),
        # Own variable: the old bot's DB_PATH points at a database with another schema.
        db_path=os.getenv("PATTERN_DB_PATH", "data/patterns.db"),
        mexc_base_url=os.getenv("MEXC_BASE_URL", "https://contract.mexc.com/api/v1"),
        min_turnover_24h_usdt=_float("MIN_TURNOVER_24H_USDT", 5_000_000),
        candle_history=_int("CANDLE_HISTORY", 300),
        mexc_max_concurrency=_int("MEXC_MAX_CONCURRENCY", 8),
        mexc_requests_per_second=_float("MEXC_REQUESTS_PER_SECOND", 8),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        crypto_only=os.getenv("CRYPTO_ONLY", "true").lower() != "false",
        dashboard_password=os.getenv("DASHBOARD_PASSWORD") or os.getenv("WEBUI_TOKEN", ""),
        dashboard_secret=os.getenv("DASHBOARD_SECRET", ""),
        dashboard_port=_int("DASHBOARD_PORT", _int("WEBUI_PORT", 8080)),
        rsi_period=_int("RSI_PERIOD", 14),
        rsi_overbought=_float("RSI_OVERBOUGHT", 70),
        rsi_strong=_float("RSI_STRONG", 60),
        rsi_weak=_float("RSI_WEAK", 40),
        rsi_oversold=_float("RSI_OVERSOLD", 30),
        watchlist_expiry_candles=_int("WATCHLIST_EXPIRY_CANDLES", 20),
    )
