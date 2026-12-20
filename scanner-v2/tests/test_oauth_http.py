import os
import subprocess
import sys


def test_oauth_http_rejects_unauthenticated():
    code = """
from starlette.testclient import TestClient
from mexc_scanner.mcp_server import mcp
with TestClient(mcp.streamable_http_app()) as client:
    headers = {'Accept': 'application/json, text/event-stream'}
    assert client.get('/mcp', headers=headers).status_code == 401
    assert client.get('/mcp', headers=dict(headers, Authorization='Bearer invalid')).status_code == 401
    response = client.get('/.well-known/oauth-protected-resource/mcp')
    assert response.status_code == 200, response.text
    assert response.json()['resource'] == 'https://signal.buddieszone.lk/mcp'
"""
    env = dict(os.environ, MEXC_MCP_OAUTH='1', MEXC_MCP_ENABLE_WRITES='0')
    # Match the allowed Host configured in the adapter.
    code = code.replace('TestClient(mcp.streamable_http_app())', "TestClient(mcp.streamable_http_app(), base_url='http://127.0.0.1:8769')")
    subprocess.run([sys.executable, '-c', code], env=env, check=True)
