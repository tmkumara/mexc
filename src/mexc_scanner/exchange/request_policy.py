import asyncio
import math
import time
import httpx


class RequestPolicy:
    def __init__(self, requests_per_second=5, max_attempts=3):
        if not math.isfinite(requests_per_second) or not 0 < requests_per_second <= 5:
            raise ValueError("Invalid request rate")
        if not isinstance(max_attempts, int) or not 1 <= max_attempts <= 5:
            raise ValueError("Invalid attempt count")
        self.interval = 1 / requests_per_second
        self.max_attempts = max_attempts
        self._lock = asyncio.Lock()
        self._next = 0.0

    async def acquire(self):
        async with self._lock:
            while (remaining := self._next - time.monotonic()) > 0:
                await asyncio.sleep(remaining)
            self._next = time.monotonic() + self.interval

    async def get(self, client, path, params=None):
        for attempt in range(self.max_attempts):
            await self.acquire()
            try:
                response = await client.get(path, params=params)
            except (httpx.TimeoutException, httpx.NetworkError):
                if attempt + 1 == self.max_attempts:
                    raise
            else:
                if response.status_code not in {429, 500, 502, 503, 504} or attempt + 1 == self.max_attempts:
                    return response
                if response.status_code == 429 and response.headers.get("Retry-After"):
                    # Defer to caller rather than retry before an advertised cooldown.
                    return response
            await asyncio.sleep(min(4, 0.5 * 2 ** attempt))
