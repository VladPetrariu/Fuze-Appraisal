"""POST /v1/precheck and the advice service (#7), with pricing, comps, safety and Claude faked.

No test here calls the network or reads the model files. Run from backend/: `pytest`.
"""

import asyncio
import json
import re
import threading
from pathlib import Path
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
from fastapi.testclient import TestClient

from app import main, sample_data
from app.errors import ApiError
from app.main import app
from app.schemas import ListingDetails, PastAd, Precheck, PriceRange
from app.services import advice, comps, pricing, safety
from app.services import precheck as precheck_service
from app.settings import Settings, get_settings

MOCK_DATA = Path(__file__).resolve().parents[2] / "ios" / "FuzeAppraisals" / "Models" / "MockData.swift"

FOCUS = {"year": 2014, "make": "Ford", "model": "Focus", "trim": "SE", "kilometres": 128000,
         "askingPrice": 8400, "seller": "Private", "location": "Kelowna, BC"}
F150 = {**FOCUS, "year": 2015, "model": "F-150", "trim": "XLT", "kilometres": 171000, "askingPrice": 19000}
FOCUS_LISTING = ListingDetails(**FOCUS)

# Every key the app's Precheck, PriceRange, PastAd, ComplaintSummary and StandardCheck decode.
PRECHECK_KEYS = {"range", "comparableCount", "pastAds", "complaints", "recalls", "testDrive", "questions",
                 "standardChecks"}

GOOD_ANSWER = {
    "testDrive": [
        "Pull away gently from a stop. Does it shudder or hesitate?",
        "Drive in stop-and-go traffic for a few minutes. Does it jerk?",
        "Listen for a whine as it shifts.",
    ],
    "questions": ["Has the transmission or clutch been repaired?", "Any accidents?", "Do you have service records?"],
}


class FakeMessages:
    """Stands in for client.beta.messages: answers with `answer`, or raises `error`."""

    def __init__(self, answer=None, error=None, stop_reason="end_turn", delay=0.0):
        self.answer, self.error, self.stop_reason, self.delay = answer, error, stop_reason, delay
        self.calls: list[dict] = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error is not None:
            raise self.error
        text = self.answer if isinstance(self.answer, str) else json.dumps(self.answer)
        return SimpleNamespace(stop_reason=self.stop_reason, content=[SimpleNamespace(type="text", text=text)])


@pytest.fixture(autouse=True)
def empty_cache():
    advice._cache.clear()
    yield
    advice._cache.clear()


@pytest.fixture
def claude(monkeypatch):
    """A fake Claude with a key set. Set .answer, .error or .stop_reason before calling."""
    messages = FakeMessages(answer=GOOD_ANSWER)
    fake = SimpleNamespace(beta=SimpleNamespace(messages=messages))
    monkeypatch.setattr(advice, "_client", lambda: fake)
    monkeypatch.setattr(advice, "get_settings", lambda: Settings(_env_file=None, ANTHROPIC_API_KEY="test-key"))
    return messages


@pytest.fixture
def sources(monkeypatch, focus_record):
    """Pricing, comps and safety faked; each call is recorded in calls."""
    state = SimpleNamespace(calls=[], record=focus_record(), safety_error=None)

    def predict_range(listing):
        state.calls.append("pricing")
        return PriceRange(p10=6_800, p25=7_600, p50=8_100, p75=8_700, p90=9_400)

    def find_comps(listing):
        state.calls.append("comps")
        return 1_240, [PastAd(title="2009 Focus", kilometres=125_000, price=7_900),
                       PastAd(title="2010 Focus", kilometres=131_000, price=8_200)]

    async def safety_record(make, model, year, **kwargs):
        state.calls.append(("safety", make, model, year))
        if state.safety_error is not None:
            raise state.safety_error
        return state.record

    monkeypatch.setattr(pricing, "predict_range", predict_range)
    monkeypatch.setattr(comps, "find_comps", find_comps)
    monkeypatch.setattr(safety, "safety_record", safety_record)
    return state


@pytest.fixture
def client():
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None, AUTH_DISABLED=True)
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()


def has_digit(text: str) -> bool:
    return any(ch.isdigit() for ch in text)


def run(coro):
    return asyncio.run(coro)


# The route


