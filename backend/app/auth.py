"""Who is calling, and how many checks they have left today (#12).

The app signs in with Apple and sends Apple's identity token to POST /v1/auth/apple once
(app/routers/auth.py). The server checks it against Apple's published keys and answers with a
session token of its own, which the app sends as `Authorization: Bearer <token>` on every other
/v1 call. Apple's identity tokens last minutes; session tokens last SESSION_DAYS days.

Every /v1 route depends on current_user. The daily caps are counted in this process's memory,
so they start over whenever the server restarts (every deploy).
"""

import logging
import threading
import time
from datetime import date, datetime, timezone
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .errors import ApiError
from .settings import Settings, get_settings

logger = logging.getLogger("fuze.auth")

APPLE_ISSUER = "https://appleid.apple.com"
APPLE_KEYS_URL = "https://appleid.apple.com/auth/keys"
# Apple rotates its keys rarely. A token signed with a key we haven't seen makes PyJWKClient
# fetch the list again, at most once every 30 s (its cooldown).
APPLE_KEYS_LIFESPAN_SECONDS = 24 * 60 * 60
APPLE_KEYS_TIMEOUT_SECONDS = 10

SESSION_DAYS = 30
SESSION_ALGORITHM = "HS256"
# secrets.token_urlsafe(32) gives 43 characters. Anything shorter than 32 is refused.
MIN_SECRET_LENGTH = 32
# For a phone whose clock is a little off.
LEEWAY_SECONDS = 60

# A day starts at midnight in Kelowna, where the team and the judges are.
try:
    DAY_ZONE = ZoneInfo("America/Vancouver")
except ZoneInfoNotFoundError:  # no time zone data on the host
    DAY_ZONE = timezone.utc
# Listing reads and prechecks call Claude too. They share a looser cap of this many per check.
LOOKUPS_PER_CHECK = 5

SIGN_IN_AGAIN = "Sign in again."
APPLE_REFUSED = "Apple didn't confirm this sign-in. Try again."
NOT_SET_UP = "Sign-in isn't set up on the server yet."


# Session tokens


def session_secret(settings: Settings) -> str:
    """SESSION_SECRET, or 500 internal when it's missing or too short to be safe."""
    secret = settings.SESSION_SECRET
    if len(secret) < MIN_SECRET_LENGTH:
        logger.error("SESSION_SECRET is missing or shorter than %d characters, so no one can sign in", MIN_SECRET_LENGTH)
        raise ApiError("internal", NOT_SET_UP)
    return secret


def issue_session_token(user_id: str, settings: Settings, now: float | None = None) -> str:
    """An HS256 JWT for this user, signed with SESSION_SECRET: claims sub, iat and exp."""
    issued_at = int(time.time() if now is None else now)
    claims = {"sub": user_id, "iat": issued_at, "exp": issued_at + SESSION_DAYS * 24 * 60 * 60}
    return jwt.encode(claims, session_secret(settings), algorithm=SESSION_ALGORITHM)


def session_user(token: str, settings: Settings) -> str:
    """The user ID in a session token this server issued, or 401 unauthorized."""
    secret = session_secret(settings)
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=[SESSION_ALGORITHM],
            options={"require": ["sub", "iat", "exp"]},
            leeway=LEEWAY_SECONDS,
        )
    except jwt.PyJWTError:
        raise ApiError("unauthorized", SIGN_IN_AGAIN) from None
    return claims["sub"]


_bearer = HTTPBearer(auto_error=False)


