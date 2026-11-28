"""Read a car ad's fields off screenshots with Claude (#6).

One read takes one to three screenshots of the same ad, in order. A Facebook Marketplace ad
usually takes two: the title, price and location at the top, and the mileage under Details
further down. Claude copies only what is printed: it never estimates a price, a mileage or a
year, and it never returns names, phone numbers or emails. Anything it can't read clearly comes
back empty, so the app's Details step asks the buyer instead of guessing.

Privacy: the images stay in memory for the length of the request. They are never written to disk
(see app/uploads.py) or logged, and neither is Claude's answer. The only log lines are the time
taken and which fields came back empty.
"""

import asyncio
import base64
import json
import logging
import math
import re
import time
from collections.abc import Sequence
from functools import lru_cache
from typing import Any, NamedTuple

import anthropic

from ..errors import ApiError
from ..schemas import ListingDetails
from ..settings import get_settings

logger = logging.getLogger("fuze.listing")

# With ANTHROPIC_LOG=debug the SDK logs every request body, and here that includes the image.
logging.getLogger("anthropic").setLevel(logging.INFO)

MODEL = "claude-opus-5-5"
# "medium" is the model's default. If "Reading the ad" feels slow, try "low" on this call only.
EFFORT = "medium"
# Thinking counts toward max_tokens. The answer itself is about 200 tokens.
MAX_TOKENS = 16000
# One deadline for the whole call, including the SDK's retries of overloaded or failed requests.
TIMEOUT_SECONDS = 30.0
# On a safety-classifier refusal, the API re-runs the request on its recommended fallback model.
FALLBACK_BETA = "server-side-fallback-2026-07-01"

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_SCREENSHOTS = 3
INVALID_SCREENSHOT = "Send a JPEG or PNG screenshot under 5 MB."
TOO_MANY_SCREENSHOTS = f"Send at most {MAX_SCREENSHOTS} screenshots of the ad."
UNREADABLE = "We couldn't read a car listing in that screenshot."
UNAVAILABLE = "Couldn't read the screenshot right now. Try again."

# The fields Claude fills in, in the order of the answer.
CLAUDE_FIELDS = (
    "year",
    "make",
    "model",
    "trim",
    "odometer",
    "odometerUnit",
    "askingPrice",
    "currency",
    "sellerType",
    "location",
)

_INT_OR_NULL = {"anyOf": [{"type": "integer"}, {"type": "null"}]}
_STRING_OR_NULL = {"anyOf": [{"type": "string"}, {"type": "null"}]}


def _one_of_or_null(*values: str) -> dict:
    return {"anyOf": [{"type": "string", "enum": list(values)}, {"type": "null"}]}


ANSWER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "isCarListing": {"type": "boolean"},
        "year": _INT_OR_NULL,
        "make": _STRING_OR_NULL,
        "model": _STRING_OR_NULL,
        "trim": _STRING_OR_NULL,
        "odometer": _INT_OR_NULL,
        "odometerUnit": _one_of_or_null("km", "mi"),
        "askingPrice": _INT_OR_NULL,
        "currency": _one_of_or_null("CAD", "USD"),
        "sellerType": _one_of_or_null("Private", "Dealer"),
        "location": _STRING_OR_NULL,
        "lowConfidence": {"type": "array", "items": {"type": "string", "enum": list(CLAUDE_FIELDS)}},
    },
    "required": ["isCarListing", *CLAUDE_FIELDS, "lowConfidence"],
    "additionalProperties": False,
}

INSTRUCTIONS = """\
The images should be one or more screenshots of the same ad for a used vehicle for sale \
(Facebook Marketplace, Craigslist, Kijiji, AutoTrader or similar), in order: for example the top \
of the ad, then its details further down. Copy the ad's details into the answer.

- Copy only what is printed in the screenshot. Never estimate a price, a mileage or a year. If a \
field isn't printed, or you can't read it, use null.
- Write numbers as whole numbers: "128k km" is 128000, "$8,400" is 8400.
- year, make and model as printed in the ad, e.g. 2014, "Ford", "Focus", with the usual \
capitalization of the make and model. trim is the trim or package printed after the model (e.g. \
"SE", "XLT", "Sport"), or null if none is printed.
- odometer is the mileage or odometer reading. odometerUnit is "km" or "mi" as printed next to \
it or anywhere else in the ad, or null if no unit is printed.
- askingPrice is the price the seller asks. currency is "CAD" or "USD" only when the ad shows \
which (e.g. "CA$", "C$", "US$"), otherwise null.
- sellerType is "Dealer" only when the ad says dealer or dealership or shows a business name, \
"Private" when a person is selling, otherwise null.
- location is the city and province or state as printed, e.g. "Kelowna, BC".
- Never return anyone's name, phone number or email, in any field.
- isCarListing is false when the images aren't a vehicle-for-sale listing. Then the other \
fields are null.
- lowConfidence lists the fields that were hard to read: blurry, cut off or ambiguous. Leave it \
empty when everything was clear."""

# Claude's field names, as the ListingDetails field each one fills.
_OUTPUT_FIELD = {
    "year": "year",
    "make": "make",
    "model": "model",
    "trim": "trim",
    "odometer": "kilometres",
    "odometerUnit": "kilometres",
    "askingPrice": "askingPrice",
    "sellerType": "seller",
    "location": "location",
    # "currency" fills nothing yet: v1 returns the printed price whatever the currency.
}

KM_PER_MILE = 1.609344

_EMAIL = re.compile(r"\S+@\S+\.\S+")
_PHONE = re.compile(r"\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}")


