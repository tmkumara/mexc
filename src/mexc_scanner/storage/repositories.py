from datetime import datetime, timezone
from decimal import Decimal
from mexc_scanner.exchange.models import Contract, Candle, Ticker


def epoch_ms(value):
    if value.utcoffset() is None:
        raise ValueError('Aware timestamp required')
    delta = value - datetime(1970,1,1,tzinfo=timezone.utc)
    return delta.days*86400000 + delta.seconds*1000 + delta.microseconds//1000

async def put_contract(db, contract):
    contract = Contract.model_validate(contract.model_dump())
    await db.execute('INSERT INTO symbols VALUES (?,?) ON CONFLICT(symbol) DO UPDATE SET payload=excluded.payload', (contract.symbol,contract.model_dump_json()))

async def put_candle(db, candle, exchange_time, delay_seconds=30):
    candle = Candle.model_validate(candle.model_dump())
    if not candle.eligible_for_verification(exchange_time,delay_seconds):
        raise ValueError('Unclosed candle')
    key = (candle.symbol,'4h',epoch_ms(candle.open_time))
    values = tuple(str(x) for x in (candle.open,candle.high,candle.low,candle.close,candle.volume_contracts))
    async with db.execute('SELECT open,high,low,close,volume FROM candles WHERE symbol=? AND timeframe=? AND open_time=?',key) as cur:
        row = await cur.fetchone()
    if row is not None:
        if tuple(map(Decimal,row)) != tuple(map(Decimal,values)):
            raise ValueError('Conflicting confirmed candle')
        return False
    await db.execute('INSERT INTO candles VALUES (?,?,?,?,?,?,?,?,?)',key+values+(epoch_ms(exchange_time),))
    return True

async def put_snapshot(db, ticker, captured_at, kind='4h'):
    ticker = Ticker.model_validate(ticker.model_dump())
    stamp = epoch_ms(captured_at)
    if stamp < ticker.timestamp_ms:
        raise ValueError('Future ticker')
    await db.execute('INSERT INTO market_snapshots VALUES (?,?,?,?) ON CONFLICT DO NOTHING',(ticker.symbol,stamp,kind,ticker.model_dump_json()))

async def put_checkpoint(db,key,processed_at,updated_at):
    await db.execute('INSERT INTO checkpoints VALUES (?,?,?) ON CONFLICT(checkpoint_key) DO UPDATE SET last_processed_at=excluded.last_processed_at, updated_at=excluded.updated_at WHERE excluded.last_processed_at >= checkpoints.last_processed_at',(key,processed_at,updated_at))

async def get_checkpoint(db,key):
    async with db.execute('SELECT last_processed_at FROM checkpoints WHERE checkpoint_key=?',(key,)) as cur:
        row = await cur.fetchone()
    return None if row is None else row[0]
