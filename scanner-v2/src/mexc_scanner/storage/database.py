import hashlib
from contextlib import asynccontextmanager
from pathlib import Path
import aiosqlite

SCHEMA = (
    "CREATE TABLE symbols (symbol TEXT PRIMARY KEY, payload TEXT NOT NULL)",
    "CREATE TABLE candles (symbol TEXT NOT NULL REFERENCES symbols(symbol), timeframe TEXT NOT NULL CHECK(timeframe='4h'), open_time INTEGER NOT NULL CHECK(open_time % 14400000 = 0), open TEXT NOT NULL, high TEXT NOT NULL, low TEXT NOT NULL, close TEXT NOT NULL, volume TEXT NOT NULL, confirmed_at INTEGER NOT NULL CHECK(confirmed_at >= open_time + 14400000), PRIMARY KEY(symbol,timeframe,open_time))",
    "CREATE TABLE market_snapshots (symbol TEXT NOT NULL REFERENCES symbols(symbol), captured_at INTEGER NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('4h','priority','hourly')), payload TEXT NOT NULL, PRIMARY KEY(symbol,captured_at,kind))",
    "CREATE TABLE checkpoints (checkpoint_key TEXT PRIMARY KEY, last_processed_at INTEGER NOT NULL, updated_at INTEGER NOT NULL)",
)

@asynccontextmanager
async def connect(settings, path=None):
    path = Path(path) if path is not None else Path(settings.directory) / settings.market_db
    path.parent.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(path, isolation_level=None) as db:
        await db.execute(f"PRAGMA busy_timeout={settings.busy_timeout_ms}")
        async with db.execute("PRAGMA journal_mode=WAL") as cur:
            if (await cur.fetchone())[0].lower() != 'wal':
                raise RuntimeError('WAL unavailable')
        await db.execute("PRAGMA synchronous=FULL")
        await db.execute("PRAGMA foreign_keys=ON")
        yield db

@asynccontextmanager
async def transaction(db):
    await db.execute('BEGIN IMMEDIATE')
    try:
        yield db
        await db.commit()
    except BaseException:
        await db.rollback()
        raise

from mexc_scanner.universe import UNIVERSE_SCHEMA
MIGRATIONS = (SCHEMA, UNIVERSE_SCHEMA)

async def migrate(db):
    checksums = [hashlib.sha256('\n'.join(sql).encode()).hexdigest() for sql in MIGRATIONS]
    async with transaction(db):
        await db.execute('CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, checksum TEXT NOT NULL, applied_at INTEGER NOT NULL)')
        async with db.execute('SELECT version,checksum FROM schema_migrations ORDER BY version') as cur:
            rows = await cur.fetchall()
        expected = list(enumerate(checksums, 1))
        if rows != expected[:len(rows)]:
            raise RuntimeError('Unsupported schema or checksum mismatch')
        for version, statements in enumerate(MIGRATIONS, 1):
            if version <= len(rows):
                continue
            for sql in statements:
                await db.execute(sql)
            await db.execute("INSERT INTO schema_migrations VALUES (?,?,unixepoch()*1000)", (version, checksums[version-1]))
