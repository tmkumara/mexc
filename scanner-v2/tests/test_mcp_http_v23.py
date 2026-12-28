"""Exercise streamable HTTP framing and the production OAuth verifier."""
import importlib
import json
import time
from types import SimpleNamespace

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from mexc_scanner import mcp_server, oauth_verifier


@pytest.mark.asyncio
async def test_streamable_http_auth_and_protocol(monkeypatch):
    key = ec.generate_private_key(ec.SECP256R1())
    verifier = oauth_verifier
    calls = []

    def token(scope, expires):
        return jwt.encode(
            dict(iss=verifier.ISSUER, aud=verifier.RESOURCE, sub=verifier.SUBJECT,
                 client_id=verifier.CLIENT, exp=expires, scope=scope),
            key, algorithm='ES256', headers={'kid': 'local-fixture'},
        )

    def bridge(path, body=None):
        calls.append((path, body))
        return {'path': path, 'data': 'x' * 100_000}

    try:
        with monkeypatch.context() as patch:
            patch.setenv('MEXC_MCP_OAUTH', '1')
            patch.delenv('MEXC_MCP_ENABLE_WRITES', raising=False)
            patch.setattr(jwt.PyJWKClient, 'get_signing_key_from_jwt',
                          lambda *_: SimpleNamespace(key=key.public_key()))
            adapter = importlib.reload(mcp_server)
            patch.setattr(adapter, 'bridge', bridge)
            app = adapter.mcp.streamable_http_app()
            async with adapter.mcp.session_manager.run(), httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url='http://127.0.0.1:8769',
            ) as client:
                now = int(time.time())
                read = token('mexc:read', now + 60)
                review = token('mexc:read mexc:review', now + 60)
                headers = {'Accept': 'application/json, text/event-stream'}

                async def send(method, params=None, access=read, extra=None):
                    request = dict(jsonrpc='2.0', id=1, method=method)
                    if params is not None:
                        request['params'] = params
                    auth = {'Authorization': f'Bearer {access}'} if access else {}
                    return await client.post('/mcp', json=request, headers=headers | auth | (extra or {}))

                for invalid in (None, 'invalid', token('mexc:read', now - 60)):
                    assert (await send('tools/list', access=invalid)).status_code == 401
                initialization = await send('initialize', dict(
                    protocolVersion='2025-03-26', capabilities={},
                    clientInfo={'name': 'local-fixture', 'version': '1'},
                ))
                assert initialization.status_code == 200
                version = initialization.json()['result']['protocolVersion']
                protocol = {'MCP-Protocol-Version': version}
                listing = await send('tools/list', extra=protocol)
                assert 'get_health' in {item['name'] for item in listing.json()['result']['tools']}
                assert (await send('tools/list', extra={'Accept': 'text/plain'})).status_code == 406
                assert (await send('tools/list', extra={'MCP-Protocol-Version': 'unsupported'})).status_code == 400
                for _ in range(2):
                    response = await send('tools/call', {'name': 'get_health', 'arguments': {}}, extra=protocol)
                    assert response.status_code == 200
                    result = response.json()['result']
                    assert not result.get('isError'), result['content'][0]['text'][:200]
                    assert json.loads(result['content'][0]['text'])['data'] == 'x' * 100_000
                write = dict(name='submit_ai_review', arguments=dict(
                    snapshot='local', signal_id='local', decision='WATCH', reason='fixture'))
                assert (await send('tools/call', write, access=review)).json()['result']['isError']
                patch.setenv('MEXC_MCP_ENABLE_WRITES', '1')
                assert (await send('tools/call', write)).json()['result']['isError']
                assert not (await send('tools/call', write, access=review)).json()['result'].get('isError')
                assert [item[0] for item in calls] == ['/health', '/health', '/v1/reviews']
    finally:
        importlib.reload(mcp_server)
