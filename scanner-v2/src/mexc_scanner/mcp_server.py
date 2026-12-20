"""Loopback-only MCP adapter. Public OAuth gateway is a separate acceptance gate."""
import json
import os
import urllib.request
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("MEXC Signal V2", host="127.0.0.1", port=8769,
              stateless_http=True, json_response=True)


def bridge(path, body=None):
    token = os.environ['MEXC_AI_READ_TOKEN' if body is None else 'MEXC_AI_REVIEW_TOKEN']
    request = urllib.request.Request(
        'http://127.0.0.1:8767' + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'},
        method='GET' if body is None else 'POST')
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.load(response)


@mcp.tool()
def get_health() -> dict:
    """Check scanner bridge health."""
    return bridge('/health')


@mcp.tool()
def get_market_context() -> dict:
    """Read current market regime and coverage."""
    return bridge('/v1/market')


@mcp.tool()
def get_candidates() -> dict:
    """Read current candidate snapshot; do not treat patterns as approved trades."""
    return bridge('/v1/candidates')


@mcp.tool()
def get_monthly_report() -> dict:
    """Read bridge report, subject to available ledger coverage."""
    return bridge('/v1/report')


@mcp.tool()
def submit_ai_review(snapshot: str, signal_id: str, decision: str, reason: str) -> dict:
    """Submit an immutable review through the existing risk gate. No order execution."""
    if decision not in {'APPROVE', 'REJECT', 'WATCH'} or not 1 <= len(reason.strip()) <= 2000:
        raise ValueError('Invalid review')
    if not os.environ.get('MEXC_MCP_ENABLE_WRITES') == '1':
        raise PermissionError('MCP writes disabled pending acceptance')
    return bridge('/v1/reviews', dict(snapshot=snapshot, signal_id=signal_id, decision=decision, reason=reason))


if __name__ == '__main__':
    mcp.run(transport='streamable-http')
