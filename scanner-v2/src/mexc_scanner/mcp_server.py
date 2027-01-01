"""Loopback-only MCP adapter. Public OAuth gateway is a separate acceptance gate."""
import json
import os
import urllib.error
import urllib.request
from mcp.server.fastmcp import FastMCP
from mcp.server.auth.middleware.auth_context import get_access_token

from mcp.server.auth.settings import AuthSettings
from mcp.server.transport_security import TransportSecuritySettings
from mexc_scanner.oauth_verifier import OAuthVerifier, ISSUER, RESOURCE

_oauth = os.environ.get('MEXC_MCP_OAUTH') == '1'
_options = {}
if _oauth:
    _options = dict(token_verifier=OAuthVerifier(),
                    auth=AuthSettings(issuer_url=ISSUER, resource_server_url=RESOURCE,
                                      required_scopes=['mexc:read'], validate_token_resource=True),
                    transport_security=TransportSecuritySettings(
                        enable_dns_rebinding_protection=True,
                        allowed_hosts=['signal.buddieszone.lk', '127.0.0.1:8769'],
                        allowed_origins=['https://signal.buddieszone.lk']))
mcp = FastMCP("MEXC Signal V2", host="127.0.0.1", port=8769,
              stateless_http=True, json_response=True, **_options)


def author_tool():
    """Omit obsolete authoring tools after cutover. The bridge enforces every POST too."""
    from pathlib import Path
    from . import code_review
    if code_review.enabled(Path('/var/lib/mexc-scanner-v2')):
        return lambda fn: fn
    return mcp.tool()


def bridge(path, body=None):
    token = os.environ['MEXC_AI_READ_TOKEN' if body is None else 'MEXC_AI_REVIEW_TOKEN']
    request = urllib.request.Request(
        'http://127.0.0.1:8767' + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'},
        method='GET' if body is None else 'POST')
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        with exc:
            try:
                payload = json.loads(exc.read(4096))
                code = payload.get('code')
            except (ValueError, AttributeError, OSError):
                code = None
        from .ai_bridge import ERROR_CODES
        if not isinstance(code, str) or code not in {*ERROR_CODES.values(), 'DATA_UNAVAILABLE', 'INVALID_REQUEST', 'SIGNAL_NOT_FOUND'}:
            code = 'DATA_UNAVAILABLE'
        raise ValueError(f'{code} (HTTP {exc.code})') from None
    except (OSError, ValueError):
        raise ValueError('DATA_UNAVAILABLE') from None


@mcp.tool()
def get_health() -> dict:
    """Check scanner bridge health."""
    return bridge('/health')


@mcp.tool()
def get_market_context() -> dict:
    """Read current market regime and coverage."""
    return bridge('/v1/market')


@mcp.tool()
def get_pattern_paper_status() -> dict:
    """Read simulated Pattern First events, counts and delivery status, not actual trades."""
    return bridge('/v1/pattern-paper')


@mcp.tool()
def get_candidates() -> dict:
    """Read scanner plans under new_signals and the snapshot digest. Only fresh plans can be reviewed."""
    return bridge('/v1/candidates/compact')


@mcp.tool()
def get_monthly_report() -> dict:
    """Read bridge report, subject to available ledger coverage."""
    return bridge('/v1/report')


def require_review_permission():
    if not _oauth or os.environ.get('MEXC_MCP_ENABLE_WRITES') != '1':
        raise PermissionError('MCP writes disabled pending acceptance')
    token = get_access_token()
    if token is None or not {'mexc:read', 'mexc:review'}.issubset(token.scopes):
        raise PermissionError('Review scope required')


@mcp.tool()
def submit_ai_review(snapshot: str, signal_id: str, decision: str, reason: str) -> dict:
    """Review an exact get_candidates plan. APPROVE queues a research alert; WATCH and REJECT are silent. No orders."""
    if decision not in {'APPROVE', 'REJECT', 'WATCH'} or not 1 <= len(reason.strip()) <= 2000:
        raise ValueError('Invalid review')
    require_review_permission()
    return bridge('/v1/reviews', dict(snapshot=snapshot, signal_id=signal_id, decision=decision, reason=reason))


@mcp.tool()
def get_symbol_context(symbol: str) -> dict:
    """Read eligible symbol completed 4H candles and technical evidence."""
    import re
    if not re.fullmatch(r'[A-Z0-9_]{1,64}',symbol): raise ValueError('invalid symbol')
    return bridge('/v1/symbol/'+symbol)

@mcp.tool()
def get_contract_risk(symbol: str) -> dict:
    """Read available contract specifications; not a verified liquidation quote."""
    import re
    if not re.fullmatch(r'[A-Z0-9_]{1,64}',symbol): raise ValueError('invalid symbol')
    return bridge('/v1/risk/'+symbol)

