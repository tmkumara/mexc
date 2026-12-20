import asyncio
import time
import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from types import SimpleNamespace
from mexc_scanner.oauth_verifier import OAuthVerifier, ISSUER, RESOURCE, CLIENT, SUBJECT


def test_oauth_validation():
    key = ec.generate_private_key(ec.SECP256R1())
    verifier = OAuthVerifier()
    verifier.keys = SimpleNamespace(get_signing_key_from_jwt=lambda _: SimpleNamespace(key=key.public_key()))
    claims = dict(iss=ISSUER, aud=RESOURCE, sub=SUBJECT, client_id=CLIENT,
                  scope='mexc:read', exp=int(time.time()) + 300)
    def verify(changes):
        token = jwt.encode(dict(claims, **changes), key, algorithm='ES256', headers={'kid':'test'})
        return asyncio.run(verifier.verify_token(token))
    assert verify({}).resource == RESOURCE
    for changes in [dict(aud='https://wrong.example'), dict(iss='https://wrong.example'),
                    dict(sub='wrong'), dict(client_id='wrong'), dict(scope='mexc:review'),
                    dict(exp=1)]:
        assert verify(changes) is None
    assert asyncio.run(verifier.verify_token('invalid')) is None