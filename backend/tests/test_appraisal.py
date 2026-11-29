"""POST /v1/appraisal, GET /v1/appraisal/{jobId} and the report (#9), with NHTSA, the price
model and Claude faked. No test here calls the network. Run from backend/: `pytest`.
"""

import asyncio
import json
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import anthropic
import httpx2
import pytest
from fastapi.testclient import TestClient

from app import sample_data, schemas
from app.main import app
from app.schemas import CarCheck, ComplaintSummary, PriceRange
from app.services import appraisal, condition, pricing, safety, similar, tradein, vin
from app.services import precheck as precheck_service
from app.settings import Settings, get_settings

MB = 1024 * 1024
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
DEMO_VIN = "1FADP3F26EL999999"  # MockData.demoVIN: made up, with a valid check digit
WRONG_DIGIT_VIN = "1FADP3F27EL999999"  # one character changed, in position 9
MODELS_SWIFT = Path(__file__).resolve().parents[2] / "ios" / "FuzeAppraisals" / "Models" / "Models.swift"

FOCUS = {"year": 2014, "make": "Ford", "model": "Focus", "trim": "SE", "kilometres": 128000,
         "askingPrice": 8400, "seller": "Private", "location": "Kelowna, BC"}
PRECHECK = sample_data.focus_precheck.model_dump(mode="json")
CHECK = {"id": "E621E1F8-C36C-495A-93FC-0C247A3E6E5F", "createdAt": "2026-11-28T17:00:00Z",
         "listing": FOCUS, "step": 7, "precheck": PRECHECK, "vin": DEMO_VIN, "photosTaken": 0}
REPRICED = PriceRange(p10=5_200, p25=6_000, p50=6_500, p75=7_100, p90=7_800)

GOOD_GRADING = {
    "photosShowACar": True,
    "condition": "Good",
    "odometer": {"value": 128_140, "unit": "km"},
    "findings": [{
        "shot": "Front left tire",
        "title": "Look closely at the front left tire",
        "detail": "Your photo shows wear on the inside edge. Check the other three, and ask when the alignment was last done.",
    }],
    "modelTest": {"title": "Test the transmission", "detail": "Pull away gently from a stop, then drive in slow traffic."},
}


class FakeMessages:
    """Stands in for client.beta.messages: answers with `answer`, or raises `error`."""

    def __init__(self, answer=None, error=None, stop_reason="end_turn", delay=0.0):
        self.answer, self.error, self.stop_reason, self.delay = answer, error, stop_reason, delay
        self.gate: threading.Event | None = None
        self.calls: list[dict] = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.gate is not None:
            await asyncio.to_thread(self.gate.wait, 5)
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error is not None:
            raise self.error
        text = self.answer if isinstance(self.answer, str) else json.dumps(self.answer)
        return SimpleNamespace(stop_reason=self.stop_reason, content=[SimpleNamespace(type="text", text=text)])


@pytest.fixture(autouse=True)
def fresh_store():
    appraisal.jobs.clear()
    yield
    for job in appraisal.jobs.values():
        if job.task is not None and not job.task.done():
            job.task.cancel()
    appraisal.jobs.clear()


@pytest.fixture
def claude(monkeypatch):
    """A fake Claude with a key set. Set .answer, .error or .stop_reason before calling."""
    messages = FakeMessages(answer=GOOD_GRADING)
    fake = SimpleNamespace(beta=SimpleNamespace(messages=messages))
    monkeypatch.setattr(condition, "_client", lambda: fake)
    monkeypatch.setattr(condition, "get_settings", lambda: Settings(_env_file=None, ANTHROPIC_API_KEY="test-key"))
    return messages


@pytest.fixture
def decodes(monkeypatch):
    """vPIC faked: the demo VIN decodes as a 2014 FORD Focus. Set .year or .make to change it,
    or .answer = None for vPIC being down. .calls holds (vin, save) for each lookup."""
    state = SimpleNamespace(year=2014, make="FORD", answer=True, calls=[])

    async def decode_vin(number, *, refresh=False, save=True):
        state.calls.append((number, save))
        if state.answer is None:
            return None
        return safety.VinDecode(make=state.make, model="Focus", model_year=state.year, trim="SE",
                                body_class="Sedan", error_code="0", error_text="")

    monkeypatch.setattr(safety, "decode_vin", decode_vin)
    return state


