import asyncio
import httpx
import pytest
from mexc_scanner.exchange.http_client import MexcHttpClient, ExchangeResponseError


def run_request(handler, path="/api/v1/contract/ping"):
    async def execute():
        async with MexcHttpClient(transport=httpx.MockTransport(handler)) as client:
            return await client.get(path)
    return asyncio.run(execute())


def test_success():
    def handler(request):
        assert request.method == "GET"
        assert request.url.host == "api.mexc.com"
        return httpx.Response(200, json={"success": True, "code": 0, "data": 123})
    assert run_request(handler) == 123


@pytest.mark.parametrize("status", [429, 500])
def test_http_error(status):
    with pytest.raises(httpx.HTTPStatusError):
        run_request(lambda request: httpx.Response(status))


@pytest.mark.parametrize("payload", [{"success": False, "code": 1}, [], {"success": True, "code": 0}])
def test_invalid_envelope(payload):
    with pytest.raises(ExchangeResponseError):
        run_request(lambda request: httpx.Response(200, json=payload))


def test_invalid_json():
    with pytest.raises(ExchangeResponseError):
        run_request(lambda request: httpx.Response(200, text="not json"))


def test_timeout():
    def handler(request):
        raise httpx.ReadTimeout("test", request=request)
    with pytest.raises(httpx.ReadTimeout):
        run_request(handler)


def test_reject_absolute_url():
    with pytest.raises(ValueError):
        run_request(lambda request: pytest.fail("Unexpected request"), "https://example.com")
