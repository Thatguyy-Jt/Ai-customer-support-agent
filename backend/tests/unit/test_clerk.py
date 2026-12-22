"""Checking Clerk session tokens."""

import asyncio
import time
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from app.config import Settings
from app.security.clerk import InvalidTokenError, SignInUnavailableError
from tests.clerk import ISSUER, OTHER_KEY, make_token, make_verifier, public_keys, with_clerk

HMAC_KEY = "a-shared-secret-that-is-long-enough-for-hs256"


def now() -> int:
    return int(time.time())


def verify(settings: Settings, token: str) -> str:
    return asyncio.run(make_verifier(with_clerk(settings)).verify(token))


def test_a_valid_token_gives_the_user_id(offline_settings: Settings) -> None:
    assert verify(offline_settings, make_token("user_abc")) == "user_abc"
    # Within the tolerance for clocks that differ slightly.
    assert verify(offline_settings, make_token("user_abc", exp=now() - 1)) == "user_abc"


# Each token is built when its test runs. Built while pytest loads the file, the
# tokens expired before these tests ran in the full suite and failed for that reason.
@pytest.mark.parametrize(
    ("build", "reason"),
    [
        (lambda: "", "DecodeError"),
        (lambda: "not-a-token", "DecodeError"),
        (lambda: "a.b.c", "DecodeError"),
        (lambda: make_token(exp=now() - 60), "ExpiredSignatureError"),
        (lambda: make_token(exp=None), "MissingRequiredClaimError"),
        (lambda: make_token(nbf=now() + 600), "ImmatureSignatureError"),
        (lambda: make_token(nbf=None), "MissingRequiredClaimError"),
        (lambda: make_token(iss="https://other.clerk.accounts.dev"), "InvalidIssuerError"),
        (lambda: make_token(iss=None), "MissingRequiredClaimError"),
        (lambda: make_token(sub=None), "MissingRequiredClaimError"),
        (lambda: make_token(azp="https://evil.example"), "WrongSite"),
        (lambda: make_token(azp=None), "MissingRequiredClaimError"),
        (lambda: make_token(aud="another-service"), "InvalidAudienceError"),
        (lambda: make_token(sts="pending"), "PendingSession"),
        (lambda: make_token(key=OTHER_KEY), "InvalidSignatureError"),
        (lambda: make_token(key_id="ins_unknown"), "UnknownKey"),
        (lambda: make_token(key_id=None), "MissingKeyId"),
        (lambda: make_token(key=None, algorithm="none"), "InvalidAlgorithmError"),
        (lambda: make_token(key=HMAC_KEY, algorithm="HS256"), "InvalidAlgorithmError"),
        (lambda: make_token(algorithm="RS512"), "InvalidAlgorithmError"),
    ],
)
def test_other_tokens_are_refused(
    offline_settings: Settings, build: Callable[[], str], reason: str
) -> None:
    with pytest.raises(InvalidTokenError) as caught:
        verify(offline_settings, build())
    assert str(caught.value) == reason


def test_a_changed_token_is_refused(offline_settings: Settings) -> None:
    header, _, signature = make_token("user_abc").split(".")
    other_payload = make_token("user_xyz").split(".")[1]
    with pytest.raises(InvalidTokenError, match="InvalidSignatureError"):
        verify(offline_settings, f"{header}.{other_payload}.{signature}")


def test_nothing_is_accepted_without_an_issuer(offline_settings: Settings) -> None:
    async def run() -> None:
        with pytest.raises(SignInUnavailableError):
            await make_verifier(offline_settings).verify(make_token())

    asyncio.run(run())


class Clerk:
    """Serves keys, counts requests, and can be broken. ``now`` is a clock to move."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.calls = 0
        self.keys: Any = public_keys()
        self.failure: Exception | None = None

    def respond(self, request: httpx2.Request) -> httpx2.Response:
        self.calls += 1
        assert str(request.url) == f"{ISSUER}/.well-known/jwks.json"
        if self.failure:
            raise self.failure
        return httpx2.Response(200, json=self.keys)


def test_keys_are_kept_and_made_up_key_ids_do_not_flood_clerk(offline_settings: Settings) -> None:
    async def run() -> None:
        clerk = Clerk()
        verifier = make_verifier(
            with_clerk(offline_settings), clerk.respond, clock=lambda: clerk.now
        )
        await asyncio.gather(*(verifier.verify(make_token()) for _ in range(10)))
        assert clerk.calls == 1

        for i in range(10):
            with pytest.raises(InvalidTokenError):
                await verifier.verify(make_token(key_id=f"made_up_{i}"))
        assert clerk.calls == 1

        # A new signing key is picked up within a minute.
        clerk.keys = public_keys("ins_new", OTHER_KEY)
        clerk.now += 61
        assert await verifier.verify(make_token("user_new", OTHER_KEY, key_id="ins_new"))
        assert clerk.calls == 2

        clerk.now += 3601
        await verifier.verify(make_token("user_new", OTHER_KEY, key_id="ins_new"))
        assert clerk.calls == 3

    asyncio.run(run())


@pytest.mark.parametrize("bad", [{"keys": []}, {}, [], {"keys": [{"kty": "oct", "k": "x"}]}, None])
def test_unusable_keys_count_as_an_outage(offline_settings: Settings, bad: Any) -> None:
    async def run() -> None:
        clerk = Clerk()
        clerk.keys = bad
        verifier = make_verifier(with_clerk(offline_settings), clerk.respond)
        with pytest.raises(SignInUnavailableError):
            await verifier.verify(make_token())

    asyncio.run(run())


def test_sign_in_recovers_after_an_outage(offline_settings: Settings) -> None:
    async def run() -> None:
        clerk = Clerk()
        clerk.failure = httpx2.ConnectError("down")
        verifier = make_verifier(
            with_clerk(offline_settings), clerk.respond, clock=lambda: clerk.now
        )
        for _ in range(3):
            with pytest.raises(SignInUnavailableError):
                await verifier.verify(make_token())
        assert clerk.calls == 1

        clerk.failure = None
        clerk.now += 6
        assert await verifier.verify(make_token("user_back")) == "user_back"

    asyncio.run(run())
