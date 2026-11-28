"""The contract between the backend and the iPhone app.

If one of these fails, the app would fail to decode an answer. Run from backend/: `pytest`.
"""

import json
import re
import types
from pathlib import Path
from typing import get_args
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app import sample_data, schemas
from app.auth import current_user
from app.main import app
from app.services import listing
from app.settings import Settings, get_settings

FIXTURES = Path(__file__).parent / "fixtures"
# /v1/precheck runs the price model, NHTSA lookups and Claude (#7). These tests use MockData's
# Focus sample instead (tests/conftest.py) and stay offline.
pytestmark = pytest.mark.usefixtures("sample_sources")
MODELS_SWIFT = Path(__file__).resolve().parents[2] / "ios" / "FuzeAppraisals" / "Models" / "Models.swift"

FIXTURE_SCHEMAS = {
    "listing.json": schemas.ListingDetails,
    "precheck.json": schemas.Precheck,
    "report.json": schemas.Report,
}

LISTING = {
    "year": 2014,
    "make": "Ford",
    "model": "Focus",
    "trim": "SE",
    "kilometres": 128000,
    "askingPrice": 8400,
    "seller": "Private",
    "location": "Kelowna, BC",
}

# What the app's backend client (#8) sends: Swift leaves nil optionals out.
CHECK = {
    "id": "E621E1F8-C36C-495A-93FC-0C247A3E6E5F",
    "createdAt": "2026-11-28T17:00:00Z",
    "listing": LISTING,
    "step": 7,
    "photosTaken": 0,
}

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 16


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def sample_listing_reader(monkeypatch):
    """/v1/listing/read asks Claude (#6). These tests use the sample answer and stay offline."""

    async def read(screenshots) -> schemas.ListingDetails:
        return sample_data.focus_listing

    monkeypatch.setattr(listing, "read_listing", read)


# Signs the session tokens in these tests (#12). Never a real secret.
TEST_SECRET = "a-test-session-secret-that-is-long-enough-1234"


def client_with(auth_disabled: bool) -> TestClient:
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, AUTH_DISABLED=auth_disabled, SESSION_SECRET=TEST_SECRET
    )
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def client():
    yield client_with(auth_disabled=True)
    app.dependency_overrides.clear()


@pytest.fixture
def locked_client():
    yield client_with(auth_disabled=False)
    app.dependency_overrides.clear()


def call_every_v1_route(client: TestClient, headers: dict | None = None) -> dict:
    started = client.post("/v1/appraisal", data={"check": json.dumps(CHECK)}, headers=headers)
    job_id = started.json()["jobId"] if started.status_code == 202 else CHECK["id"]
    return {
        "listing/read": client.post(
            "/v1/listing/read", files={"screenshot": ("ad.png", PNG, "image/png")}, headers=headers
        ),
        "precheck": client.post("/v1/precheck", json=LISTING, headers=headers),
        "appraisal": started,
        "appraisal/{jobId}": client.get(f"/v1/appraisal/{job_id}", headers=headers),
    }


def assert_error(response, status: int, code: str) -> dict:
    assert response.status_code == status, response.text
    body = response.json()
    assert "detail" not in body
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message"}
    assert body["error"]["code"] == code
    assert body["error"]["message"]
    return body["error"]


# Fixtures and schemas


@pytest.mark.parametrize("name", FIXTURE_SCHEMAS)
def test_fixture_loads_and_dumps_back_the_same(name):
    data = load(name)
    dumped = FIXTURE_SCHEMAS[name].model_validate(data).model_dump(mode="json")
    assert dumped == data


@pytest.mark.parametrize("name", FIXTURE_SCHEMAS)
def test_fixture_matches_sample_data(name):
    # If this fails, regenerate the fixtures: python -m app.sample_data
    assert load(name) == sample_data.FIXTURES[name].model_dump(mode="json")


def test_every_list_item_has_an_id():
    items = load("precheck.json")["pastAds"] + load("report.json")["checks"] + load("report.json")["inspectionGuide"]
    assert len(items) == 3 + 3 + 5
    for item in items:
        UUID(item["id"])


def test_ids_are_filled_in_when_not_given():
    assert schemas.PastAd(title="2014 Focus SE", kilometres=1, price=1).model_dump()["id"]
    assert schemas.CheckItem(state="passed", title="VIN").model_dump()["id"]
    assert schemas.InspectionStep(source="standard", title="t", detail="d", reason="r").model_dump()["id"]


def test_listing_dump_always_has_all_eight_keys():
    for listing in (schemas.ListingDetails(), schemas.ListingDetails(year=2014), sample_data.focus_listing):
        dumped = listing.model_dump(mode="json")
        assert set(dumped) == set(LISTING)
        for key in ("make", "model", "trim", "seller", "location"):
            assert isinstance(dumped[key], str)


