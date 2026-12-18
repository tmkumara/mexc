import asyncio
import json
from mexc_scanner.exchange.subscriptions import MarketSubscriptions


def test_partial_merge():
    async def run():
        s = MarketSubscriptions()
        await s.handle(dict(channel="push.tickers", data=[dict(symbol="BTC_USDT", timestamp=10, lastPrice=100), dict(symbol="ETH_USDT", timestamp=10, lastPrice=50)]))
        await s.handle(dict(channel="push.ticker", data=dict(symbol="BTC_USDT", timestamp=11, holdVol=20)))
        await s.handle(dict(channel="push.tickers", data=[dict(symbol="BTC_USDT", timestamp=9, lastPrice=90)]))
        assert s.tickers["BTC_USDT"] == {"lastPrice": (10, 100), "holdVol": (11, 20)}
        assert "ETH_USDT" in s.tickers
    asyncio.run(run())


def test_resubscribe():
    async def run():
        s = MarketSubscriptions(["BTC_USDT", "BTC_USDT"])
        class Socket:
            def __init__(self): self.sent = []
            async def send(self, raw): self.sent.append(json.loads(raw))
        a, b = Socket(), Socket()
        await s.on_connect(a)
        s.tickers["old"] = {}
        await s.on_connect(b)
        assert a.sent == b.sent and len(b.sent) == 3 and not s.tickers
    asyncio.run(run())


def test_candle_order():
    async def run():
        s = MarketSubscriptions(["BTC_USDT"])
        for t, ts in [(100, 20), (100, 19), (90, 30)]:
            await s.handle(dict(channel="push.kline", ts=ts, data=dict(symbol="BTC_USDT", interval="Hour4", t=t)))
        assert s.candles["BTC_USDT"][:2] == (100, 20)
    asyncio.run(run())
