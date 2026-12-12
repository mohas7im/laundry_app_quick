"""
"Sign in with Google" for the owner: OpenID Connect, authorization code flow with PKCE.

    start     new_flow() → a signed, short-lived cookie (state, nonce, PKCE verifier)
              → the browser goes to authorization_url()
    callback  unpack_flow(cookie); the `state` Google sends back must match
              → exchange_code() swaps the code for an ID token (server to server)
              → verify_id_token() checks Google's signature, issuer, audience, expiry and nonce

Who may sign in is decided in accounts/owner_access.py, not here.
Signature checks are PyJWT's (with `cryptography`); nothing here implements crypto itself.
Switched on by GOOGLE_OAUTH_CLIENT_ID, GOOGLE_OAUTH_CLIENT_SECRET and GOOGLE_OAUTH_REDIRECT_URI.
"""
import base64
import functools
import hashlib
import hmac
import http.client
import json
import secrets
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from urllib.parse import urlencode

import jwt
from django.conf import settings
from django.core import signing

AUTH_URL = 'https://accounts.google.com/o/oauth2/v2/auth'
TOKEN_URL = 'https://oauth2.googleapis.com/token'
JWKS_URL = 'https://www.googleapis.com/oauth2/v3/certs'
ISSUERS = ['https://accounts.google.com', 'accounts.google.com']
TIMEOUT_SECONDS = 10

FLOW_COOKIE = 'google_signin'
FLOW_COOKIE_PATH = '/api/auth/google/'
FLOW_MAX_AGE = 600  # seconds to finish the sign-in at Google
_FLOW_SALT = 'accounts.google.flow'


class GoogleSignInError(Exception):
    """The sign-in could not be completed or checked. The message is for the server log only."""


@dataclass(frozen=True)
class Config:
    client_id: str
    client_secret: str
    redirect_uri: str


def get_config() -> Config | None:
    """The Google settings, or None when any of the three is missing (the feature is then off)."""
    cfg = settings.GOOGLE_OAUTH
    config = Config(cfg.get('CLIENT_ID', ''), cfg.get('CLIENT_SECRET', ''), cfg.get('REDIRECT_URI', ''))
    return config if all(asdict(config).values()) else None


@dataclass(frozen=True)
class Flow:
    """What one sign-in attempt must remember between start and callback."""
    state: str     # sent to Google and back: proves the callback belongs to this browser
    nonce: str     # Google puts it in the ID token: proves the token was made for this attempt
    verifier: str  # PKCE: only the browser that started can finish


def new_flow() -> Flow:
    return Flow(secrets.token_urlsafe(32), secrets.token_urlsafe(32), secrets.token_urlsafe(64))


def pack_flow(flow: Flow) -> str:
    """The cookie value: signed with SECRET_KEY, so the browser cannot change it."""
    return signing.dumps(asdict(flow), salt=_FLOW_SALT)


def unpack_flow(value: str | None) -> Flow | None:
    """The flow from the cookie; None if missing, changed or older than FLOW_MAX_AGE."""
    if not value:
        return None
    try:
        data = signing.loads(value, salt=_FLOW_SALT, max_age=FLOW_MAX_AGE)
        return Flow(str(data['state']), str(data['nonce']), str(data['verifier']))
    except (signing.BadSignature, KeyError, TypeError):
        return None


def authorization_url(config: Config, flow: Flow) -> str:
    challenge = base64.urlsafe_b64encode(hashlib.sha256(flow.verifier.encode()).digest()).rstrip(b'=').decode()
    return f'{AUTH_URL}?' + urlencode({
        'client_id': config.client_id,
        'redirect_uri': config.redirect_uri,
        'response_type': 'code',
        'scope': 'openid email profile',
        'state': flow.state,
        'nonce': flow.nonce,
        'code_challenge': challenge,
        'code_challenge_method': 'S256',
        'prompt': 'select_account',
    })


def exchange_code(config: Config, code: str, verifier: str) -> str:
    """Swap the one-time code for Google's ID token. Returns the raw token (verify it next)."""
    body = urlencode({
        'grant_type': 'authorization_code',
        'code': code,
        'client_id': config.client_id,
        'client_secret': config.client_secret,
        'redirect_uri': config.redirect_uri,
        'code_verifier': verifier,
    }).encode()
    request = urllib.request.Request(  # fixed https address, never built from input
        TOKEN_URL, data=body, method='POST',
        headers={'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json'},
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            payload = json.load(response)
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ValueError) as exc:  # e.g. IncompleteRead
        # no detail from the reply: it could repeat the code or the client secret
        raise GoogleSignInError(f'Google token exchange failed ({type(exc).__name__}).') from None
    id_token = payload.get('id_token') if isinstance(payload, dict) else None
    if not isinstance(id_token, str) or not id_token:
        raise GoogleSignInError('Google sent no ID token.')
    return id_token


@functools.lru_cache(maxsize=1)
def _jwks_client() -> jwt.PyJWKClient:
    """Google's public signing keys, fetched when needed and cached by PyJWT."""
    return jwt.PyJWKClient(JWKS_URL, cache_keys=True, timeout=TIMEOUT_SECONDS)


def verify_id_token(config: Config, id_token: str, nonce: str) -> dict:
    """
    The token's claims, after checking that Google signed it (RS256), that it was issued
    by Google for this app (`iss`, `aud`), that it has not expired, and that it carries
    this attempt's nonce. Raises GoogleSignInError otherwise.
    """
    try:
        key = _jwks_client().get_signing_key_from_jwt(id_token)
        claims = jwt.decode(
            id_token, key.key, algorithms=['RS256'], audience=config.client_id, issuer=ISSUERS,
            options={'require': ['exp', 'iat', 'iss', 'aud', 'sub']},
        )
    except jwt.PyJWTError as exc:
        raise GoogleSignInError(f'Google ID token rejected ({type(exc).__name__}).') from None
    if not same(str(claims.get('nonce', '')), nonce):
        raise GoogleSignInError('Google ID token has the wrong nonce.')
    return claims


def same(received: str, expected: str) -> bool:
    """True when both are the same non-empty text (compared in constant time)."""
    return bool(expected) and hmac.compare_digest(received.encode(), expected.encode())