@pytest.fixture
def repricing(monkeypatch):
    """The price model faked: the sample range at the ad's kilometres, REPRICED at any other.
    .calls holds the kilometres of each call."""
    calls: list[int] = []

    def predict_range(listing):
        calls.append(listing.kilometres)
        return sample_data.focus_precheck.range if listing.kilometres == FOCUS["kilometres"] else REPRICED

    monkeypatch.setattr(pricing, "predict_range", predict_range)
    return calls


@pytest.fixture
def client(sample_sources, decodes, repricing):
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None, AUTH_DISABLED=True)
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def check_with(**changes) -> dict:
    listing = {**FOCUS, **changes.pop("listing", {})}
    return {**CHECK, "listing": listing, **changes}


def post(client, check=None, photos=None, files=None) -> "httpx2.Response":
    parts = files if files is not None else [
        (f"photo{index}", (f"photo{index}.jpg", data, "image/jpeg")) for index, data in (photos or {}).items()
    ]
    return client.post("/v1/appraisal", data={"check": json.dumps(check or CHECK)}, files=parts or None)


def wait_for(client, job_id: str, seconds: float = 5.0) -> dict:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        body = client.get(f"/v1/appraisal/{job_id}").json()
        if body["status"] in ("done", "failed"):
            return body
        time.sleep(0.01)
    raise AssertionError("the job didn't finish")


def appraise(client, check=None, photos=None) -> dict:
    response = post(client, check, photos)
    assert response.status_code == 202, response.text
    return wait_for(client, response.json()["jobId"])


def report_of(client, check=None, photos=None) -> dict:
    body = appraise(client, check, photos)
    assert body["status"] == "done", body
    assert body["error"] is None
    return body["report"]


def all_photos() -> dict[int, bytes]:
    return {index: JPEG for index in range(8)}


def assert_invalid_input(response, *words: str) -> str:
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "invalid_input"
    for word in words:
        assert word in error["message"]
    return error["message"]


def titles(report: dict) -> list[str]:
    return [item["title"] for item in report["checks"]]


# The VIN check digit, ported from VINValidator.swift


@pytest.mark.parametrize("number", [DEMO_VIN, "2HGFC2F50GH999999", "4S4BSAAC4F3999999", "1fadp3f26el999999",
                                    "1FA-DP3F26 EL999999"])
def test_mockdatas_vins_are_valid(number):
    assert vin.is_valid(number)


@pytest.mark.parametrize("number", [WRONG_DIGIT_VIN, "1FADP3F26EL999998", "1FADP3F26EL99999", "1FADP3F26EL9999999",
                                    "1FADP3F26EI999999", "1FADP3F26EO999999", "1FADQ3F26EL999999", ""])
def test_a_changed_short_or_long_vin_is_not_valid(number):
    assert not vin.is_valid(number)


def test_check_digit_is_x_for_a_remainder_of_10():
    assert vin.check_digit("11111111111111111") == "1"
    assert vin.check_digit("1M8GDM9AXKP042788") == "X"  # the classic worked example
    assert vin.is_valid("1M8GDM9AXKP042788")


def test_every_single_character_change_in_the_demo_vin_breaks_it_or_moves_the_digit():
    # Changing one character other than the check digit itself always changes the sum,
    # except when the new value is the same (e.g. "A" and "J" are both 1) or the weight is 0.
    broken = 0
    for position in range(17):
        for character in "0123456789ABCDEFGHJKLMNPRSTUVWXYZ":
            changed = DEMO_VIN[:position] + character + DEMO_VIN[position + 1:]
            if changed != DEMO_VIN and not vin.is_valid(changed):
                broken += 1
    assert broken > 400


# POST /v1/appraisal: validation


def test_answers_202_with_a_uuid4_job_id_straight_away(client, claude):
    claude.gate = threading.Event()
    started = time.monotonic()
    response = post(client, photos=all_photos())
    assert response.status_code == 202, response.text
    assert time.monotonic() - started < 1.0
    assert set(response.json()) == {"jobId"}
    assert UUID(response.json()["jobId"]).version == 4
    claude.gate.set()


@pytest.mark.parametrize("field, word", [("year", "year"), ("make", "make"), ("model", "model"),
                                         ("kilometres", "kilometres"), ("askingPrice", "asking price")])
def test_each_missing_listing_field_is_named(client, field, word):
    listing = {key: value for key, value in FOCUS.items() if key != field}
    assert_invalid_input(post(client, {**CHECK, "listing": listing}), word, "appraise")
    assert appraisal.jobs == {}


