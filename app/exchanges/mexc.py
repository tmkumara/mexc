"""Async client for the free MEXC futures public API (no key needed).

Docs: https://mexcdevelop.github.io/apidocs/contract_v1_en/
Public market endpoints allow about 20 requests per 2 seconds per IP, so all
calls go through a shared rate limiter.
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from dataclasses import dataclass
from typing import Any

import aiohttp
import pandas as pd

from app.config import TIMEFRAME_SECONDS, TIMEFRAMES

logger = logging.getLogger(__name__)


class MexcError(RuntimeError):
    pass


class RateLimiter:
    """Spaces requests evenly: at most `per_second` starts per second."""

    def __init__(self, per_second: float):
        self._interval = 1.0 / per_second if per_second > 0 else 0.0
        self._lock = asyncio.Lock()
        self._next = 0.0

    async def wait(self) -> None:
        async with self._lock:
            now = time.monotonic()
            delay = self._next - now
            self._next = max(now, self._next) + self._interval
        if delay > 0:
            await asyncio.sleep(delay)


@dataclass(frozen=True)
class Contract:
    symbol: str
    base: str
    quote: str
    tradfi: bool = False  # stock, index, commodity or metal contract (not crypto)


@dataclass(frozen=True)
class Ticker:
    symbol: str
    last_price: float
    turnover_24h: float  # in quote currency (USDT)


class MexcClient:
    def __init__(
        self,
        session: aiohttp.ClientSession,
        base_url: str = "https://contract.mexc.com/api/v1",
        requests_per_second: float = 8,
        max_concurrency: int = 8,
        retries: int = 3,
    ):
        self._session = session
        self._base = base_url.rstrip("/")
        self._limiter = RateLimiter(requests_per_second)
        self._sem = asyncio.Semaphore(max_concurrency)
        self._retries = retries

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        url = f"{self._base}{path}"
        last_err: Exception | None = None
        for attempt in range(self._retries):
            await self._limiter.wait()
            try:
                async with self._sem:
                    async with self._session.get(
                        url, params=params, timeout=aiohttp.ClientTimeout(total=15)
                    ) as resp:
                        if resp.status == 429:
                            raise MexcError("rate limited (429)")
                        resp.raise_for_status()
                        body = await resp.json(content_type=None)
                if not isinstance(body, dict) or body.get("success") is False:
                    raise MexcError(f"API error on {path}: {body!r:.200}")
                return body.get("data")
            except asyncio.CancelledError:
                raise
            except Exception as e:  # network, HTTP or API error: retry with backoff
                last_err = e
                if attempt < self._retries - 1:
                    await asyncio.sleep(2**attempt + random.uniform(0, 0.5))
        raise MexcError(f"GET {path} failed after {self._retries} tries: {last_err}")

    async def usdt_perpetuals(self) -> list[Contract]:
        """All live USDT-settled perpetual contracts."""
        data = await self._get("/contract/detail") or []
        out = []
        for c in data:
            if c.get("quoteCoin") != "USDT" or c.get("settleCoin", "USDT") != "USDT":
                continue
            if c.get("state", 0) != 0:  # 0 = enabled
                continue
            if c.get("futureType", 1) != 1:  # 1 = perpetual
                continue
            plates = [str(p).lower() for p in (c.get("conceptPlate") or [])]
            tradfi = any(p in ("mc-trade-zone-tradfi", "mc-trade-zone-stock") for p in plates)
            out.append(Contract(symbol=c["symbol"], base=c.get("baseCoin", ""), quote="USDT", tradfi=tradfi))
        return out

    async def tickers(self) -> dict[str, Ticker]:
        data = await self._get("/contract/ticker") or []
        out: dict[str, Ticker] = {}
        for t in data:
            try:
                out[t["symbol"]] = Ticker(
                    symbol=t["symbol"],
                    last_price=float(t.get("lastPrice") or 0),
                    turnover_24h=float(t.get("amount24") or 0),
                )
            except (KeyError, TypeError, ValueError):
                continue
        return out

    async def klines(
        self,
        symbol: str,
        timeframe: str,
        start: int | None = None,
        end: int | None = None,
        now: float | None = None,
    ) -> pd.DataFrame:
        """Closed candles, oldest first, indexed by open_time (epoch seconds).

        The still-forming candle is dropped, so callers only ever see final data.
        """
        interval = TIMEFRAMES[timeframe]
        params: dict[str, Any] = {"interval": interval}
        if start is not None:
            params["start"] = int(start)
        if end is not None:
            params["end"] = int(end)
        data = await self._get(f"/contract/kline/{symbol}", params)
        return parse_klines(data, timeframe, now=now)


def parse_klines(data: Any, timeframe: str, now: float | None = None) -> pd.DataFrame:
    cols = ["open", "high", "low", "close", "volume"]
    if not data or not data.get("time"):
        return pd.DataFrame(columns=cols, index=pd.Index([], name="open_time"))

    def pick(*keys: str) -> list:
        for k in keys:
            if data.get(k):
                return data[k]
        return [0.0] * len(data["time"])

    df = pd.DataFrame(
        {
            "open_time": [int(t) for t in data["time"]],
            "open": pd.to_numeric(pick("realOpen", "open")),
            "high": pd.to_numeric(pick("realHigh", "high")),
            "low": pd.to_numeric(pick("realLow", "low")),
            "close": pd.to_numeric(pick("realClose", "close")),
            "volume": pd.to_numeric(pick("vol", "realVolume", "volume")),
        }
    )
    df = df.drop_duplicates("open_time").set_index("open_time").sort_index()
    now = time.time() if now is None else now
    closed = df.index.to_numpy() + TIMEFRAME_SECONDS[timeframe] <= now
    return df[closed]
