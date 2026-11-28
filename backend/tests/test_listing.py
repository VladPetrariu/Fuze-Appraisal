"""The screenshot reader (#6): the mapping from Claude's answer, the Claude call, and the route.

No test calls Claude: the call goes to a fake client that records what it was sent.
"""

import asyncio
import base64
import json
import logging
import tempfile
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
from fastapi.testclient import TestClient
from starlette.formparsers import MultiPartParser

from app.errors import ApiError
from app.main import app
from app.schemas import ListingDetails
from app.services import listing
from app.settings import Settings, get_settings
from app.uploads import BODY_LIMITS

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
MB = 1024 * 1024

FOCUS = {
    "isCarListing": True,
    "year": 2014,
    "make": "Ford",
    "model": "Focus",
    "trim": "SE",
    "odometer": 128000,
    "odometerUnit": "km",
    "askingPrice": 8400,
    "currency": "CAD",
    "sellerType": "Private",
    "location": "Kelowna, BC",
    "lowConfidence": [],
}


def answer(**changes) -> dict:
    return {**FOCUS, **changes}


def assert_unreadable(raw: dict) -> None:
    with pytest.raises(ApiError) as caught:
        listing.to_listing_details(raw)
    assert caught.value.code == "unreadable_screenshot"
    assert caught.value.status_code == 422


# to_listing_details


def test_a_clear_answer_maps_field_for_field():
    assert listing.to_listing_details(FOCUS) == ListingDetails(
        year=2014,
        make="Ford",
        model="Focus",
        trim="SE",
        kilometres=128000,
        askingPrice=8400,
        seller="Private",
        location="Kelowna, BC",
    )


def test_miles_become_km_rounded_to_the_nearest_100():
    assert listing.to_listing_details(answer(odometer=80000, odometerUnit="mi")).kilometres == 128700
    assert listing.to_listing_details(answer(odometer=62137, odometerUnit="mi")).kilometres == 100000
    assert listing.to_listing_details(answer(odometer=31, odometerUnit="mi")).kilometres == 0


def test_a_number_with_no_unit_comes_back_empty():
    details = listing.to_listing_details(answer(odometerUnit=None))
    assert details.kilometres is None
    assert details.year == 2014 and details.askingPrice == 8400


def test_low_confidence_empties_the_field():
    details = listing.to_listing_details(answer(lowConfidence=["askingPrice", "trim"]))
    assert details.askingPrice is None
    assert details.trim == ""
    assert details.year == 2014 and details.make == "Ford" and details.kilometres == 128000

    details = listing.to_listing_details(answer(lowConfidence=["year", "odometer", "location"]))
    assert details.year is None and details.kilometres is None and details.location == ""
    assert listing.to_listing_details(answer(lowConfidence=["odometerUnit"])).kilometres is None


def test_a_hard_to_read_currency_keeps_the_price():
    assert listing.to_listing_details(answer(currency=None, lowConfidence=["currency"])).askingPrice == 8400


def test_missing_strings_become_empty_strings():
    raw = answer(make=None, trim=None, location=None)
    del raw["model"]
    details = listing.to_listing_details(raw)
    assert (details.make, details.model, details.trim, details.location) == ("", "", "", "")
    assert details.model_dump(mode="json")["make"] == ""


def test_seller_defaults_to_private():
    assert listing.to_listing_details(answer(sellerType=None)).seller == "Private"
    assert listing.to_listing_details(answer(sellerType="Dealer")).seller == "Dealer"
    assert listing.to_listing_details(answer(sellerType="Dealer", lowConfidence=["sellerType"])).seller == "Private"


def test_usd_prices_come_back_as_printed():
    assert listing.to_listing_details(answer(askingPrice=6200, currency="USD")).askingPrice == 6200


def test_not_a_car_listing_is_unreadable():
    assert_unreadable(answer(isCarListing=False))
    assert_unreadable({"isCarListing": False, **{name: None for name in listing.CLAUDE_FIELDS}, "lowConfidence": []})


