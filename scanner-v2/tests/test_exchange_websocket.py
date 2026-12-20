import asyncio
import json
import pytest
from mexc_scanner.config.settings import WebSocketSettings
from mexc_scanner.exchange.websocket import WebSocketManager


def test_defaults():
    assert WebSocketSettings().heartbeat_seconds == 15


def test_invalid_endpoint():
    with pytest.raises(ValueError):
        WebSocketSettings(url="ws://example.com")


def test_invalid_backoff():
    with pytest.raises(ValueError):
        WebSocketSettings(reconnect_initial_seconds=5, reconnect_max_seconds=2)


def test_receive_and_cleanup():
    async def scenario():
        seen = []
        async def handler(message):
            seen.append(message)
        class Socket:
            async def __aiter__(self):
                for raw in ['bad', '[]', '{"channel":"pong"}', '{"channel":"push.ticker"}']:
                    yield raw
        manager = WebSocketManager(WebSocketSettings(), handler)
        with pytest.raises(ConnectionError):
            await manager.session(Socket())
        assert seen == [{"channel":"push.ticker"}]
    asyncio.run(scenario())


def test_heartbeat():
    async def scenario():
        queue = asyncio.Queue()
        sent = asyncio.Event()
        async def handler(message):
            pass
        class Socket:
            async def send(self, raw):
                assert json.loads(raw) == {"method":"ping"}
                await queue.put('{"channel":"pong"}')
                sent.set()
            async def __aiter__(self):
                while True:
                    yield await queue.get()
        manager = WebSocketManager(WebSocketSettings(heartbeat_seconds=1), handler)
        task = asyncio.create_task(manager.session(Socket()))
        try:
            await asyncio.wait_for(sent.wait(), 3)
            assert not task.done()
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    asyncio.run(scenario())
