"""Who is calling. A stub until #12 (Sign in with Apple) replaces the body of current_user
with session-token checks and adds POST /v1/auth/apple on a router without this dependency."""

from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .errors import ApiError
from .settings import Settings, get_settings

_bearer = HTTPBearer(auto_error=False)


def current_user(
    settings: Annotated[Settings, Depends(get_settings)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> str:
    """The caller's user ID. Every /v1 route depends on this."""
    if settings.AUTH_DISABLED:
        return "dev"
    if credentials is None:
        raise ApiError("unauthorized", "Sign in again.")
    # Until #12 lands there are no session tokens, so no token is valid yet.
    raise ApiError("unauthorized", "Sign in again.")
