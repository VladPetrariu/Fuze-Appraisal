"""POST /v1/auth/apple (#12): Apple's identity token in, a session token out.

The only /v1 route without current_user, since it's how the app gets a token. It checks Apple's
token for real even while AUTH_DISABLED=1, so the app can sign in before sign-in is switched on.
"""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from .. import auth
from ..settings import Settings, get_settings

router = APIRouter(prefix="/v1/auth")


class AppleSignIn(BaseModel):
    """What the app sends: the identity token from Sign in with Apple, as a string."""

    identityToken: str


class SessionToken(BaseModel):
    """What the app gets back and sends as `Authorization: Bearer <token>` from then on."""

    token: str


@router.post("/apple", response_model=SessionToken)
def sign_in_with_apple(body: AppleSignIn, settings: Annotated[Settings, Depends(get_settings)]) -> SessionToken:
    """Swap a Sign in with Apple identity token for a session token that lasts 30 days.

    401 unauthorized when Apple's signature, the issuer, the audience (the app's bundle ID) or
    the expiry doesn't check out. 503 upstream_unavailable when Apple's keys can't be fetched.
    500 internal when the server has no SESSION_SECRET. A plain `def`: PyJWT fetches Apple's keys
    with a blocking call, so FastAPI runs this in its thread pool.
    """
    auth.session_secret(settings)  # 500 before anything else when SESSION_SECRET isn't set
    user_id = auth.verify_apple_token(body.identityToken, settings)
    return SessionToken(token=auth.issue_session_token(user_id, settings))