def test_nothing_useful_read_is_unreadable():
    assert_unreadable(answer(year=None, make=None, model=None, askingPrice=None))
    assert_unreadable(answer(lowConfidence=["year", "make", "model", "askingPrice"]))


def test_one_useful_field_is_enough():
    details = listing.to_listing_details(answer(year=None, make=None, model=None, lowConfidence=[]))
    assert details.askingPrice == 8400


def test_contact_details_never_come_back():
    details = listing.to_listing_details(answer(location="Call 250-555-0199", trim="email me at jo@example.com"))
    assert details.location == "" and details.trim == ""


def test_odd_numbers_come_back_empty():
    details = listing.to_listing_details(answer(year=True, odometer=-5, askingPrice=8400.5))
    assert details.year is None and details.kilometres is None and details.askingPrice is None
    assert listing.to_listing_details(answer(year=214)).year is None
    assert listing.to_listing_details(answer(odometer=128000.0)).kilometres == 128000


# The Claude call, against a fake client


class FakeClaude:
    """Stands in for AsyncAnthropic: records the request and answers with `reply`."""

    def __init__(self, reply=None, error: Exception | None = None, delay: float = 0.0):
        self.reply = reply
        self.error = error
        self.delay = delay
        self.sent: dict | None = None
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    async def create(self, **kwargs):
        self.sent = kwargs
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return self.reply


def reply(raw: dict | None = None, stop_reason: str = "end_turn", text: str | None = None):
    content = [SimpleNamespace(type="thinking", thinking="")]
    if raw is not None or text is not None:
        content.append(SimpleNamespace(type="text", text=text if text is not None else json.dumps(raw)))
    return SimpleNamespace(stop_reason=stop_reason, content=content)


@pytest.fixture
def claude(monkeypatch):
    """Installs a fake Claude and a test API key. Set .reply or .error on what it returns."""
    fake = FakeClaude(reply=reply(FOCUS))
    monkeypatch.setattr(listing, "_client", lambda: fake)
    monkeypatch.setattr(listing, "get_settings", lambda: Settings(_env_file=None, ANTHROPIC_API_KEY="test-key"))
    return fake


def read(*screenshots: listing.Screenshot) -> ListingDetails:
    return asyncio.run(listing.read_listing(screenshots or [listing.Screenshot(PNG, "image/png")]))


def assert_api_error(code: str) -> None:
    with pytest.raises(ApiError) as caught:
        read()
    assert caught.value.code == code


def image_block(data: bytes, media_type: str) -> dict:
    return {
        "type": "image",
        "source": {"type": "base64", "media_type": media_type, "data": base64.standard_b64encode(data).decode()},
    }


def test_sends_one_opus_call_with_the_image_then_the_instructions(claude):
    assert read(listing.Screenshot(JPEG, "image/jpeg")) == listing.to_listing_details(FOCUS)

    sent = claude.sent
    assert sent["model"] == "claude-opus-5-5"
    assert sent["output_config"]["format"] == {"type": "json_schema", "schema": listing.ANSWER_SCHEMA}
    assert sent["output_config"]["effort"] == listing.EFFORT
    [message] = sent["messages"]
    assert message["role"] == "user"
    assert message["content"] == [image_block(JPEG, "image/jpeg"), {"type": "text", "text": listing.INSTRUCTIONS}]


def test_sends_every_screenshot_of_the_ad_in_order_before_the_instructions(claude):
    read(listing.Screenshot(PNG, "image/png"), listing.Screenshot(JPEG, "image/jpeg"))
    [message] = claude.sent["messages"]
    assert message["content"] == [
        image_block(PNG, "image/png"),
        image_block(JPEG, "image/jpeg"),
        {"type": "text", "text": listing.INSTRUCTIONS},
    ]


def test_the_answer_schema_lists_every_field_as_required():
    schema = listing.ANSWER_SCHEMA
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(schema["properties"]) == {"isCarListing", "lowConfidence", *listing.CLAUDE_FIELDS}


def test_a_timeout_is_upstream_unavailable(claude, monkeypatch):
    monkeypatch.setattr(listing, "TIMEOUT_SECONDS", 0.01)
    claude.delay = 1.0
    assert_api_error("upstream_unavailable")


