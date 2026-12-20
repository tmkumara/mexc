from datetime import datetime, timezone, timedelta
from decimal import Decimal
from mexc_scanner.exchange.models import Contract, Candle, Ticker
from mexc_scanner.exchange.candles import fetch_candles, eligible_candles
from mexc_scanner.exchange.integrity import validate_series
from mexc_scanner.exchange.reconciliation import expected_open
from .repositories import epoch_ms, put_candle, put_checkpoint, get_checkpoint

async def read_contract(db, symbol):
    async with db.execute('SELECT payload FROM symbols WHERE symbol=?', (symbol,)) as cur:
        row = await cur.fetchone()
    return Contract.model_validate_json(row[0]) if row else None

async def read_candles(db, symbol, limit=2000):
    if not 1 <= limit <= 100000:
        raise ValueError('Invalid limit')
    async with db.execute('SELECT open_time,open,high,low,close,volume FROM candles WHERE symbol=? AND timeframe=? ORDER BY open_time DESC LIMIT ?', (symbol,'4h',limit)) as cur:
        rows = await cur.fetchall()
    return tuple(Candle(symbol=symbol,open_time=datetime(1970,1,1,tzinfo=timezone.utc)+timedelta(milliseconds=r[0]), **dict(zip(('open','high','low','close','volume_contracts'),map(Decimal,r[1:])))) for r in reversed(rows))

async def read_snapshots(db, symbol, kind='4h', limit=1000):
    if not 1 <= limit <= 100000:
        raise ValueError('Invalid limit')
    async with db.execute('SELECT captured_at,payload FROM market_snapshots WHERE symbol=? AND kind=? ORDER BY captured_at DESC LIMIT ?', (symbol,kind,limit)) as cur:
        rows = await cur.fetchall()
    return tuple((stamp,Ticker.model_validate_json(payload)) for stamp,payload in reversed(rows))

async def reconcile_persistent(writer, client, symbol, *, min_count=200, delay_seconds=30):
    ms = await client.get('/api/v1/contract/ping')
    if type(ms) is not int or ms <= 0:
        raise ValueError('Invalid exchange clock')
    clock = datetime(1970,1,1,tzinfo=timezone.utc)+timedelta(milliseconds=ms)
    target = expected_open(clock,delay_seconds)
    rows = eligible_candles(await fetch_candles(client,symbol),clock,delay_seconds)
    validate_series(rows,symbol,clock,min_count,delay_seconds)
    if rows[-1].open_time != target:
        raise ValueError('Expected closed candle missing')
    key = 'confirmed:4h:' + symbol
    async def save(db):
        previous = await get_checkpoint(db,key)
        count = 0
        for row in rows:
            count += await put_candle(db,row,clock,delay_seconds)
        await put_checkpoint(db,key,epoch_ms(target),ms)
        return count, previous is None or previous < epoch_ms(target)
    return await writer.submit(save)
