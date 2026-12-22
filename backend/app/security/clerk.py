"""Checks Clerk session tokens. A verified token is the only way to sign in."""

import asyncio
import logging
from collections.abc import Callable
from time import monotonic
from typing import Any

import httpx2
import jwt

from app.config import Settings

logger = logging.getLogger(__name__)

KEY_LIFETIME_SECONDS = 3600.0
# Limits how often made-up key IDs, or an outage at Clerk, can cause another fetch.
UNKNOWN_KEY_PAUSE_SECONDS = 60.0
FAILED_FETCH_PAUSE_SECONDS = 5.0
FETCH_TIMEOUT_SECONDS = 5.0
CLOCK_TOLERANCE_SECONDS = 5


class InvalidTokenError(Exception):
    """The token cannot be trusted. The message names the kind of problem only."""


class SignInUnavailableError(RuntimeError):
    """Tokens cannot be checked: Clerk is not configured or cannot be reached."""


class SigningKeys:
    """Clerk's public keys, fetched when needed and kept for an hour."""

    def __init__(
        self,
        issuer: str,
        client: httpx2.AsyncClient,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._url = f"{issuer}/.well-known/jwks.json"
        self._client = client
        self._clock = clock
        self._keys: dict[str, Any] = {}
        self._fetched_at: float | None = None
        self._tried_at: float | None = None
        self._last_try_failed = False
        self._lock = asyncio.Lock()

    async def get(self, key_id: str) -> Any | None:
        """Return the key, or None if Clerk does not have it."""
        if self._fresh() and key_id in self._keys:
            return self._keys[key_id]
        async with self._lock:
            # Another request may have fetched the keys while this one waited.
            if not (self._fresh() and key_id in self._keys) and self._may_fetch():
                await self._fetch()
            if not self._fresh() or (key_id not in self._keys and self._last_try_failed):
                raise SignInUnavailableError
            return self._keys.get(key_id)

    def _fresh(self) -> bool:
        return (
            self._fetched_at is not None and self._clock() - self._fetched_at < KEY_LIFETIME_SECONDS
        )

    def _may_fetch(self) -> bool:
        if self._tried_at is None:
            return True
        pause = UNKNOWN_KEY_PAUSE_SECONDS if self._fresh() else FAILED_FETCH_PAUSE_SECONDS
        return self._clock() - self._tried_at >= pause

    async def _fetch(self) -> None:
        self._tried_at = self._clock()
        self._last_try_failed = True
        try:
            async with asyncio.timeout(FETCH_TIMEOUT_SECONDS):
                response = await self._client.get(self._url)
            response.raise_for_status()
            keys = {
                key.key_id: key.key
                for key in jwt.PyJWKSet.from_dict(response.json()).keys
                if key.key_id and key.key_type == "RSA"
            }
        # The content comes from outside, so it can be malformed in many ways.
        except (
            httpx2.HTTPError,
            jwt.PyJWTError,
            TimeoutError,
            ValueError,
            TypeError,
            AttributeError,
            KeyError,
        ) as exc:
            self._log_failure(type(exc).__name__)
            return
        if not keys:
            self._log_failure("NoUsableKeys")
            return
        self._keys = keys
        self._fetched_at = self._clock()
        self._last_try_failed = False

    def _log_failure(self, kind: str) -> None:
        logger.error("Could not fetch Clerk's signing keys", extra={"fields": {"reason": kind}})


class ClerkVerifier:
    def __init__(
        self,
        settings: Settings,
        client: httpx2.AsyncClient | None = None,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._issuer = settings.clerk_issuer
        self._origins = settings.allowed_origins
        self._client = client or httpx2.AsyncClient(timeout=FETCH_TIMEOUT_SECONDS)
        self._keys = SigningKeys(self._issuer, self._client, clock) if self._issuer else None

    async def verify(self, token: str) -> str:
        """Return the Clerk user ID that the token proves."""
        if self._keys is None:
            raise SignInUnavailableError
        try:
            key_id = jwt.get_unverified_header(token).get("kid")
            if not isinstance(key_id, str):
                raise InvalidTokenError("MissingKeyId")
            key = await self._keys.get(key_id)
            if key is None:
                raise InvalidTokenError("UnknownKey")
            claims = jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                issuer=self._issuer,
                leeway=CLOCK_TOLERANCE_SECONDS,
                options={"require": ["exp", "nbf", "iss", "sub", "azp"]},
            )
        except jwt.PyJWTError as exc:
            raise InvalidTokenError(type(exc).__name__) from None
        if claims["azp"] not in self._origins:
            raise InvalidTokenError("WrongSite")
        if claims.get("sts") == "pending":
            raise InvalidTokenError("PendingSession")
        user_id: str = claims["sub"]
        return user_id

    async def close(self) -> None:
        await self._client.aclose()
