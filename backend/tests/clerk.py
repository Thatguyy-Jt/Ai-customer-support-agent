"""Stands in for Clerk: signs tokens with a key made here and serves its public half."""

import json
import time
from collections.abc import Callable
from typing import Any

import httpx2
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from app.config import Settings
from app.security.clerk import ClerkVerifier

ISSUER = "https://test.clerk.accounts.dev"
SITE = "http://localhost:3000"
KEY_ID = "ins_test"
SIGNING_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def clerk_id(email: str) -> str:
    """The made-up Clerk user ID for a demo user."""
    return "user_" + "".join(char for char in email if char.isalnum())


def make_token(
    subject: str = "user_test",
    key: Any = SIGNING_KEY,
    algorithm: str = "RS256",
    key_id: str | None = KEY_ID,
    **changes: Any,
) -> str:
    """Sign a token. A claim set to None is left out."""
    now = int(time.time())
    claims = {
        "azp": SITE,
        "exp": now + 60,
        "iat": now,
        "iss": ISSUER,
        "nbf": now - 10,
        "sid": "sess_test",
        "sub": subject,
        "v": 2,
        **changes,
    }
    claims = {name: value for name, value in claims.items() if value is not None}
    return jwt.encode(claims, key, algorithm, headers={"kid": key_id} if key_id else None)


def signed_in(email: str) -> dict[str, str]:
    """The header that a demo user's browser would send."""
    return {"Authorization": f"Bearer {make_token(clerk_id(email))}"}


def public_keys(key_id: str = KEY_ID, key: Any = SIGNING_KEY) -> dict[str, Any]:
    public = json.loads(RSAAlgorithm.to_jwk(key.public_key()))
    return {"keys": [{**public, "kid": key_id, "alg": "RS256", "use": "sig"}]}


def with_clerk(settings: Settings, **changes: Any) -> Settings:
    return settings.model_copy(
        update={"clerk_issuer": ISSUER, "allowed_origins": (SITE,), **changes}
    )


def make_verifier(
    settings: Settings,
    respond: Callable[[httpx2.Request], httpx2.Response] | None = None,
    **options: Any,
) -> ClerkVerifier:
    transport = httpx2.MockTransport(
        respond or (lambda _: httpx2.Response(200, json=public_keys()))
    )
    return ClerkVerifier(settings, httpx2.AsyncClient(transport=transport), **options)