def test_every_missing_field_is_named_at_once(client):
    message = assert_invalid_input(post(client, check_with(listing={"make": " ", "askingPrice": None})))
    assert message == "Add the make and asking price to appraise this car."


def test_an_impossible_year_or_kilometres_is_invalid_input(client):
    assert_invalid_input(post(client, check_with(listing={"year": 1850})), "1850")
    assert_invalid_input(post(client, check_with(listing={"kilometres": 9_000_000})))


def test_a_bad_check_is_invalid_input(client):
    assert_invalid_input(client.post("/v1/appraisal", data={"check": "not json"}), "check")
    assert_invalid_input(client.post("/v1/appraisal", data={"check": "{}"}), "check.")


def test_a_photo_that_isnt_jpeg_or_png_is_invalid_input(client):
    files = [("photo0", ("photo0.heic", b"\x00\x00\x00\x18ftypheic" + b"\x00" * 64, "image/heic"))]
    assert_invalid_input(post(client, files=files), "JPEG")
    files = [("photo0", ("photo0.jpg", b"just some notes", "image/jpeg"))]
    assert_invalid_input(post(client, files=files), "JPEG")


def test_a_photo_over_5_mb_is_invalid_input(client):
    big = JPEG + b"\x00" * (condition.MAX_PHOTO_BYTES + 1 - len(JPEG))
    assert_invalid_input(post(client, photos={0: big}), "5 MB")


def test_more_than_eight_photos_is_invalid_input(client):
    files = [(f"photo{i}", (f"{i}.jpg", JPEG, "image/jpeg")) for i in range(8)]
    files.append(("photo0", ("again.jpg", JPEG, "image/jpeg")))
    assert_invalid_input(post(client, files=files), "at most 8")
    files = [("photo0", ("a.jpg", JPEG, "image/jpeg")), ("photo0", ("b.jpg", JPEG, "image/jpeg"))]
    assert_invalid_input(post(client, files=files), "at most 8")


def test_eight_5_mb_photos_never_touch_the_disk(client, claude, monkeypatch):
    def rollover(self):
        raise AssertionError("a photo was moved to a temp file on disk")

    monkeypatch.setattr(tempfile.SpooledTemporaryFile, "rollover", rollover)
    big = JPEG + b"\x00" * (condition.MAX_PHOTO_BYTES - len(JPEG))
    body = appraise(client, photos={index: big for index in range(8)})
    assert body["status"] == "done"
    sent = [block for block in claude.calls[0]["messages"][0]["content"] if block["type"] == "image"]
    assert len(sent) == 8


# GET /v1/appraisal/{jobId}: the job


def test_get_shows_running_then_done(client, claude):
    claude.gate = threading.Event()
    job_id = post(client, photos=all_photos()).json()["jobId"]
    deadline = time.monotonic() + 2
    while client.get(f"/v1/appraisal/{job_id}").json()["status"] == "queued" and time.monotonic() < deadline:
        time.sleep(0.01)
    running = client.get(f"/v1/appraisal/{job_id}").json()
    assert running == {"status": "running", "report": None, "error": None}
    claude.gate.set()
    done = wait_for(client, job_id)
    assert done["status"] == "done"
    schemas.Report.model_validate(done["report"])


def test_an_unknown_job_is_404_invalid_input(client):
    response = client.get("/v1/appraisal/0b9ec1b4-6e5e-4d36-9a0c-1df1ad1c62a1")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "invalid_input"


def test_jobs_older_than_30_minutes_are_gone(client, claude, monkeypatch):
    now = [1_000.0]
    monkeypatch.setattr(appraisal, "clock", lambda: now[0])
    job_id = post(client).json()["jobId"]
    assert wait_for(client, job_id)["status"] == "done"
    now[0] += 29 * 60
    assert client.get(f"/v1/appraisal/{job_id}").status_code == 200
    now[0] += 61
    assert client.get(f"/v1/appraisal/{job_id}").status_code == 404
    assert appraisal.jobs == {}


def test_photos_are_dropped_when_the_job_ends(client, claude):
    job_id = UUID(post(client, photos=all_photos()).json()["jobId"])
    wait_for(client, str(job_id))
    assert appraisal.jobs[job_id].photos is None