def test_full_answer_has_every_key_the_app_needs(client, sources, claude):
    response = client.post("/v1/precheck", json=FOCUS)
    assert response.status_code == 200, response.text
    body = response.json()
    Precheck.model_validate(body)
    assert set(body) == PRECHECK_KEYS
    prices = [body["range"][key] for key in ("p10", "p25", "p50", "p75", "p90")]
    assert prices == sorted(prices)
    assert body["comparableCount"] == 1_240
    assert [set(ad) for ad in body["pastAds"]] == [{"id", "title", "kilometres", "price"}] * 2
    assert body["complaints"] == {"total": 2_661, "topArea": "powertrain", "topAreaCount": 1_597}
    assert body["recalls"] == 12
    assert body["testDrive"] == GOOD_ANSWER["testDrive"]
    assert body["questions"] == GOOD_ANSWER["questions"]
    assert not any(has_digit(line) for line in body["testDrive"] + body["questions"])
    assert body["standardChecks"] == [check.model_dump() for check in sample_data.standard_checks]
    assert "verdict" not in body
    assert ("safety", "Ford", "Focus", 2014) in sources.calls
    assert len(claude.calls) == 1


def test_missing_kilometres_is_invalid_input(client, sources, claude):
    listing = {key: value for key, value in FOCUS.items() if key != "kilometres"}
    response = client.post("/v1/precheck", json=listing)
    assert response.status_code == 422
    assert response.json() == {"error": {"code": "invalid_input", "message": "Add the kilometres to price this car."}}
    assert sources.calls == [] and claude.calls == []


def test_every_missing_field_is_named(client, sources, claude):
    response = client.post("/v1/precheck", json={"make": "Ford", "model": "Focus", "seller": "Private"})
    assert response.status_code == 422
    assert response.json()["error"]["message"] == "Add the year and kilometres to price this car."


def test_asking_price_may_be_missing(client, sources, claude):
    listing = {key: value for key, value in FOCUS.items() if key != "askingPrice"}
    assert client.post("/v1/precheck", json=listing).status_code == 200


def test_no_complaint_records_gives_null_and_the_two_default_questions(client, sources, claude, focus_record):
    sources.record = focus_record(complaints=None, top_areas=[], sample_complaints=[], nhtsa_recalls=14)
    response = client.post("/v1/precheck", json=F150)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["complaints"] is None
    assert body["recalls"] == 14
    assert body["testDrive"] == []
    assert body["questions"] == ["Any accidents?", "Do you have service records?"]
    assert claude.calls == []


def test_claude_failure_still_answers_with_the_fixed_lines(client, sources, claude):
    claude.error = anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages"))
    response = client.post("/v1/precheck", json=FOCUS)
    assert response.status_code == 200, response.text
    assert response.json()["testDrive"] == advice.FALLBACK_LINES["powertrain"][0]
    assert response.json()["questions"] == [
        "Has the transmission or clutch been repaired?", "Any accidents?", "Do you have service records?"]


def test_safety_records_unreachable_is_upstream_unavailable(client, sources, claude):
    sources.safety_error = ApiError("upstream_unavailable", "NHTSA's safety records can't be reached right now.")
    response = client.post("/v1/precheck", json=FOCUS)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "upstream_unavailable"


def test_pricing_comps_and_safety_run_at_the_same_time(client, sources, claude, monkeypatch, focus_record):
    """Pricing waits, in its thread, until the safety lookup has started. Run one after the
    other, the wait would time out."""
    safety_started = threading.Event()
    waited: list[bool] = []

    def slow_pricing(listing):
        waited.append(safety_started.wait(timeout=2))
        return PriceRange(p10=6_800, p25=7_600, p50=8_100, p75=8_700, p90=9_400)

    async def safety_record(make, model, year, **kwargs):
        safety_started.set()
        await asyncio.sleep(0.05)
        return focus_record()

    monkeypatch.setattr(pricing, "predict_range", slow_pricing)
    monkeypatch.setattr(safety, "safety_record", safety_record)
    assert client.post("/v1/precheck", json=FOCUS).status_code == 200
    assert waited == [True]



def test_claude_gets_only_what_is_left_of_the_time_budget(client, sources, claude, monkeypatch):
    monkeypatch.setattr(precheck_service, "PRECHECK_SECONDS", 1.0)
    response = client.post("/v1/precheck", json=FOCUS)
    assert response.status_code == 200, response.text
    assert response.json()["testDrive"] == advice.FALLBACK_LINES["powertrain"][0]
    assert claude.calls == []


def test_a_short_timeout_caps_the_claude_call(claude, monkeypatch, focus_record):
    claude.delay = 1.0
    test_drive, _ = run(advice.precheck_advice(FOCUS_LISTING, focus_record(), timeout=2.1))
    assert test_drive == GOOD_ANSWER["testDrive"]
    monkeypatch.setattr(advice, "MIN_TIMEOUT_SECONDS", 0.01)
    advice._cache.clear()
    test_drive, _ = run(advice.precheck_advice(FOCUS_LISTING, focus_record(), timeout=0.05))
    assert test_drive == advice.FALLBACK_LINES["powertrain"][0]