@pytest.mark.parametrize(
    "error",
    [
        anthropic.APITimeoutError(request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages")),
        anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages")),
        anthropic.InternalServerError(
            "overloaded",
            response=httpx2.Response(529, request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages")),
            body=None,
        ),
    ],
    ids=["timeout", "connection", "status"],
)
def test_an_api_error_is_upstream_unavailable(claude, error):
    claude.error = error
    assert_api_error("upstream_unavailable")


def test_no_api_key_is_upstream_unavailable_without_a_call(claude, monkeypatch):
    monkeypatch.setattr(listing, "get_settings", lambda: Settings(_env_file=None, ANTHROPIC_API_KEY=""))
    assert_api_error("upstream_unavailable")
    assert claude.sent is None


def test_a_refusal_is_unreadable(claude):
    claude.reply = reply(stop_reason="refusal")
    assert_api_error("unreadable_screenshot")


def test_a_cut_off_or_broken_answer_is_upstream_unavailable(claude):
    claude.reply = reply(text='{"isCarListing": tr', stop_reason="max_tokens")
    assert_api_error("upstream_unavailable")
    claude.reply = reply(text="not json")
    assert_api_error("upstream_unavailable")
    claude.reply = reply()
    assert_api_error("upstream_unavailable")


def test_logs_hold_only_timing_and_empty_fields(claude, caplog):
    claude.reply = reply(answer(trim=None, lowConfidence=["odometer"]))
    with caplog.at_level(logging.DEBUG):
        read()
        claude.reply = reply(answer(isCarListing=False))
        assert_api_error("unreadable_screenshot")
    logged = caplog.text
    assert "empty: trim, kilometres" in logged
    for private in ("Kelowna", "Ford", "Focus", "8400", base64.standard_b64encode(PNG).decode()[:12]):
        assert private not in logged


# The route


@pytest.fixture
def client():
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None, AUTH_DISABLED=True)
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()


@pytest.fixture
def reader(monkeypatch):
    """Replaces the Claude call. Records what the route passed it."""
    calls = []

    async def fake(screenshots) -> ListingDetails:
        calls.append(list(screenshots))
        return listing.to_listing_details(FOCUS)

    monkeypatch.setattr(listing, "read_listing", fake)
    return calls


def upload(client: TestClient, data: bytes, content_type: str = "image/png", name: str = "ad.png"):
    return client.post("/v1/listing/read", files={"screenshot": (name, data, content_type)})


def assert_invalid_input(response) -> None:
    assert response.status_code == 422, response.text
    assert response.json() == {"error": {"code": "invalid_input", "message": listing.INVALID_SCREENSHOT}}


def upload_many(client: TestClient, *images: tuple[bytes, str]):
    files = [("screenshot", (f"ad{i}", data, content_type)) for i, (data, content_type) in enumerate(images)]
    return client.post("/v1/listing/read", files=files)


def test_reads_a_png_or_jpeg(client, reader):
    response = upload(client, PNG)
    assert response.status_code == 200
    assert response.json() == listing.to_listing_details(FOCUS).model_dump(mode="json")
    assert upload(client, JPEG, "image/jpeg", "ad.jpg").status_code == 200
    assert reader == [[(PNG, "image/png")], [(JPEG, "image/jpeg")]]


def test_reads_up_to_three_screenshots_of_one_ad_in_order(client, reader):
    assert upload_many(client, (PNG, "image/png"), (JPEG, "image/jpeg")).status_code == 200
    assert upload_many(client, (PNG, "image/png"), (PNG, "image/png"), (JPEG, "image/jpeg")).status_code == 200
    assert reader == [
        [(PNG, "image/png"), (JPEG, "image/jpeg")],
        [(PNG, "image/png"), (PNG, "image/png"), (JPEG, "image/jpeg")],
    ]


def test_four_screenshots_are_invalid_input(client, reader):
    response = upload_many(client, *[(PNG, "image/png")] * 4)
    assert response.status_code == 422
    assert response.json() == {"error": {"code": "invalid_input", "message": listing.TOO_MANY_SCREENSHOTS}}
    assert reader == []


def test_one_bad_screenshot_among_several_is_invalid_input(client, reader):
    assert_invalid_input(upload_many(client, (PNG, "image/png"), (b"just some notes", "text/plain")))
    assert reader == []


def test_the_bytes_decide_between_jpeg_and_png(client, reader):
    assert upload(client, JPEG, "image/png").status_code == 200
    assert reader == [[(JPEG, "image/jpeg")]]


def test_a_6_mb_upload_is_invalid_input(client, reader):
    assert_invalid_input(upload(client, PNG + b"\x00" * (6 * MB)))
    assert reader == []


def test_a_body_over_the_limit_is_refused_before_it_is_parsed(client, reader, monkeypatch):
    async def parse(self):
        raise AssertionError("the oversized body reached the multipart parser")

    monkeypatch.setattr(MultiPartParser, "parse", parse)
    assert_invalid_input(upload(client, PNG + b"\x00" * (16 * MB)))
    assert reader == []


def test_a_body_over_the_limit_without_a_length_is_invalid_input(client, reader, monkeypatch):
    async def parse(self):
        raise AssertionError("the oversized body reached the multipart parser")

    def chunks():
        yield b'--x\r\nContent-Disposition: form-data; name="screenshot"; filename="ad.png"\r\n'
        yield b"Content-Type: image/png\r\n\r\n" + PNG
        for _ in range(16):
            yield b"\x00" * MB
        yield b"\r\n--x--\r\n"

    monkeypatch.setattr(MultiPartParser, "parse", parse)
    response = client.post(
        "/v1/listing/read", content=chunks(), headers={"Content-Type": "multipart/form-data; boundary=x"}
    )
    assert_invalid_input(response)
    assert reader == []


def test_just_over_5_mb_is_invalid_input(client, reader):
    image = PNG + b"\x00" * (listing.MAX_IMAGE_BYTES + 1 - len(PNG))
    assert_invalid_input(upload(client, image))
    assert reader == []


def test_a_file_that_isnt_jpeg_or_png_is_invalid_input(client, reader):
    assert_invalid_input(upload(client, b"just some notes", "text/plain", "notes.txt"))
    assert_invalid_input(upload(client, PNG, "text/plain", "notes.txt"))
    assert_invalid_input(upload(client, b"\x00\x00\x00\x18ftypheic" + b"\x00" * 64, "image/heic", "ad.heic"))
    assert_invalid_input(upload(client, b"\x00\x00\x00\x18ftypheic" + b"\x00" * 64, "image/png"))
    assert_invalid_input(upload(client, b"", "image/png"))
    assert reader == []


def test_big_screenshots_never_touch_the_disk(client, reader, monkeypatch):
    def rollover(self):
        raise AssertionError("an upload was moved to a temp file on disk")

    monkeypatch.setattr(tempfile.SpooledTemporaryFile, "rollover", rollover)
    image = PNG + b"\x00" * (listing.MAX_IMAGE_BYTES - len(PNG))
    assert upload(client, image).status_code == 200
    assert upload_many(client, *[(image, "image/png")] * listing.MAX_SCREENSHOTS).status_code == 200
    assert reader == [[(image, "image/png")], [(image, "image/png")] * listing.MAX_SCREENSHOTS]


def test_the_body_limit_leaves_room_for_three_5_mb_files():
    limit, _ = BODY_LIMITS["/v1/listing/read"]
    most = listing.MAX_SCREENSHOTS * listing.MAX_IMAGE_BYTES
    assert most < limit < most + MB


def test_an_unreadable_screenshot_is_422(client, monkeypatch):
    async def unreadable(screenshots) -> ListingDetails:
        return listing.to_listing_details(answer(isCarListing=False))

    monkeypatch.setattr(listing, "read_listing", unreadable)
    response = upload(client, PNG)
    assert response.status_code == 422
    assert response.json() == {"error": {"code": "unreadable_screenshot", "message": listing.UNREADABLE}}
