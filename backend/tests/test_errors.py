from fastapi.testclient import TestClient

from app.main import app
from app.services import listing
from app.settings import Settings, get_settings


def _client():
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None, AUTH_DISABLED=True)
    return TestClient(app, raise_server_exceptions=False)


def test_precheck_empty_payload_returns_422_invalid_input():
    with _client() as client:
        res = client.post("/v1/precheck", json={})
    assert res.status_code == 422
    body = res.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == "invalid_input"
    assert isinstance(body["error"]["message"], str) and body["error"]["message"]


def test_listing_read_unreadable_screenshot_returns_422_code(monkeypatch):
    async def fake_read_listing(screenshots):
        raise listing.ApiError("unreadable_screenshot", "Couldn't read the listing details from that screenshot.")

    monkeypatch.setattr(listing, "read_listing", fake_read_listing)
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    with _client() as client:
        res = client.post(
            "/v1/listing/read",
            files=[("screenshot", ("ad.png", png_bytes, "image/png"))],
        )
    assert res.status_code == 422
    body = res.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == "unreadable_screenshot"
    assert isinstance(body["error"]["message"], str) and body["error"]["message"]


def test_unknown_appraisal_job_returns_contract_error():
    with _client() as client:
        res = client.get("/v1/appraisal/0b9ec1b4-6e5e-4d36-9a0c-1df1ad1c62a1")
    assert res.status_code == 404
    body = res.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == "invalid_input"
    assert isinstance(body["error"]["message"], str) and body["error"]["message"]