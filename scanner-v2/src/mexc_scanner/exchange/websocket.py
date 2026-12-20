import asyncio
import json
from collections.abc import Awaitable, Callable
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException
from mexc_scanner.config.settings import WebSocketSettings


class WebSocketManager:
    def __init__(self, settings: WebSocketSettings, handler: Callable[[dict], Awaitable[None]], on_connect=None):
        self.settings = settings
        self.handler = handler
        self.on_connect = on_connect
        self.connected = False
        self.reconnects = 0
        self.last_error = None

    async def session(self, socket):
        async def heartbeat():
            while True:
                await asyncio.sleep(self.settings.heartbeat_seconds)
                pong.clear()
                await socket.send(json.dumps({"method": "ping"}))
                await asyncio.wait_for(pong.wait(), self.settings.pong_timeout_seconds)

        async def receive():
            async for raw in socket:
                try:
                    message = json.loads(raw)
                except (ValueError, UnicodeError):
                    continue
                if not isinstance(message, dict):
                    continue
                if message.get("channel") == "pong":
                    pong.set()
                else:
                    await self.handler(message)
            raise ConnectionError("WebSocket stream ended")

        pong = asyncio.Event()
        if self.on_connect is not None:
            await self.on_connect(socket)
        tasks = [asyncio.create_task(heartbeat()), asyncio.create_task(receive())]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def run(self):
        delay = self.settings.reconnect_initial_seconds
        while True:
            started = None
            try:
                async with connect(self.settings.url, open_timeout=self.settings.connect_timeout_seconds,
                                   ping_interval=None, close_timeout=5, max_size=4*1024*1024, max_queue=16) as socket:
                    self.connected = True
                    started = asyncio.get_running_loop().time()
                    await self.session(socket)
            except (OSError, TimeoutError, WebSocketException) as exc:
                self.last_error = str(exc)
                self.reconnects += 1
            finally:
                self.connected = False
            if started is not None and asyncio.get_running_loop().time() - started >= 2*self.settings.heartbeat_seconds:
                delay = self.settings.reconnect_initial_seconds
            await asyncio.sleep(delay)
            delay = min(delay*2, self.settings.reconnect_max_seconds)