def test_photos_are_dropped_when_the_job_fails(client, claude):
    claude.error = anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com"))
    job_id = UUID(post(client, photos=all_photos()).json()["jobId"])
    assert wait_for(client, str(job_id))["status"] == "failed"
    assert appraisal.jobs[job_id].photos is None


@pytest.mark.parametrize("error", [
    anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com")),
    anthropic.InternalServerError("overloaded", response=httpx2.Response(529, request=httpx2.Request("POST", "https://x")), body=None),
])
def test_claude_failing_fails_the_job_with_upstream_unavailable(client, claude, error):
    claude.error = error
    body = appraise(client, photos=all_photos())
    assert body == {"status": "failed", "report": None,
                    "error": {"code": "upstream_unavailable", "message": "Couldn't grade the photos. Try again."}}


def test_claude_timing_out_fails_the_job(client, claude, monkeypatch):
    monkeypatch.setattr(condition, "TIMEOUT_SECONDS", 0.05)
    claude.delay = 1.0
    body = appraise(client, photos=all_photos())
    assert body["status"] == "failed"
    assert body["error"]["code"] == "upstream_unavailable"


@pytest.mark.parametrize("stop_reason, answer", [("max_tokens", GOOD_GRADING), ("refusal", "{}"), ("end_turn", "not json")])
def test_an_incomplete_answer_fails_the_job(client, claude, stop_reason, answer):
    claude.stop_reason, claude.answer = stop_reason, answer
    assert appraise(client, photos=all_photos())["error"]["code"] == "upstream_unavailable"


def test_no_api_key_fails_the_job_without_a_call(client, claude, monkeypatch):
    monkeypatch.setattr(condition, "get_settings", lambda: Settings(_env_file=None, ANTHROPIC_API_KEY=""))
    assert appraise(client, photos=all_photos())["error"]["code"] == "upstream_unavailable"
    assert claude.calls == []


