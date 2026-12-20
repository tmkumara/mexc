"""Conservative universe classification and point-in-time eligibility."""
from datetime import datetime, timezone
from decimal import Decimal
from dataclasses import dataclass, asdict
import json
from mexc_scanner.exchange.integrity import validate_series
from mexc_scanner.exchange.reconciliation import expected_open
from mexc_scanner.storage.repositories import put_contract, epoch_ms

@dataclass(frozen=True)
class Policy:
    turnover: Decimal = Decimal('1000000')
    oi: Decimal = Decimal('500000')
    spread_pct: Decimal = Decimal('0.20')
    candles: int = 200
    age_seconds: int = 120

    def __post_init__(self):
        if any(not v.is_finite() or v < 0 for v in (self.turnover, self.oi, self.spread_pct)) or self.candles < 200 or self.age_seconds < 1:
            raise ValueError('Invalid universe policy')

@dataclass(frozen=True)
class Decision:
    symbol: str
    classification: str
    full: bool
    liquid: bool
    priority: bool
    benchmark: bool
    reasons: tuple[str, ...]
    oi: str | None = None
    spread_pct: str | None = None


# Provisional category mapping based on observed exchange tags.
NON_CRYPTO_TAGS = frozenset("tradfi stock stocks etf etfs forex metal metals commodity commodities indices index stockindex usstocks jpstocks twstocks hkstocks metalsfutures oil preipo".split())
CRYPTO_TAGS = frozenset("crypto cryptocurrency cryptocurrencies layer2 web3 meme defi gamefi pow nft metaverse perpdex cex ton depin aiagent".split())


def classify(contract, overrides):
    tags = {t.strip().casefold().removeprefix('mc-trade-zone-') for t in contract.categories}
    if tags & NON_CRYPTO_TAGS:
        return 'non_crypto'
    if contract.symbol in overrides:
        value = overrides[contract.symbol]
        if value not in ('crypto', 'non_crypto', 'review'):
            raise ValueError('Invalid classification override')
        return value
    if contract.symbol == 'BTC_USDT' and contract.base_coin == 'BTC':
        return 'crypto'
    if tags & CRYPTO_TAGS:
        return 'crypto'
    return 'review'


def evaluate(contract, ticker, rows, clock, *, overrides=None, policy=Policy(), priority_symbols=(), delay=30):
    category = classify(contract, overrides or {})
    benchmark = contract.symbol == 'BTC_USDT'
    reasons = []
    if contract.state != 0 or contract.future_type != 1 or contract.quote_coin != 'USDT' or contract.settle_coin != 'USDT':
        reasons.append('ineligible_contract')
    if category != 'crypto':
        reasons.append('classification_' + category)
    try:
        validate_series(tuple(rows), contract.symbol, clock, policy.candles, delay)
        if rows[-1].open_time != expected_open(clock, delay):
            raise ValueError('Stale candles')
    except ValueError:
        reasons.append('invalid_candle_history')
    if ticker is None or ticker.symbol != contract.symbol:
        reasons.append('missing_ticker')
    elif not 0 <= epoch_ms(clock) - ticker.timestamp_ms <= policy.age_seconds * 1000:
        reasons.append('stale_or_future_ticker')
    full = not reasons
    oi = spread = None
    if ticker is not None and ticker.symbol == contract.symbol:
        if ticker.open_interest_contracts is not None:
            oi = ticker.open_interest_contracts * contract.contract_size * ticker.last_price
        if ticker.bid is not None and ticker.ask is not None and ticker.ask >= ticker.bid:
            spread = (ticker.ask-ticker.bid)*Decimal(200)/(ticker.ask+ticker.bid)
        if ticker.turnover_24h is None or ticker.turnover_24h < policy.turnover:
            reasons.append('turnover')
        if oi is None or oi < policy.oi:
            reasons.append('open_interest')
        if spread is None or spread > policy.spread_pct:
            reasons.append('spread')
    liquid = full and not reasons
    return Decision(contract.symbol, category, full, liquid, full and contract.symbol in priority_symbols, benchmark, tuple(reasons), None if oi is None else str(oi), None if spread is None else str(spread))


UNIVERSE_SCHEMA = ('CREATE TABLE universe_snapshots (captured_at INTEGER NOT NULL, symbol TEXT NOT NULL REFERENCES symbols(symbol), payload TEXT NOT NULL, PRIMARY KEY(captured_at,symbol))',)

async def persist(writer, clock, contracts, decisions):
    contracts, decisions = tuple(contracts), tuple(decisions)
    if len({c.symbol for c in contracts}) != len(contracts) or len({d.symbol for d in decisions}) != len(decisions) or {c.symbol for c in contracts} != {d.symbol for d in decisions}:
        raise ValueError('Universe snapshot mismatch')
    async def save(db):
        for contract in contracts:
            await put_contract(db, contract)
        for decision in decisions:
            key = (epoch_ms(clock), decision.symbol)
            payload = json.dumps(asdict(decision), sort_keys=True)
            async with db.execute('SELECT payload FROM universe_snapshots WHERE captured_at=? AND symbol=?', key) as cur:
                old = await cur.fetchone()
            if old and old[0] != payload:
                raise ValueError('Conflicting universe snapshot')
            await db.execute('INSERT OR IGNORE INTO universe_snapshots VALUES (?,?,?)', key+(payload,))
    await writer.submit(save)
