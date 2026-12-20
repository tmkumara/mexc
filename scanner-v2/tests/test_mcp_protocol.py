import pytest
from mcp import ClientSession
from mcp.shared.memory import create_connected_server_and_client_session
from mexc_scanner import mcp_server as adapter

@pytest.mark.asyncio
async def test_mcp_protocol(monkeypatch):
    monkeypatch.setattr(adapter, 'bridge', lambda path: {'path': path})
    monkeypatch.delenv('MEXC_MCP_ENABLE_WRITES', raising=False)
    async with create_connected_server_and_client_session(adapter.mcp._mcp_server) as session:
        tools = await session.list_tools()
        assert {'get_health', 'get_market_context', 'get_candidates', 'submit_ai_review'} <= {t.name for t in tools.tools}
        result = await session.call_tool('get_health', {})
        assert not result.isError
        result = await session.call_tool('submit_ai_review', {'snapshot':'test','signal_id':'test','decision':'WATCH','reason':'test'})
        assert result.isError