def test_an_unexpected_error_fails_the_job_as_internal(client, claude, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(appraisal, "checks", broken)
    body = appraise(client)
    assert body["status"] == "failed"
    assert body["error"]["code"] == "internal"
    assert "boom" not in body["error"]["message"]


# The report


def test_a_clean_check_gets_the_p25_offer_and_the_ranges(client, claude):
    report = report_of(client, photos=all_photos())
    sample = sample_data.focus_precheck.range
    assert report["offer"] == min(sample.p25, FOCUS["askingPrice"])
    assert (report["privateLow"], report["privateHigh"]) == (sample.p25, sample.p75)
    # The trade-in model (#27) at "Good", below the private range; retraining it can change these.
    assert (report["tradeInLow"], report["tradeInHigh"]) == (4_400, 5_800)
    assert report["condition"] == "Good"
    assert report["redFlag"] is None
    # Real results from comps.parquet at the sample's P50; retraining #5 can change them.
    assert report["similarCars"] == [
        "2012 Subaru Impreza · about $8,500", "2013 Honda Fit · about $8,500", "2013 Hyundai Accent · about $8,100"]
    assert titles(report) == ["VIN matches the ad", "Odometer matches the ad", "12 recalls on this model"]
    assert report["checks"][1]["detail"] == "Photo reads 128,140 km"
    assert [item["state"] for item in report["checks"]] == ["passed", "passed", "warning"]


def test_similar_cars_failing_never_fails_the_report(client, claude, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(similar, "similar_cars", broken)
    report = report_of(client, photos=all_photos())
    assert report["similarCars"] == []
    assert report["offer"] is not None


def test_trade_in_failing_never_fails_the_report(client, claude, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(tradein, "trade_in_estimate", broken)
    report = report_of(client, photos=all_photos())
    assert (report["tradeInLow"], report["tradeInHigh"]) == (5_900, 6_700)  # MockData's factors
    assert report["offer"] is not None


def test_a_car_the_trade_in_model_cant_price_gets_the_placeholder(client, claude):
    # No auction sales of this car: trade_in_estimate() falls back to MockData's factors.
    report = report_of(client, check_with(listing={"make": "Nosuchmake", "model": "Nothing"}))
    assert (report["tradeInLow"], report["tradeInHigh"]) == (5_900, 6_700)


def test_with_no_photos_the_trade_in_assumes_a_typical_condition(client, claude):
    report = report_of(client)
    assert report["condition"] == "Not graded"
    assert (report["tradeInLow"], report["tradeInHigh"]) == (4_400, 5_800)  # priced as "Good"


def test_after_an_odometer_red_flag_similar_cars_use_the_repriced_price(client, claude, monkeypatch):
    prices: list[int] = []
    real = similar.similar_cars

    def recording(make, model, year, p50, listings, **kwargs):
        prices.append(p50)
        return real(make, model, year, p50, listings, **kwargs)

    monkeypatch.setattr(similar, "similar_cars", recording)
    claude.answer = {**GOOD_GRADING, "odometer": {"value": 148_200, "unit": "km"}}
    report_of(client, photos=all_photos())
    assert prices == [REPRICED.p50]


def test_the_offer_is_never_above_asking(client, claude):
    report = report_of(client, check_with(listing={"askingPrice": 7_000}), photos=all_photos())
    assert report["offer"] == 7_000


def test_with_no_photos_the_report_completes_not_graded_without_claude(client, claude):
    report = report_of(client)
    assert report["condition"] == "Not graded"
    assert claude.calls == []
    assert report["checks"][1] == {**report["checks"][1], "state": "warning", "title": "Odometer not checked",
                                   "detail": "No dashboard photo to read it from"}
    assert report["offer"] == 7_600


def test_no_vin_is_a_warning_not_a_red_flag(client, claude, decodes):
    report = report_of(client, check_with(vin=None))
    assert report["checks"][0]["title"] == "VIN not checked"
    assert report["redFlag"] is None
    assert decodes.calls == []


def test_a_vin_with_one_character_changed_is_a_red_flag_with_no_offer(client, claude, decodes):
    report = report_of(client, check_with(vin=WRONG_DIGIT_VIN), photos=all_photos())
    assert report["offer"] is None
    assert report["redFlag"]["title"] == "This VIN doesn't add up"
    assert report["redFlag"]["photoKilometres"] is None
    assert report["redFlag"]["repricedLow"] is None and report["redFlag"]["repricedHigh"] is None
    assert report["checks"][0] == {**report["checks"][0], "state": "failed", "title": "VIN doesn't add up"}
    assert decodes.calls == []  # no point decoding a VIN that doesn't add up


def test_a_vin_for_another_year_or_make_is_a_red_flag(client, claude, decodes):
    decodes.year = 2012
    report = report_of(client)
    assert report["offer"] is None
    assert report["redFlag"]["title"] == "The VIN doesn't match the ad"
    assert report["redFlag"]["detail"] == "The VIN is for a 2012 Ford. The ad says 2014 Ford."
    assert report["checks"][0]["title"] == "VIN doesn't match the ad"
    decodes.year, decodes.make = 2014, "TOYOTA"
    assert report_of(client)["redFlag"]["detail"] == "The VIN is for a 2014 Toyota. The ad says 2014 Ford."


def test_the_make_is_compared_case_and_alias_blind(client, claude, decodes):
    decodes.make = "CHEVROLET"
    report = report_of(client, check_with(listing={"make": "chevy"}))
    assert report["redFlag"] is None
    assert report["checks"][0]["title"] == "VIN matches the ad"


def test_the_vin_decode_is_never_saved_to_disk(client, claude, decodes):
    report_of(client)
    assert decodes.calls == [(DEMO_VIN, False)]


def test_vpic_down_means_the_vin_is_only_digit_checked(client, claude, decodes):
    decodes.answer = None
    report = report_of(client)
    assert report["redFlag"] is None
    assert report["checks"][0] == {**report["checks"][0], "state": "passed", "title": "VIN check digit is valid"}


def test_an_odometer_photo_far_from_the_ad_is_a_red_flag_repriced_by_the_model(client, claude, repricing):
    claude.answer = {**GOOD_GRADING, "odometer": {"value": 148_200, "unit": "km"}}
    report = report_of(client, photos=all_photos())
    assert report["offer"] is None
    assert report["redFlag"] == {
        "title": "Odometer doesn't match the ad",
        "detail": "The photo reads 148,200 km. The ad says 128,000 km.",
        "photoKilometres": 148_200,
        "repricedLow": REPRICED.p25,
        "repricedHigh": REPRICED.p75,
    }
    assert 148_200 in repricing  # a real model run at the photo's kilometres
    assert report["checks"][0] == {**report["checks"][0], "state": "failed", "title": "Odometer doesn't match",
                                   "detail": "20,200 km more than the ad"}
    step = report["inspectionGuide"][0]
    assert (step["source"], step["title"]) == ("photos", "Ask about the odometer before anything else")
    assert step["reason"] == report["redFlag"]["detail"]


def test_an_odometer_in_miles_is_converted_in_code(client, claude):
    claude.answer = {**GOOD_GRADING, "odometer": {"value": 79_600, "unit": "mi"}}  # 128,104 km
    report = report_of(client, photos=all_photos())
    assert report["redFlag"] is None
    assert report["checks"][1]["detail"] == "Photo reads 128,104 km"


def test_an_odometer_with_no_unit_that_only_fits_as_miles_is_read_as_miles(client, claude):
    claude.answer = {**GOOD_GRADING, "odometer": {"value": 79_600, "unit": None}}
    assert report_of(client, photos=all_photos())["redFlag"] is None
    claude.answer = {**GOOD_GRADING, "odometer": {"value": 128_300, "unit": None}}
    assert report_of(client, photos=all_photos())["checks"][1]["detail"] == "Photo reads 128,300 km"


@pytest.mark.parametrize("photo_km, flagged", [
    (131_000, False),  # 3,000 km: not more than 3,000
    (134_400, False),  # 6,400 km is 5.0%: not more than 5%
    (134_500, True),
    (121_500, True),  # less than the ad counts too
])
def test_the_odometer_threshold_is_5_percent_and_3000_km(client, claude, photo_km, flagged):
    claude.answer = {**GOOD_GRADING, "odometer": {"value": photo_km, "unit": "km"}}
    report = report_of(client, photos=all_photos())
    assert (report["redFlag"] is not None) == flagged


def test_a_small_car_needs_more_than_3000_km(client, claude):
    claude.answer = {**GOOD_GRADING, "odometer": {"value": 22_900, "unit": "km"}}  # 2,900 km is 14%
    report = report_of(client, check_with(listing={"kilometres": 20_000}), photos=all_photos())
    assert report["redFlag"] is None


def test_the_odometer_is_read_only_from_a_dashboard_photo(client, claude):
    claude.answer = {**GOOD_GRADING, "odometer": {"value": 200_000, "unit": "km"}}
    photos = {index: JPEG for index in range(8) if index != condition.DASHBOARD}
    report = report_of(client, photos=photos)
    assert report["redFlag"] is None
    assert report["checks"][1]["title"] == "Odometer not checked"


def test_the_vin_flag_comes_before_the_odometer_flag(client, claude):
    claude.answer = {**GOOD_GRADING, "odometer": {"value": 148_200, "unit": "km"}}
    report = report_of(client, check_with(vin=WRONG_DIGIT_VIN), photos=all_photos())
    assert report["redFlag"]["title"] == "This VIN doesn't add up"
    assert titles(report)[:2] == ["VIN doesn't add up", "Odometer doesn't match"]
    assert report["inspectionGuide"][0]["title"] == "Ask about the odometer before anything else"


def test_asking_below_p10_is_a_warning_and_keeps_the_offer(client, claude):
    report = report_of(client, check_with(listing={"askingPrice": 6_000}))
    assert report["redFlag"] is None
    assert report["offer"] == 6_000
    assert "Asking price is far below similar cars" in titles(report)


def test_one_recall_is_singular(client, claude):
    precheck = {**PRECHECK, "recalls": 1}
    report = report_of(client, check_with(precheck=precheck))
    assert "1 recall on this model" in titles(report)
    recall = next(step for step in report["inspectionGuide"] if step["source"] == "recall")
    assert recall["reason"] == "1 recall covers this model in NHTSA's records."


def test_no_recalls_means_no_recall_check(client, claude):
    report = report_of(client, check_with(precheck={**PRECHECK, "recalls": 0}))
    assert not any("recall" in title for title in titles(report))
    assert all(step["source"] != "recall" for step in report["inspectionGuide"])


def test_photos_that_dont_show_a_car_are_not_graded(client, claude):
    claude.answer = {**GOOD_GRADING, "photosShowACar": False}
    report = report_of(client, photos=all_photos())
    assert report["condition"] == "Not graded"
    assert report["checks"][1]["detail"] == "The photos don't show the car"
    assert all(step["source"] != "photos" for step in report["inspectionGuide"])


def test_no_precheck_is_made_with_the_precheck_code(client, claude, monkeypatch):
    made = []
    real = precheck_service.build_precheck

    async def build_precheck(listing):
        made.append(listing.model)
        return await real(listing)

    monkeypatch.setattr(precheck_service, "build_precheck", build_precheck)
    report = report_of(client, check_with(precheck=None))
    assert made == ["Focus"]
    assert report["privateLow"] == sample_data.focus_precheck.range.p25


def test_the_precheck_failing_fails_the_job_with_its_error(client, claude, monkeypatch):
    async def down(make, model, year, **kwargs):
        from app.errors import ApiError
        raise ApiError("upstream_unavailable", "NHTSA's safety records can't be reached right now. Try again in a minute.")

    monkeypatch.setattr(safety, "safety_record", down)
    body = appraise(client, check_with(precheck=None))
    assert body["error"]["code"] == "upstream_unavailable"


# The inspection guide


def test_the_guide_has_photo_findings_first_then_model_recall_standard(client, claude):
    report = report_of(client, photos=all_photos())
    guide = report["inspectionGuide"]
    assert [step["source"] for step in guide] == ["photos", "model", "recall", "standard", "standard"]
    assert guide[0]["title"] == "Look closely at the front left tire"
    assert guide[0]["reason"] == "From your walk-around photos."
    assert guide[1]["title"] == "Test the transmission"  # Claude's model test
    assert guide[1]["reason"] == "1,597 of 2,661 owner complaints about the 2014 Focus are about the powertrain."
    assert guide[2]["reason"] == "12 recalls cover this model in NHTSA's records."
    assert [step["title"] for step in guide[3:]] == ["Start it from cold", "Look underneath and check the fluids"]


def test_the_guide_is_cut_to_five_steps(client, claude):
    finding = GOOD_GRADING["findings"][0]
    claude.answer = {**GOOD_GRADING, "odometer": {"value": 148_200, "unit": "km"},
                     "findings": [finding, {**finding, "shot": "Front", "title": "Look at the bumper"},
                                  {**finding, "shot": "Back", "title": "Look at the tail lights"}]}
    guide = report_of(client, photos=all_photos())["inspectionGuide"]
    assert len(guide) == 5
    assert [step["source"] for step in guide] == ["photos"] * 4 + ["model"]


def test_no_claude_text_with_a_digit_reaches_the_guide(client, claude):
    finding = GOOD_GRADING["findings"][0]
    claude.answer = {**GOOD_GRADING,
                     "findings": [{**finding, "title": "Replace the 2 front tires"}, {**finding, "detail": "About $400 of wear."}],
                     "modelTest": {"title": "Test the transmission", "detail": "Drive it for 10 minutes."}}
    guide = report_of(client, photos=all_photos())["inspectionGuide"]
    assert guide[0]["source"] == "model"
    assert guide[0]["detail"] == appraisal.MODEL_TESTS["powertrain"][1]  # MockData.modelTest's wording


def test_without_photos_the_model_test_is_mockdatas(client, claude):
    guide = report_of(client)["inspectionGuide"]
    assert (guide[0]["title"], guide[0]["detail"]) == appraisal.MODEL_TESTS["powertrain"]


def test_an_area_without_a_template_uses_the_precheck_test_drive_lines(client, claude):
    precheck = {**PRECHECK, "complaints": {"total": 300, "topArea": "air bags", "topAreaCount": 90},
                "testDrive": ["Check that the air bag light goes out.", "Listen for rattles on rough roads."]}
    guide = report_of(client, check_with(precheck=precheck))["inspectionGuide"]
    assert guide[0]["title"] == "Test what owners complain about"
    assert guide[0]["detail"] == "Check that the air bag light goes out. Listen for rattles on rough roads."
    assert guide[0]["reason"] == "90 of 300 owner complaints about the 2014 Focus are about the air bags."


def test_no_complaint_records_means_two_standard_checks_instead(client, claude):
    precheck = {**PRECHECK, "complaints": None, "testDrive": []}
    guide = report_of(client, check_with(precheck=precheck))["inspectionGuide"]
    assert [step["title"] for step in guide[:2]] == ["Rust", "Fluids"]
    assert all(step["reason"].startswith("No complaint records were found") for step in guide[:2])
    assert all(step["source"] != "model" for step in guide)


def test_every_report_key_is_present_with_ids_as_uuid_strings(client, claude):
    claude.answer = {**GOOD_GRADING, "odometer": {"value": 148_200, "unit": "km"}}
    report = report_of(client, photos=all_photos())
    assert set(report) == set(schemas.Report.model_fields)
    for item in report["checks"] + report["inspectionGuide"]:
        UUID(item["id"])
    assert set(report["redFlag"]) == set(schemas.RedFlag.model_fields)


# The Claude call


def test_one_opus_call_with_each_photo_after_its_label(client, claude):
    report_of(client, photos={0: JPEG, 5: PNG})
    assert len(claude.calls) == 1
    call = claude.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert "temperature" not in call and "thinking" not in call
    content = call["messages"][0]["content"]
    assert [block["type"] for block in content] == ["text", "image", "text", "image", "text"]
    assert [content[0]["text"], content[2]["text"]] == ["Photo: Front", "Photo: Dashboard"]
    assert [content[1]["source"]["media_type"], content[3]["source"]["media_type"]] == ["image/jpeg", "image/png"]
    instructions = content[-1]["text"]
    assert "Never estimate a price" in instructions
    assert "2014 Ford Focus SE" in instructions and "powertrain" in instructions
    # The ad's kilometres are left out, so they can't sway the odometer reading.
    assert "128000" not in instructions and "128,000" not in instructions


def test_the_answer_schema_requires_every_field():
    schema = condition.ANSWER_SCHEMA
    assert set(schema["required"]) == set(schema["properties"])
    assert schema["additionalProperties"] is False
    assert schema["properties"]["condition"]["enum"] == ["Excellent", "Good", "Fair", "Poor"]
    assert schema["properties"]["findings"]["items"]["properties"]["shot"]["enum"] == list(condition.SHOTS)


def test_shots_match_walkaroundshot_all():
    text = (MODELS_SWIFT.parent / "Models.swift").read_text(encoding="utf-8") if MODELS_SWIFT.exists() else ""
    if not text:
        pytest.skip("needs the iOS app's Models.swift next to backend/")
    import re
    assert tuple(re.findall(r'WalkAroundShot\(name: "([^"]+)"', text)) == condition.SHOTS


def test_findings_for_photos_not_sent_are_dropped():
    raw = {**GOOD_GRADING, "findings": [{**GOOD_GRADING["findings"][0], "shot": "Engine bay"}]}
    assert condition.to_grading(raw, {0: condition.Photo(JPEG, "image/jpeg")}).findings == []


def test_at_most_three_findings_are_kept():
    finding = GOOD_GRADING["findings"][0]
    raw = {**GOOD_GRADING, "findings": [{**finding, "title": f"Look {word}"} for word in ("a", "b", "c", "d")]}
    photos = {2: condition.Photo(JPEG, "image/jpeg")}
    assert [f.title for f in condition.to_grading(raw, photos).findings] == ["Look a", "Look b", "Look c"]


def test_logs_hold_no_claude_text_and_no_vin(client, claude, caplog):
    caplog.set_level("INFO")
    report_of(client, photos=all_photos())
    logged = caplog.text
    assert "front left tire" not in logged.lower()
    assert DEMO_VIN not in logged
    assert "Photo grading of 8 photos" in logged


def test_vin_urls_are_masked_in_safety_log_lines():
    assert safety._redacted(f"https://vpic.example/DecodeVinValues/{DEMO_VIN}?format=json") == (
        "https://vpic.example/DecodeVinValues/1FADP3F26EL******?format=json")


def test_decode_vin_with_save_false_writes_no_file(monkeypatch, tmp_path):
    body = json.loads((Path(__file__).parent / "fixtures" / "nhtsa" / f"vpic_{DEMO_VIN}.json").read_text())
    monkeypatch.setattr(safety, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(safety, "_memory", {})
    monkeypatch.setattr(safety, "_transport", httpx_mock(body))
    decode = asyncio.run(safety.decode_vin(DEMO_VIN, save=False))
    assert decode is not None and decode.model_year == 2014
    assert list(tmp_path.rglob("*")) == []
    assert f"vin/{DEMO_VIN}" in safety._memory


def httpx_mock(body):
    import httpx

    return httpx.MockTransport(lambda request: httpx.Response(200, json=body))


@pytest.mark.parametrize("decoded, shown", [("FORD", "Ford"), ("MERCEDES-BENZ", "Mercedes-Benz"), ("BMW", "BMW"),
                                            ("GMC", "GMC"), ("MINI", "MINI"), ("LAND ROVER", "Land Rover"),
                                            ("Tesla", "Tesla")])
def test_decoded_makes_are_written_as_people_write_them(decoded, shown):
    assert vin.display_make(decoded) == shown
