"""A MexcClient whose HTTP layer is replaced by canned responses."""

from app.exchanges.mexc import MexcClient, MexcError

H4 = 4 * 3600


def kline_payload(start: int, n: int, step: int = H4, base: float = 100.0) -> dict:
    times = [start + i * step for i in range(n)]
    closes = [base + i for i in range(n)]
    return {
        "time": times,
        "open": closes, "high": [c + 2 for c in closes], "low": [c - 2 for c in closes],
        "close": closes, "vol": [1000.0 + i for i in range(n)],
        "realOpen": closes, "realHigh": [c + 2 for c in closes],
        "realLow": [c - 2 for c in closes], "realClose": closes,
    }


class FakeMexc(MexcClient):
    def __init__(self, responses: dict, fail_paths=()):
        super().__init__(session=None, requests_per_second=0)
        self.responses = responses
        self.fail_paths = set(fail_paths)
        self.calls: list[tuple[str, dict | None]] = []

    async def _get(self, path, params=None):
        self.calls.append((path, params))
        if path in self.fail_paths:
            raise MexcError("boom")
        r = self.responses.get(path)
        return r(params) if callable(r) else r
