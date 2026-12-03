"""Public alerts for the fixed 80-contract 1H NWE-RSI strategy."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from html import escape
import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd

import bot
import database
import nwe_order_watch
from config import (DRY_RUN, LKT, MAX_DAILY_SIGNALS, MIN_CANDLE_SETTLE_SECONDS, SCAN_WORKERS,
                    TELEGRAM_CHANNEL_ID)
from mexc_client import get_klines
from nwe_confirmation import range_break, swing_direction
from nwe_rsi_local import signal_frame


NAME = "1H Nadaraya-Watson Envelope + RSI + Swing Confirmation"
TIMEFRAME = "1H"
SYMBOLS = tuple(json.loads(Path(__file__).with_name("nwe_fixed80.json").read_text(encoding="utf-8")))
if len(SYMBOLS) != 80 or len(set(SYMBOLS)) != 80:
    raise ValueError("The fixed NWE basket must contain 80 unique contracts")

SCAN_MINUTES = (32, 47)
HOUR = pd.Timedelta(hours=1)
QUARTER = pd.Timedelta(minutes=15)
HISTORY = 1040
BANDWIDTH = 6.
MULTIPLIER = 3.
RSI_LIMIT = 35
LEVERAGE = 20
ROI = .50
FEE = .0006
SLIPPAGE = .0002
logger = logging.getLogger(__name__)
_history_cache = {}
_setups_boundary = None
_setups = {}


@dataclass(frozen=True)
class Alert:
    symbol: str
    direction: str
    signal_at: datetime
    entry: float
    target: float
    rsi: float
    excursion_rsi: float
    confirmation_bar: int
    timeframe: str = TIMEFRAME


def target_price(entry, side):
    slipped_entry = entry*(1+side*SLIPPAGE)
    execution = slipped_entry*(side+FEE+ROI/LEVERAGE)/(side-FEE)
    return execution/(1-side*SLIPPAGE)


def _candles(symbol, timeframe, start, stop, step):
    count = int((stop-start)/step)
    frame = get_klines(symbol, timeframe, count=count, start=int(start.timestamp()),
                       end=int(stop.timestamp())-1)
    frame.index = pd.to_datetime(frame.index, utc=True)
    expected = pd.date_range(start, stop, freq=step, inclusive="left")
    prices = frame[["open","high","low","close"]].to_numpy()
    if not frame.index.equals(expected) or not np.isfinite(prices).all() or (prices<=0).any():
        raise ValueError(f"{symbol} {timeframe} candles incomplete or invalid")
    return frame


def _history(symbol, boundary):
    start = boundary-HISTORY*HOUR
    cached = _history_cache.get(symbol)
    if cached is not None:
        next_bar = cached.index[-1]+HOUR
        if next_bar == boundary:
            return cached
        if start < next_bar < boundary:
            tail = _candles(symbol,"1h",next_bar,boundary,HOUR)
            combined = pd.concat([cached.loc[start:],tail])
            if combined.index.equals(pd.date_range(start,boundary,freq=HOUR,inclusive="left")):
                _history_cache[symbol] = combined
                return combined
    frame = _candles(symbol,"1h",start,boundary,HOUR)
    _history_cache[symbol] = frame
    return frame


def _candidate(symbol, boundary):
    bars = _history(symbol,boundary)
    result = signal_frame(bars.close,duration=HOUR,bandwidth=BANDWIDTH,
                          multiplier=MULTIPLIER,rsi_limit=RSI_LIMIT).iloc[-1]
    if result.signal not in ("LONG","SHORT"):
        return None
    side = 1 if result.signal=="LONG" else -1
    if swing_direction(bars)!=side:
        return None
    return result, side, bars.iloc[-1]


def _confirmation(symbol, boundary, phase, setup):
    result,side,origin = setup
    entry_at = boundary+(phase+1)*QUARTER
    bars = _candles(symbol,"15m",boundary-QUARTER,entry_at+QUARTER,QUARTER)
    number = range_break(bars,boundary,QUARTER,side,origin,phase)
    if number!=phase:
        return None
    entry = float(bars.at[entry_at,"open"])
    target = target_price(entry,side)
    if target<=0 or side*(target-entry)<=0:
        raise ValueError(f"{symbol} invalid target")
    return Alert(symbol,result.signal,boundary.to_pydatetime(),entry,target,
                 result.rsi14,result.excursion_rsi,number)


def format_alert(alert):
    marker = "🟢" if alert.direction=="LONG" else "🔴"
    pair = escape(alert.symbol.replace("_","/"))
    close = alert.signal_at.astimezone(LKT).strftime("%Y-%m-%d %H:%M LKT")
    return "\n".join((
        f"{marker} <b>{escape(alert.direction)} — {pair} Futures · {TIMEFRAME}</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        f"📍 Entry reference: <code>{alert.entry:.8g}</code>",
        f"🎯 TP: <code>{alert.target:.8g}</code> <i>+{ROI:.0%} modeled net ROI before funding</i>",
        "🛑 SL: None",
        f"⚡ Leverage: <code>{LEVERAGE}×</code> <i>(modeled)</i>",
        f"🧭 NWE + RSI · 24h swing trend · 15m range break (candle {alert.confirmation_bar})",
        f"⏰ Signal close: <code>{close}</code>",
        "⚠️ <i>Alert only. Actual fills, fees and funding may vary.</i>",
    ))


def _scan_time(now):
    boundary = now.floor(HOUR)
    for phase, minute in enumerate(SCAN_MINUTES,1):
        scheduled = boundary+pd.Timedelta(minutes=minute)
        entry = boundary+(phase+1)*QUARTER
        if scheduled<=now<scheduled+pd.Timedelta(minutes=5) and entry+pd.Timedelta(seconds=MIN_CANDLE_SETTLE_SECONDS)<=now:
            return boundary,phase
    return None


def _checked(worker, symbol, *args):
    try:
        return worker(symbol,*args),True
    except Exception:
        logger.exception("NWE-RSI scan failed for %s",symbol)
        return None,False


async def scan(app):
    global _setups_boundary
    if bot.paused:
        return
    now = datetime.now(timezone.utc)
    scheduled = _scan_time(pd.Timestamp(now))
    if scheduled is None:
        return
    boundary,phase = scheduled
    if boundary!=_setups_boundary:
        _setups.clear()
        _setups_boundary = boundary
    loop = asyncio.get_running_loop()
    with ThreadPoolExecutor(max_workers=SCAN_WORKERS) as pool:
        missing = [s for s in SYMBOLS if s not in _setups]
        histories = await asyncio.gather(*(loop.run_in_executor(pool,_checked,_candidate,s,boundary)
                                           for s in missing))
        _setups.update({s:result for s,(result,ok) in zip(missing,histories) if ok})
        eligible = [(s,_setups[s]) for s in SYMBOLS if _setups.get(s) is not None]
        checks = await asyncio.gather(*(loop.run_in_executor(pool,_checked,_confirmation,s,boundary,phase,setup)
                                        for s,setup in eligible))
    alerts = [alert for alert,ok in checks if ok and alert is not None]
    logger.info("NWE-RSI 1H scan: %d/%d histories checked, phase %d, %d swing-aligned, %d confirmed",
                len(_setups),len(SYMBOLS),phase,len(eligible),len(alerts))
    for alert in alerts:
        if DRY_RUN:
            logger.info("NWE-RSI dry-run alert: %s %s",alert.symbol,alert.direction)
            continue
        if not database.reserve_rsi_alert(alert.symbol,alert.signal_at,now,MAX_DAILY_SIGNALS):
            continue
        try:
            order_id = await asyncio.to_thread(nwe_order_watch.register,alert,LEVERAGE)
            await app.bot.send_message(chat_id=TELEGRAM_CHANNEL_ID,text=format_alert(alert),parse_mode="HTML",
                                       reply_markup=nwe_order_watch.keyboard(order_id))
            logger.info("NWE-RSI 1H alert delivered for %s %s",alert.symbol,alert.direction)
        except Exception:
            logger.exception("NWE-RSI alert delivery failed; reservation retained for %s",alert.symbol)
