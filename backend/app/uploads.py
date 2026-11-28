"""Keep uploads in memory. #46 says screenshots and photos are processed in memory and never
stored on the server.

By default Starlette parses each multipart file part into a SpooledTemporaryFile, which moves to
a temp file on disk once the part passes 1 MB. A phone screenshot usually passes 1 MB. Two guards
keep every accepted upload in RAM:

- The spool size is raised to the largest body any limited route accepts.
- UploadSizeLimit reads a limited route's body into memory and refuses it once it passes the
  route's limit, so an oversized upload is never parsed or spooled.

Each upload route (the listing screenshots, #9's walk-around photos) has its path in
BODY_LIMITS. A new one gets the same protection by adding its path there.
"""

from starlette.formparsers import MultiPartParser
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .errors import error_response
from .services import condition, listing

# The multipart framing (boundaries and part headers) around a file is well under 64 KB.
FRAMING_BYTES = 64 * 1024
# Room for the appraisal's `check` field: Starlette's own cap on a plain form field.
CHECK_FIELD_BYTES = 1024 * 1024

# Each limited route maps to (largest body in bytes, message for a body over the limit).
# The file-size limits themselves are checked again in the route, after parsing.
BODY_LIMITS: dict[str, tuple[int, str]] = {
    "/v1/listing/read": (
        listing.MAX_SCREENSHOTS * listing.MAX_IMAGE_BYTES + FRAMING_BYTES,
        listing.INVALID_SCREENSHOT,
    ),
    "/v1/appraisal": (
        condition.MAX_PHOTOS * condition.MAX_PHOTO_BYTES + CHECK_FIELD_BYTES + FRAMING_BYTES,
        condition.INVALID_PHOTO,
    ),
}

MultiPartParser.spool_max_size = max(limit for limit, _ in BODY_LIMITS.values())

_JPEG = "image/jpeg"
_PNG = "image/png"


def image_media_type(declared: str | None, data: bytes) -> str | None:
    """Returns "image/jpeg" or "image/png" when the part says it's a JPEG or PNG and its bytes are
    one. Otherwise None. The bytes decide which of the two it is, so Claude never gets a
    mislabelled image."""
    if (declared or "").split(";")[0].strip().lower() not in (_JPEG, _PNG):
        return None
    if data.startswith(b"\xff\xd8\xff"):
        return _JPEG
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return _PNG
    return None


class UploadSizeLimit:
    """ASGI middleware. For a path in BODY_LIMITS it reads the body into memory and answers 422
    invalid_input once the body passes the limit, before the multipart parser sees any of it.
    Other paths pass straight through."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        rule = BODY_LIMITS.get(scope["path"]) if scope["type"] == "http" else None
        if rule is None:
            await self.app(scope, receive, send)
            return
        limit, message = rule

        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > limit:
            await error_response("invalid_input", message)(scope, receive, send)
            return

        body = bytearray()
        while True:
            event = await receive()
            if event["type"] != "http.request":  # the client went away mid-upload
                return
            body += event.get("body", b"")
            if len(body) > limit:
                await error_response("invalid_input", message)(scope, receive, send)
                return
            if not event.get("more_body", False):
                break

        replayed = False

        async def replay() -> Message:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, replay, send)
