import pytest
from mexc_scanner import mcp_server as adapter


def test_read_routes(monkeypatch):
    monkeypatch.setattr(adapter, 'bridge', lambda path: {'path': path})
    assert adapter.get_health()['path'] == '/health'
    assert adapter.get_market_context()['path'] == '/v1/market'
    assert adapter.get_candidates()['path'] == '/v1/candidates/compact'


def test_writes_disabled(monkeypatch):
    monkeypatch.delenv('MEXC_MCP_ENABLE_WRITES', raising=False)
    with pytest.raises(PermissionError):
        adapter.submit_ai_review('snapshot', 'id', 'WATCH', 'test')


def test_invalid_review():
    with pytest.raises(ValueError):
        adapter.submit_ai_review('snapshot', 'id', 'BUY', 'test')
