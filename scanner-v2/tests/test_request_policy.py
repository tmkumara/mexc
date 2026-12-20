import asyncio
import time
import httpx
import pytest
from mexc_scanner.exchange.http_client import MexcHttpClient
from mexc_scanner.exchange.request_policy import RequestPolicy


@pytest.mark.parametrize("status,expected", [(500, 3), (429, 3), (400, 1), (401, 1)])
def test_attempt_limit(status, expected):
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(status)
    async def run():
        async with MexcHttpClient(transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(httpx.HTTPStatusError):
                await client.get("/api/v1/contract/ping")
    asyncio.run(run())
    assert len(calls) == expected


def test_recovery():
    calls = []
    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            raise httpx.ConnectError("temporary", request=request)
        return httpx.Response(200, json={"success": True, "code": 0, "data": 123})
    async def run():
        async with MexcHttpClient(transport=httpx.MockTransport(handler)) as client:
            assert await client.get("/api/v1/contract/ping") == 123
    asyncio.run(run())
    assert len(calls) == 2


def test_spacing():
    async def run():
        policy = RequestPolicy()
        stamps = []
        async def acquire():
            await policy.acquire()
            stamps.append(time.monotonic())
        await asyncio.gather(*(acquire() for _ in range(3)))
        assert all(b-a >= 0.19 for a,b in zip(stamps, stamps[1:]))
    asyncio.run(run())


def test_retry_after():
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(429, headers={"Retry-After": "60"})
    async def run():
        async with MexcHttpClient(transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(httpx.HTTPStatusError):
                await client.get("/api/v1/contract/ping")
    asyncio.run(run())
    assert len(calls) == 1


@pytest.mark.parametrize("rate", [0, -1, 6, float("nan")])
def test_invalid_rate(rate):
    with pytest.raises(ValueError):
        RequestPolicy(rate)
