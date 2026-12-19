"""Coin universe refresh and closed-candle collection for all USDT perps."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import time
from dataclasses import dataclass, field

from app import db
from app.config import TIMEFRAME_SECONDS, Settings
from app.exchanges.mexc import MexcClient

logger = logging.getLogger(__name__)


async def refresh_universe(client: MexcClient, conn: sqlite3.Connection, settings: Settings) -> list[str]:
    """Store every USDT perpetual; mark as active the ones above the turnover floor.

    BTC and ETH (core symbols) stay active whatever their volume. With
    crypto_only, stock / index / commodity contracts are never active.
    Returns the active symbols, highest turnover first.
    """
    contracts, tickers = await asyncio.gather(client.usdt_perpetuals(), client.tickers())
    rows = []
    for c in contracts:
        t = tickers.get(c.symbol)
        turnover = t.turnover_24h if t else 0.0
        active = turnover >= settings.min_turnover_24h_usdt or c.symbol in settings.core_symbols
        if settings.crypto_only and c.tradfi:
            active = False  # MEXC tags stocks, indices, oil and metals as "tradfi"
        rows.append(
            db.SymbolInfo(
                symbol=c.symbol,
                base=c.base,
                quote=c.quote,
                turnover_24h=turnover,
                last_price=t.last_price if t else None,
                active=active,
            )
        )
    db.upsert_symbols(conn, rows)
    db.mark_missing_inactive(conn, [c.symbol for c in contracts])
    active = db.active_symbols(conn)
    logger.info("Universe: %d USDT perps, %d active (turnover >= %.0f)",
                len(contracts), len(active), settings.min_turnover_24h_usdt)
    return active


@dataclass
class CollectResult:
    timeframe: str
    symbols: int = 0
    candles: int = 0
    failed: list[str] = field(default_factory=list)


async def collect_candles(
    client: MexcClient,
    conn: sqlite3.Connection,
    symbols: list[str],
    timeframe: str,
    history: int,
    now: float | None = None,
) -> CollectResult:
    """Fetch new closed candles for each symbol and store them.

    First run backfills `history` candles; later runs fetch only from the last
    stored candle onward. One failing symbol never stops the rest.
    """
    now = time.time() if now is None else now
    tf_sec = TIMEFRAME_SECONDS[timeframe]
    result = CollectResult(timeframe=timeframe, symbols=len(symbols))

    async def one(symbol: str) -> None:
        last = db.last_candle_time(conn, symbol, timeframe)
        start = last if last is not None else int(now) - history * tf_sec
        try:
            df = await client.klines(symbol, timeframe, start=start, end=int(now), now=now)
        except Exception as e:
            logger.warning("klines %s %s failed: %s", symbol, timeframe, e)
            result.failed.append(symbol)
            return
        result.candles += db.save_candles(conn, symbol, timeframe, df)

    await asyncio.gather(*(one(s) for s in symbols))
    db.prune_candles(conn, timeframe, keep=history)
    logger.info("Collected %s: %d symbols, %d candles, %d failed",
                timeframe, result.symbols, result.candles, len(result.failed))
    return result
