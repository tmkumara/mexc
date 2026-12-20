"""Read-only asynchronous MEXC REST transport."""
import httpx
from .request_policy import RequestPolicy


class ExchangeResponseError(RuntimeError):
    """Invalid exchange response or unsuccessful API envelope."""


class MexcHttpClient:
    def __init__(self, base_url: str = "https://api.mexc.com", timeout: float = 10.0,
                 transport: httpx.AsyncBaseTransport | None = None,
                 requests_per_second: float = 5, max_attempts: int = 3):
        self._policy = RequestPolicy(requests_per_second, max_attempts)
        self._client = httpx.AsyncClient(base_url=base_url, timeout=timeout,
                                         transport=transport, follow_redirects=False,
                                         limits=httpx.Limits(max_connections=5, max_keepalive_connections=5))

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.aclose()

    async def aclose(self):
        await self._client.aclose()

    async def get(self, path: str, params: dict | None = None):
        if not path.startswith("/api/v1/contract/") or ".." in path or "?" in path or "#" in path:
            raise ValueError("Expected a relative contract API path")
        response = await self._policy.get(self._client, path, params)
        response.raise_for_status()
        try:
            payload = response.json()
        except ValueError as exc:
            raise ExchangeResponseError("Invalid JSON response") from exc
        if not isinstance(payload, dict) or payload.get("success") is not True or payload.get("code") != 0 or "data" not in payload:
            raise ExchangeResponseError("Invalid or unsuccessful exchange response")
        return payload["data"]
