import asyncio
import json
from websockets.asyncio.server import serve
from websockets.asyncio.client import connect
from mexc_scanner.config.settings import WebSocketSettings
from mexc_scanner.exchange import websocket
from mexc_scanner.exchange.subscriptions import MarketSubscriptions


def test_disconnect_resubscribe(monkeypatch):
    async def scenario():
        sessions = []
        recovered = asyncio.Event()
        async def server(socket):
            commands = [json.loads(await socket.recv()) for _ in range(3)]
            sessions.append(commands)
            if len(sessions) == 1:
                await socket.close(code=1012)
                return
            await socket.send(json.dumps({"channel":"push.ticker", "data":{"symbol":"BTC_USDT", "timestamp":123, "lastPrice":100}}))
            async for raw in socket:
                if json.loads(raw) == {"method":"ping"}:
                    await socket.send('{"channel":"pong"}')
                    recovered.set()
        async with serve(server, "127.0.0.1", 0) as listener:
            port = listener.sockets[0].getsockname()[1]
            monkeypatch.setattr(websocket, "connect", lambda url, **kw: connect(f"ws://127.0.0.1:{port}", **kw))
            cache = MarketSubscriptions(("BTC_USDT",))
            manager = websocket.WebSocketManager(WebSocketSettings(heartbeat_seconds=1), cache.handle, cache.on_connect)
            task = asyncio.create_task(manager.run())
            try:
                await asyncio.wait_for(recovered.wait(), 12)
                assert manager.reconnects >= 1
                assert sessions[0] == sessions[1]
                assert [c["method"] for c in sessions[1]] == ["sub.tickers", "sub.ticker", "sub.kline"]
                assert cache.tickers["BTC_USDT"]["lastPrice"] == (123, 100)
                assert manager.connected
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            assert not manager.connected
    asyncio.run(scenario())
