from types import SimpleNamespace
import pytest
from mexc_scanner import mcp_server as m

@pytest.mark.parametrize("oauth,enabled,scopes,allowed", [
    (False,"1",["mexc:read","mexc:review"],False),
    (True,"0",["mexc:read","mexc:review"],False),
    (True,"1",None,False),
    (True,"1",["mexc:read"],False),
    (True,"1",["mexc:review"],False),
    (True,"1",["mexc:read","mexc:review"],True),
])
def test_review_permission(monkeypatch,oauth,enabled,scopes,allowed):
    monkeypatch.setattr(m,"_oauth",oauth)
    monkeypatch.setenv("MEXC_MCP_ENABLE_WRITES",enabled)
    monkeypatch.setattr(m,"get_access_token",lambda: None if scopes is None else SimpleNamespace(scopes=scopes))
    if allowed: m.require_review_permission()
    else:
        with pytest.raises(PermissionError): m.require_review_permission()