# The advice service


def test_a_line_with_a_digit_is_dropped(claude, focus_record):
    claude.answer = {
        "testDrive": ["Pull away gently from a stop. Does it shudder?", "Get it up to 80 km/h on the highway.",
                      "Drive in stop-and-go traffic for a few minutes.", "Listen for a whine as it shifts."],
        "questions": ["Was the 6-speed transmission replaced?", "Any accidents?", "Do you have service records?"],
    }
    test_drive, questions = run(advice.precheck_advice(FOCUS_LISTING, focus_record()))
    assert test_drive == ["Pull away gently from a stop. Does it shudder?",
                          "Drive in stop-and-go traffic for a few minutes.", "Listen for a whine as it shifts."]
    # The targeted question had a digit, so the fixed one for the top area takes its place.
    assert questions == ["Has the transmission or clutch been repaired?", "Any accidents?", "Do you have service records?"]


def test_unicode_digits_are_dropped_too():
    assert advice.usable_lines(["Drive for ５ minutes.", "Brake firmly.", "  Brake   firmly. "]) == ["Brake firmly."]


def test_fewer_than_two_test_drive_lines_left_uses_the_fixed_lines(claude, focus_record):
    claude.answer = {"testDrive": ["Drive at 100 km/h.", "Pull away gently."],
                     "questions": ["Has the clutch been replaced?", "Any accidents?", "Do you have service records?"]}
    test_drive, questions = run(advice.precheck_advice(FOCUS_LISTING, focus_record()))
    assert test_drive == advice.FALLBACK_LINES["powertrain"][0]
    assert questions == ["Has the clutch been replaced?", "Any accidents?", "Do you have service records?"]


def test_questions_always_end_with_accidents_and_service_records(claude, focus_record):
    claude.answer = {"testDrive": GOOD_ANSWER["testDrive"],
                     "questions": ["Do you have service records?", "Has the clutch been replaced?", "Any leaks?"]}
    _, questions = run(advice.precheck_advice(FOCUS_LISTING, focus_record()))
    assert questions == ["Has the clutch been replaced?", "Any accidents?", "Do you have service records?"]


def test_at_most_three_test_drive_lines(claude, focus_record):
    claude.answer = {**GOOD_ANSWER, "testDrive": [f"Check thing {word}." for word in ("one", "two", "three", "four")]}
    test_drive, _ = run(advice.precheck_advice(FOCUS_LISTING, focus_record()))
    assert len(test_drive) == 3