class Screenshot(NamedTuple):
    data: bytes
    media_type: str  # "image/jpeg" or "image/png"


@lru_cache
def _client() -> anthropic.AsyncAnthropic:
    return anthropic.AsyncAnthropic(api_key=get_settings().ANTHROPIC_API_KEY, timeout=TIMEOUT_SECONDS)


def _image_block(screenshot: Screenshot) -> dict:
    return {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": screenshot.media_type,
            "data": base64.standard_b64encode(screenshot.data).decode("ascii"),
        },
    }


async def read_listing(screenshots: Sequence[Screenshot]) -> ListingDetails:
    """Ask Claude to copy the ad's fields off one to three screenshots of the same ad, in order."""
    if not get_settings().ANTHROPIC_API_KEY:
        logger.error("Listing read: ANTHROPIC_API_KEY is not set")
        raise ApiError("upstream_unavailable", UNAVAILABLE)

    started = time.monotonic()
    try:
        async with asyncio.timeout(TIMEOUT_SECONDS):
            response = await _client().beta.messages.create(
                model=MODEL,
                max_tokens=MAX_TOKENS,
                betas=[FALLBACK_BETA],
                fallbacks="default",
                output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": ANSWER_SCHEMA}},
                messages=[
                    {
                        "role": "user",
                        "content": [*map(_image_block, screenshots), {"type": "text", "text": INSTRUCTIONS}],
                    }
                ],
            )
    except (TimeoutError, anthropic.AnthropicError) as exc:
        # The class, status and request ID say what went wrong. str(exc) can quote the API's reply.
        logger.warning(
            "Listing read failed after %.1f s: %s (status %s, request %s)",
            time.monotonic() - started,
            type(exc).__name__,
            getattr(exc, "status_code", None),
            getattr(exc, "request_id", None),
        )
        raise ApiError("upstream_unavailable", UNAVAILABLE) from None

    elapsed = time.monotonic() - started
    if response.stop_reason == "refusal":
        logger.info("Listing read in %.1f s: Claude declined the image", elapsed)
        raise ApiError("unreadable_screenshot", UNREADABLE)
    text = next((block.text for block in response.content if block.type == "text"), None)
    try:
        if response.stop_reason == "max_tokens" or text is None:
            raise ValueError(response.stop_reason)
        raw = json.loads(text)
        if not isinstance(raw, dict):
            raise ValueError("not an object")
    except ValueError:
        logger.warning("Listing read in %.1f s: no complete answer (stop reason %s)", elapsed, response.stop_reason)
        raise ApiError("upstream_unavailable", UNAVAILABLE) from None

    try:
        details = to_listing_details(raw)
    except ApiError:
        logger.info("Listing read in %.1f s: not a readable car listing", elapsed)
        raise
    fields = ("year", "make", "model", "trim", "kilometres", "askingPrice", "location")
    empty = [name for name in fields if getattr(details, name) in (None, "")]
    logger.info("Listing read in %.1f s; empty: %s", elapsed, ", ".join(empty) or "none")
    return details


def to_listing_details(raw: dict[str, Any]) -> ListingDetails:
    """Turn Claude's answer into the ListingDetails the app shows on its Details step.

    - Miles become km, rounded to the nearest 100 km. A number printed with no unit is taken as
      km, but marked low confidence, so it comes back empty.
    - Every field named in lowConfidence comes back empty: None for numbers, "" for strings, and
      the app's default "Private" for the seller.
    - Strings are never None. A string holding an email or phone number comes back "".
    - USD prices: v1 returns the printed number unchanged. The demo uses Canadian ads.

    Raises unreadable_screenshot when the image isn't a car listing, or when year, make, model
    and asking price all come back empty.
    """
    if raw.get("isCarListing") is not True:
        raise ApiError("unreadable_screenshot", UNREADABLE)

    low = {
        _OUTPUT_FIELD[name] for name in raw.get("lowConfidence") or () if isinstance(name, str) and name in _OUTPUT_FIELD
    }

    odometer = _whole_number(raw.get("odometer"))
    unit = raw.get("odometerUnit")
    kilometres = None
    if odometer is not None:
        if unit == "mi":
            kilometres = math.floor(odometer * KM_PER_MILE / 100 + 0.5) * 100
        else:
            kilometres = odometer
            if unit != "km":
                low.add("kilometres")

    year = _whole_number(raw.get("year"))
    if year is not None and not 1900 <= year <= 2100:
        year = None
    seller = raw.get("sellerType")

    details = ListingDetails(
        year=None if "year" in low else year,
        make="" if "make" in low else _text(raw.get("make")),
        model="" if "model" in low else _text(raw.get("model")),
        trim="" if "trim" in low else _text(raw.get("trim")),
        kilometres=None if "kilometres" in low else kilometres,
        askingPrice=None if "askingPrice" in low else _whole_number(raw.get("askingPrice")),
        seller=seller if seller in ("Private", "Dealer") and "seller" not in low else "Private",
        location="" if "location" in low else _text(raw.get("location")),
    )
    if details.year is None and not details.make and not details.model and details.askingPrice is None:
        raise ApiError("unreadable_screenshot", UNREADABLE)
    return details


def _whole_number(value: Any) -> int | None:
    """A non-negative whole number, or None. JSON booleans are not numbers here."""
    if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
        return None
    if isinstance(value, float) and not value.is_integer():
        return None
    return int(value)


def _text(value: Any) -> str:
    """The string with its whitespace tidied, or "" when it's missing or holds contact details."""
    if not isinstance(value, str):
        return ""
    text = " ".join(value.split())
    if _EMAIL.search(text) or _PHONE.search(text):
        return ""
    return text