@author_tool()
def submit_ai_signal(snapshot: str, symbol: str, direction: str, entry: str, stop: str, targets: list[str], reason: str) -> dict:
    """Persist an AI-authored hypothetical research plan and queue Telegram. No orders."""
    require_review_permission()
    return bridge('/v1/ai-signals',dict(snapshot=snapshot,symbol=symbol,direction=direction,entry=entry,stop=stop,targets=targets,reason=reason))

@mcp.tool()
def get_signal_delivery(signal_id: str) -> dict:
    """Read confirmed research signal registration and persisted Telegram delivery metadata."""
    import re
    if not re.fullmatch(r'[a-f0-9]{64}', signal_id):
        raise ValueError('invalid signal identity')
    return bridge('/v1/signal-delivery/' + signal_id)


@mcp.tool()
def get_full_market_overview(compact: bool = False) -> dict:
    """Read all ranked candidates, alerts and market summaries in one snapshot."""
    return bridge('/v2.3/overview' if compact else '/v1/overview')

@mcp.tool()
def get_pattern_first_screen(snapshot: str, offset: int = 0) -> dict:
    """Read one page of an optional shadow screen, never approval or a trading signal.
    Use the current overview snapshot, follow next_offset and pin the same report_id.
    A missing report is incomplete evidence, never a zero-match result."""
    import re
    if not re.fullmatch(r'[a-f0-9]{64}', snapshot) or not 0 <= offset <= 100000:
        raise ValueError('invalid screen request')
    return bridge(f'/v1/pattern-shadow/{snapshot}/{offset}')


@mcp.tool()
def get_batch_symbol_context(symbols: list[str], snapshot: str) -> dict:
    """Read up to six eligible symbols with candles and contract risk from one snapshot."""
    import re
    if not 1 <= len(symbols) <= 6 or len(set(symbols)) != len(symbols) or not all(re.fullmatch(r'[A-Z0-9_]{1,64}', s) for s in symbols) or not re.fullmatch(r'[a-f0-9]{64}', snapshot):
        raise ValueError('invalid batch request')
    return bridge('/v1/batch/'+snapshot+'/'+','.join(symbols))

def require_pending_read():
    token = get_access_token()
    if not _oauth or token is None or 'mexc:read' not in token.scopes:
        raise PermissionError('Read scope required')


@author_tool()
def submit_pending_setup(request_id: str, snapshot: str, symbol: str, direction: str,
                         category: str, entry_low: str, entry_high: str, rule: dict,
                         invalidation: str, expires: int, reason: str,
                         targets: list[str] | None = None, direct_stop: str | None = None) -> dict:
    """Register a 4H setup (Unix expiry). Explicit direct_stop + 3 targets opts into
    a rule-only Telegram research alert on a valid 15M close in the entry zone.
    Omit direct_stop for legacy AI review. No orders or exchange fills."""
    require_review_permission()
    data = dict(request_id=request_id, snapshot=snapshot, symbol=symbol, direction=direction,
                category=category, entry_low=entry_low, entry_high=entry_high, rule=rule,
                invalidation=invalidation, expires=expires, reason=reason, targets=targets or [])
    if direct_stop is not None:
        data["direct_stop"] = direct_stop
    return bridge('/v1/pending', data)


@mcp.tool()
def get_pending_setups(state: str = 'active', limit: int = 20, offset: int = 0) -> dict:
    """List pending setups, confirmation events, delivery status and monitoring health."""
    from urllib.parse import urlencode
    require_pending_read()
    return bridge('/v1/pending?' + urlencode(dict(state=state, limit=limit, offset=offset)))


@mcp.tool()
def get_pending_setup_context(setup_id: str) -> dict:
    """Read current 15M evidence, 4H context and an evidence ID when eligible."""
    from .pending_revalidation import check_id
    require_pending_read()
    check_id(setup_id)
    return bridge('/v1/pending/' + setup_id)


@author_tool()
def resolve_pending_setup(setup_id: str, decision: str, reason: str, event_id: str,
                          evidence_id: str | None = None, signal: dict | None = None) -> dict:
    """Approve with a fresh evidence ID and AI-authored plan, reject, or continue."""
    from .pending_revalidation import check_id
    require_review_permission()
    check_id(setup_id)
    return bridge('/v1/pending/' + setup_id, dict(decision=decision, reason=reason,
                  event_id=event_id, evidence_id=evidence_id, signal=signal))


if __name__ == '__main__':
    mcp.run(transport='streamable-http')