def current_user(
    settings: Annotated[Settings, Depends(get_settings)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> str:
    """The caller's user ID (Apple's `sub`). Every /v1 route depends on this, except
    POST /v1/auth/apple. With AUTH_DISABLED=1 everyone is "dev" and no token is checked."""
    if settings.AUTH_DISABLED:
        return "dev"
    session_secret(settings)
    if credentials is None:  # no Authorization header, or not a Bearer one
        raise ApiError("unauthorized", SIGN_IN_AGAIN)
    return session_user(credentials.credentials, settings)


CurrentUser = Annotated[str, Depends(current_user)]


# Apple identity tokens

_apple_keys_client: jwt.PyJWKClient | None = None
_apple_keys_lock = threading.Lock()


def _apple_keys() -> jwt.PyJWKClient:
    """One shared client, which keeps Apple's key list for a day."""
    global _apple_keys_client
    with _apple_keys_lock:
        if _apple_keys_client is None:
            _apple_keys_client = jwt.PyJWKClient(
                APPLE_KEYS_URL,
                cache_jwk_set=True,
                lifespan=APPLE_KEYS_LIFESPAN_SECONDS,
                timeout=APPLE_KEYS_TIMEOUT_SECONDS,
            )
        return _apple_keys_client


def verify_apple_token(identity_token: str, settings: Settings) -> str:
    """Apple's user ID (`sub`) from a Sign in with Apple identity token.

    Checks the RS256 signature against Apple's published keys, the issuer, the audience (our
    bundle ID, APPLE_BUNDLE_ID) and the expiry. Any failed check is 401 unauthorized; Apple's key
    list being out of reach is 503 upstream_unavailable. Logs why a token was refused, never the
    token or what's in it.
    """
    try:
        signing_key = _apple_keys().get_signing_key_from_jwt(identity_token)
    except jwt.PyJWKClientConnectionError:
        logger.warning("Couldn't fetch Apple's sign-in keys from %s", APPLE_KEYS_URL)
        raise ApiError("upstream_unavailable", "Couldn't reach Apple to check the sign-in. Try again.") from None
    except jwt.PyJWTError as exc:  # not a JWT at all, or signed with a key Apple doesn't publish
        logger.info("Refused an Apple token: %s", exc)
        raise ApiError("unauthorized", APPLE_REFUSED) from None
    try:
        claims = jwt.decode(
            identity_token,
            signing_key.key,
            algorithms=["RS256"],
            audience=settings.APPLE_BUNDLE_ID,
            issuer=APPLE_ISSUER,
            options={"require": ["iss", "aud", "exp", "iat", "sub"]},
            leeway=LEEWAY_SECONDS,
        )
    except jwt.PyJWTError as exc:  # bad signature, wrong issuer or audience, expired
        logger.info("Refused an Apple token: %s", exc)
        raise ApiError("unauthorized", APPLE_REFUSED) from None
    user_id = claims["sub"]
    if not isinstance(user_id, str) or not user_id:
        logger.info("Refused an Apple token: no user ID")
        raise ApiError("unauthorized", APPLE_REFUSED)
    return user_id


# Daily caps


def today() -> date:
    """Today's date in Kelowna, which is when the counts start over."""
    return datetime.now(DAY_ZONE).date()


class DailyCounter:
    """Calls per person for one day, in memory. Only today's counts are kept: nothing else about
    anyone is stored."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._day: date | None = None
        self._counts: dict[str, int] = {}

    def take(self, user_id: str, limit: int, day: date) -> bool:
        """Counts one call and returns True, or returns False when `limit` are used up."""
        with self._lock:
            if day != self._day:
                self._day, self._counts = day, {}
            used = self._counts.get(user_id, 0)
            if used >= limit:
                return False
            self._counts[user_id] = used + 1
            return True

    def used(self, user_id: str, day: date) -> int:
        with self._lock:
            return self._counts.get(user_id, 0) if day == self._day else 0

    def clear(self) -> None:
        with self._lock:
            self._day, self._counts = None, {}


appraisals = DailyCounter()
lookups = DailyCounter()


def appraisal_allowance(user_id: CurrentUser, settings: Annotated[Settings, Depends(get_settings)]) -> None:
    """Counts one of today's MAX_CHECKS_PER_DAY appraisals, or 429 rate_limited once they're used.
    Every POST /v1/appraisal that gets past sign-in counts, even one that turns out to be invalid."""
    limit = settings.MAX_CHECKS_PER_DAY
    if not appraisals.take(user_id, limit, today()):
        raise ApiError("rate_limited", f"You've used today's checks ({limit} a day). Try again tomorrow.")


def lookup_allowance(user_id: CurrentUser, settings: Annotated[Settings, Depends(get_settings)]) -> None:
    """The same for listing reads and prechecks together: LOOKUPS_PER_CHECK per check
    (100 a day with the default 20 checks)."""
    limit = settings.MAX_CHECKS_PER_DAY * LOOKUPS_PER_CHECK
    if not lookups.take(user_id, limit, today()):
        raise ApiError("rate_limited", f"You've used today's listing reads and price checks ({limit} a day). Try again tomorrow.")
