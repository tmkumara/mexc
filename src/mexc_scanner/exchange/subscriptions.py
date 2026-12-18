import json
from copy import deepcopy


class MarketSubscriptions:
    def __init__(self, symbols=()):
        self.symbols = tuple(sorted(set(symbols)))
        self.tickers = {}
        self.candles = {}
        self.counts = {}

    async def on_connect(self, socket):
        self.tickers.clear()
        self.candles.clear()
        self.counts.clear()
        await socket.send(json.dumps({"method": "sub.tickers", "param": {}}))
        for symbol in self.symbols:
            await socket.send(json.dumps({"method": "sub.ticker", "param": {"symbol": symbol}}))
            await socket.send(json.dumps({"method": "sub.kline", "param": {"symbol": symbol, "interval": "Hour4"}}))

    async def handle(self, message):
        channel = message.get("channel")
        data = message.get("data")
        if channel in ("push.tickers", "push.ticker"):
            rows = data if isinstance(data, list) else [data]
            for row in rows:
                if not isinstance(row, dict):
                    continue
                symbol = row.get("symbol") or message.get("symbol")
                if not isinstance(symbol, str) or not symbol:
                    continue
                timestamp = row.get("timestamp", message.get("ts"))
                if not isinstance(timestamp, int) or timestamp <= 0:
                    continue
                fields = self.tickers.setdefault(symbol, {})
                for key, value in row.items():
                    if key not in ("symbol", "timestamp") and value is not None:
                        previous = fields.get(key)
                        if previous is None or timestamp >= previous[0]:
                            fields[key] = (timestamp, deepcopy(value))
                self.counts[channel] = self.counts.get(channel, 0) + 1
        elif channel == "push.kline" and isinstance(data, dict):
            symbol = data.get("symbol") or message.get("symbol")
            opened = data.get("t")
            timestamp = message.get("ts")
            if symbol not in self.symbols or data.get("interval") != "Hour4" or not isinstance(opened, int) or not isinstance(timestamp, int):
                return
            previous = self.candles.get(symbol)
            if previous is None or (opened, timestamp) >= previous[:2]:
                self.candles[symbol] = (opened, timestamp, deepcopy(data))
            self.counts[channel] = self.counts.get(channel, 0) + 1