def swift_stored_properties() -> dict[str, dict[str, bool]]:
    """Each Codable struct in Models.swift: its stored properties and whether each is optional.
    Computed properties (with a body in braces) are left out, like Swift's own encoding does."""
    text = MODELS_SWIFT.read_text(encoding="utf-8")
    structs = {}
    for match in re.finditer(r"^struct (\w+): [^{\n]*\bCodable\b[^{\n]*\{\n(.*?)^\}", text, re.M | re.S):
        name, body = match.groups()
        properties = {}
        for line in body.splitlines():
            found = re.match(r"^    var (\w+)(.*)$", line)
            if found and "{" not in found.group(2):
                properties[found.group(1)] = found.group(2).split("=")[0].strip().endswith("?")
        structs[name] = properties
    return structs


def is_optional(annotation) -> bool:
    return isinstance(annotation, types.UnionType) and type(None) in get_args(annotation)


@pytest.mark.skipif(not MODELS_SWIFT.exists(), reason="needs the iOS app's Models.swift next to backend/")
def test_schemas_match_swift_models_field_for_field():
    swift = swift_stored_properties()
    assert len(swift) >= 11, "parsed too few structs from Models.swift"
    for name, properties in swift.items():
        model = getattr(schemas, name, None)
        assert isinstance(model, type) and issubclass(model, BaseModel), f"schemas.py has no {name}"
        fields = model.model_fields
        assert set(fields) == set(properties), f"{name}: fields differ from Models.swift"
        for field, optional in properties.items():
            assert is_optional(fields[field].annotation) == optional, f"{name}.{field}: optionality differs"


# Routes


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_health_needs_no_auth(locked_client):
    assert locked_client.get("/health").json() == {"ok": True}


def test_every_v1_route_answers_with_sample_json(client):
    responses = call_every_v1_route(client)

    assert responses["listing/read"].status_code == 200
    assert responses["listing/read"].json() == load("listing.json")

    assert responses["precheck"].status_code == 200
    assert responses["precheck"].json() == load("precheck.json")

    assert responses["appraisal"].status_code == 202
    assert set(responses["appraisal"].json()) == {"jobId"}
    UUID(responses["appraisal"].json()["jobId"])

    # The job itself is tested in tests/test_appraisal.py. Here: the answer's shape.
    # This client isn't opened with `with`, so each request gets its own event loop. If the
    # job hasn't finished when the POST's loop closes (a slow CI runner), it's cancelled and
    # reads "failed". The server keeps one loop, so this only happens in this test.
    job = responses["appraisal/{jobId}"]
    assert job.status_code == 200
    assert set(job.json()) == {"status", "report", "error"}
    assert job.json()["status"] in ("queued", "running", "done", "failed")


def test_appraisal_takes_photos_and_a_full_check(client):
    check = {**CHECK, "precheck": load("precheck.json"), "vin": "1FADP3F26EL999999", "photosTaken": 8}
    files = {f"photo{i}": (f"{i}.jpg", JPEG, "image/jpeg") for i in range(8)}
    response = client.post("/v1/appraisal", data={"check": json.dumps(check)}, files=files)
    assert response.status_code == 202, response.text
    UUID(response.json()["jobId"])


def test_every_v1_route_needs_auth(locked_client):
    for response in call_every_v1_route(locked_client).values():
        assert_error(response, 401, "unauthorized")


def test_a_made_up_token_is_unauthorized(locked_client):
    for response in call_every_v1_route(locked_client, headers={"Authorization": "Bearer abc"}).values():
        assert_error(response, 401, "unauthorized")


def test_bad_field_is_invalid_input_not_detail(client):
    error = assert_error(client.post("/v1/precheck", json={"year": "abc"}), 422, "invalid_input")
    assert "year" in error["message"]


def test_body_that_is_not_json_is_invalid_input(client):
    response = client.post("/v1/precheck", content=b"{not json", headers={"Content-Type": "application/json"})
    assert_error(response, 422, "invalid_input")


def test_missing_screenshot_is_invalid_input(client):
    error = assert_error(client.post("/v1/listing/read", data={"x": "y"}), 422, "invalid_input")
    assert "screenshot" in error["message"]


def test_bad_check_is_invalid_input(client):
    error = assert_error(client.post("/v1/appraisal", data={"check": "{}"}), 422, "invalid_input")
    assert error["message"].startswith("check.")
    error = assert_error(client.post("/v1/appraisal", data={"check": "not json"}), 422, "invalid_input")
    assert error["message"] == "check isn't valid JSON."
    assert_error(client.post("/v1/appraisal", data={}), 422, "invalid_input")


def test_bad_job_id_is_invalid_input(client):
    assert_error(client.get("/v1/appraisal/not-a-uuid"), 422, "invalid_input")


def test_unknown_job_id_is_404_invalid_input(client):
    assert_error(client.get(f"/v1/appraisal/{CHECK['id']}"), 404, "invalid_input")


def test_unknown_route_uses_the_error_format(client):
    assert_error(client.get("/nope"), 404, "invalid_input")
    assert_error(client.get("/v1/precheck"), 405, "invalid_input")


def test_unexpected_error_is_internal(client):
    def broken():
        raise RuntimeError("boom")

    app.dependency_overrides[current_user] = broken
    error = assert_error(client.post("/v1/precheck", json=LISTING), 500, "internal")
    assert "boom" not in error["message"]
