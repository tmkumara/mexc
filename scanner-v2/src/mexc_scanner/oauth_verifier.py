"""Fail-closed OAuth verifier for the private MEXC resource."""
import asyncio
import jwt
from mcp.server.auth.provider import AccessToken

ISSUER = 'https://signal.buddieszone.lk'
RESOURCE = ISSUER + '/mcp'
CLIENT = '0nh5pm42eTfMAzAMRUdXCQ'
SUBJECT = 'qGCOZJXfb8KUps0Iiu6YpA'

class OAuthVerifier:
    def __init__(self):
        self.keys = jwt.PyJWKClient('http://127.0.0.1:9000/.well-known/jwks.json', timeout=3, lifespan=60)

    async def verify_token(self, token):
        if len(token) > 16384:
            return None
        try:
            return await asyncio.to_thread(self._verify, token)
        except Exception:
            return None

    def _verify(self, token):
        header = jwt.get_unverified_header(token)
        if header.get('alg') != 'ES256' or not header.get('kid'):
            return None
        key = self.keys.get_signing_key_from_jwt(token).key
        claims = jwt.decode(token, key, algorithms=['ES256'], issuer=ISSUER,
                            audience=RESOURCE, options={'require': ['exp', 'iss', 'aud', 'sub']})
        if claims.get('client_id') != CLIENT or claims['sub'] != SUBJECT:
            return None
        scope = claims.get('scope')
        if not isinstance(scope, str) or 'mexc:read' not in scope.split():
            return None
        return AccessToken(token=token, client_id=CLIENT, subject=SUBJECT,
                           scopes=scope.split(), expires_at=int(claims['exp']), resource=RESOURCE)