@pytest.mark.parametrize("error", [
    anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages")),
    anthropic.AuthenticationError("invalid x-api-key", response=httpx2.Response(
        401, request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages")), body=None),
    anthropic.InternalServerError("overloaded", response=httpx2.Response(
        529, request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages")), body=None),
    RuntimeError("a bug in the call"),
], ids=["connection", "wrong key", "overloaded", "unexpected"])
def test_claude_errors_fall_back_to_the_fixed_lines(claude, error, focus_record):
    claude.error = error
    assert run(advice.precheck_advice(FOCUS_LISTING, focus_record())) == (
        advice.FALLBACK_LINES["powertrain"][0],
        ["Has the transmission or clutch been repaired?", "Any accidents?", "Do you have service records?"],
    )


def test_a_slow_claude_falls_back(claude, monkeypatch, focus_record):
    monkeypatch.setattr(advice, "TIMEOUT_SECONDS", 0.05)
    claude.delay = 1.0
    test_drive, _ = run(advice.precheck_advice(FOCUS_LISTING, focus_record()))
    assert test_drive == advice.FALLBACK_LINES["powertrain"][0]


@pytest.mark.parametrize("stop_reason, answer", [
    ("refusal", ""), ("max_tokens", '{"testDrive": ["Pull away'), ("end_turn", "not json"), ("end_turn", "[]"),
])
def test_no_complete_answer_falls_back(claude, stop_reason, answer, focus_record):
    claude.stop_reason, claude.answer = stop_reason, answer
    test_drive, _ = run(advice.precheck_advice(FOCUS_LISTING, focus_record()))
    assert test_drive == advice.FALLBACK_LINES["powertrain"][0]


def test_no_api_key_uses_the_fixed_lines_without_calling(claude, monkeypatch, focus_record):
    monkeypatch.setattr(advice, "get_settings", lambda: Settings(_env_file=None, ANTHROPIC_API_KEY=""))
    test_drive, _ = run(advice.precheck_advice(FOCUS_LISTING, focus_record()))
    assert test_drive == advice.FALLBACK_LINES["powertrain"][0]
    assert claude.calls == []


@pytest.mark.parametrize("area, test_drive, first", [
    ("powertrain", ["Pull away gently from a stop. Does it shudder or hesitate?",
                    "Drive in stop-and-go traffic for a few minutes."], "Has the transmission or clutch been repaired?"),
    ("steering", ["Turn the wheel all the way each way while parked. Any clicks or stiffness?",
                  "Check that the air conditioning blows cold."], "Has the steering been repaired?"),
    ("visibility and wipers", ["Run the wipers and look for cracks in the windshield.",
                               "Try every window and the rear camera."], "Has the windshield been replaced?"),
    ("engine", advice.GENERIC_TEST_DRIVE, "Has the engine been repaired?"),
    ("air bags", advice.GENERIC_TEST_DRIVE, "Have the air bags been repaired?"),
    ("unknown or other", advice.GENERIC_TEST_DRIVE, "Has anything major been repaired?"),
])
def test_fixed_lines_by_top_area(claude, area, test_drive, first, focus_record):
    claude.error = anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages"))
    record = focus_record(complaints=sample_data.focus_precheck.complaints.model_copy(update={"topArea": area}),
                          top_areas=[(area, 100)])
    assert run(advice.precheck_advice(FOCUS_LISTING, record)) == (
        test_drive, [first, "Any accidents?", "Do you have service records?"])
    assert not any(has_digit(line) for line in test_drive)


def test_claude_answers_are_cached_per_make_base_model_and_year(claude, focus_record):
    run(advice.precheck_advice(FOCUS_LISTING, focus_record()))
    same_car = ListingDetails(**{**FOCUS, "make": " FORD ", "model": "focus se", "kilometres": 90_000})
    assert run(advice.precheck_advice(same_car, focus_record())) == (GOOD_ANSWER["testDrive"], GOOD_ANSWER["questions"])
    assert len(claude.calls) == 1
    run(advice.precheck_advice(ListingDetails(**{**FOCUS, "year": 2015}), focus_record()))
    assert len(claude.calls) == 2


def test_fixed_lines_are_not_cached(claude, focus_record):
    claude.error = anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages"))
    run(advice.precheck_advice(FOCUS_LISTING, focus_record()))
    claude.error = None
    assert run(advice.precheck_advice(FOCUS_LISTING, focus_record()))[0] == GOOD_ANSWER["testDrive"]
    assert len(claude.calls) == 2


def test_the_request_to_claude(claude, focus_record):
    run(advice.precheck_advice(FOCUS_LISTING, focus_record()))
    (call,) = claude.calls
    assert call["model"] == "claude-opus-5-5"
    assert call["output_config"]["format"] == {"type": "json_schema", "schema": advice.ANSWER_SCHEMA}
    assert call["output_config"]["effort"] in ("low", "medium")
    assert call["fallbacks"] == "default"
    (message,) = call["messages"]
    text = message["content"]
    assert "Car: 2014 Ford Focus" in text
    assert "- powertrain: 1597 complaints" in text and "- engine: 412 complaints" in text
    assert "<complaint>THE TRANSMISSION SHUDDERS WHEN ACCELERATING FROM A STOP.</complaint>" in text
    assert "no numbers" in text


# Copied from MockData.swift


def mock_data() -> str:
    if not MOCK_DATA.exists():
        pytest.skip("needs the iOS app's MockData.swift next to backend/")
    return MOCK_DATA.read_text(encoding="utf-8")


def test_standard_checks_match_mock_data():
    found = re.findall(r'StandardCheck\(symbol: "([^"]+)", title: "([^"]+)", detail: "([^"]+)"\)', mock_data())
    assert [(c.symbol, c.title, c.detail) for c in advice.STANDARD_CHECKS] == found
    assert advice.STANDARD_CHECKS == sample_data.standard_checks


def test_fixed_lines_match_mock_data():
    """MockData's Focus, Civic and Outback samples, in that order, then the F-150's empty list."""
    text = mock_data()
    blocks = [re.findall(r'"([^"]+)"', block) for block in re.findall(r"testDrive: \[(.*?)\]", text, re.S)]
    questions = [re.findall(r'"([^"]+)"', block) for block in re.findall(r"questions: \[(.*?)\]", text, re.S)]
    areas = ["powertrain", "steering", "visibility and wipers"]
    assert blocks == [advice.FALLBACK_LINES[area][0] for area in areas] + [[]]
    assert questions == [list(advice.fallback_advice(area)[1]) for area in areas] + [advice.DEFAULT_QUESTIONS]
