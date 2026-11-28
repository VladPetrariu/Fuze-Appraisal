"""The one error format: every error leaves the server as
{"error": {"code": "...", "message": "..."}}, with the HTTP status set by the code."""

from collections.abc import Sequence
from typing import Any, Literal

from fastapi.responses import JSONResponse

ErrorCode = Literal[
    "unreadable_screenshot",
    "invalid_input",
    "unauthorized",
    "rate_limited",
    "upstream_unavailable",
    "internal",
]

STATUS_BY_CODE: dict[str, int] = {
    "unreadable_screenshot": 422,
    "invalid_input": 422,
    "unauthorized": 401,
    "rate_limited": 429,
    "upstream_unavailable": 503,
    "internal": 500,
}


class ApiError(Exception):
    """Raise this anywhere in a request to answer with the error format.

    The message is shown to the person using the app, so write it for them.
    """

    def __init__(self, code: ErrorCode, message: str) -> None:
        if code not in STATUS_BY_CODE:
            raise ValueError(f"Unknown error code: {code}")
        super().__init__(message)
        self.code = code
        self.message = message

    @property
    def status_code(self) -> int:
        return STATUS_BY_CODE[self.code]


def error_response(code: str, message: str, status_code: int | None = None) -> JSONResponse:
    return JSONResponse(
        status_code=status_code or STATUS_BY_CODE[code],
        content={"error": {"code": code, "message": message}},
    )


# Where FastAPI says a value came from; the field name is what matters to the app.
_LOCATIONS = {"body", "query", "path", "header", "cookie"}


def describe_validation_errors(errors: Sequence[Any], prefix: str = "") -> str:
    """A short message naming the first bad field, e.g. "year: Input should be a valid integer"."""
    if not errors:
        return "The request isn't valid."
    first = errors[0]
    if first.get("type") == "json_invalid":
        return f"{prefix} isn't valid JSON." if prefix else "The request body isn't valid JSON."
    parts = [str(part) for part in first.get("loc", ()) if part not in _LOCATIONS]
    field = ".".join(([prefix] if prefix else []) + parts) or prefix or "request"
    return f"{field}: {first.get('msg', 'is not valid')}"
