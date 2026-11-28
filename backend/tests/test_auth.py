"""Sign in with Apple, session tokens and the daily caps (#12).

Apple's key list is faked with a key pair made here, so these tests never call Apple.
"""

import json
import time
from datetime import date, timedelta

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app import auth
from app.main import app
from app.settings import Settings, get_settings

pytestmark = pytest.mark.usefixtures("sample_sources")

SECRET = "a-test-session-secret-that-is-long-enough-1234"
BUNDLE_ID = "ca.bchacks.fuzeappraisals"
APPLE_USER = "001234.0123456789abcdef0123456789abcdef.0123"
KID = "test-apple-key"

LISTING = {
    "year": 2014, "make": "Ford", "model": "Focus", "trim": "SE", "kilometres": 128000,
    "askingPrice": 8400, "seller": "Private", "location": "Kelowna, BC",
}
CHECK = {
    "id": "E621E1F8-C36C-495A-93FC-0C247A3E6E5F",
    "createdAt": "2026-11-28T17:00:00Z",
    "listing": LISTING,
    "step": 7,
    "photosTaken": 0,
}

apple_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def jwk_set(*keys: tuple[rsa.RSAPrivateKey, str]) -> dict:
    """Apple's /auth/keys answer for these keys."""
    entries = []
    for key, kid in keys:
        entry = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
        entries.append({**entry, "kid": kid, "alg": "RS256", "use": "sig"})
    return {"keys": entries}


@pytest.fixture(autouse=True)
def apple_keys(monkeypatch):
    """A PyJWKClient whose key list is ours. Tests swap `fetch_data` to change what Apple says."""
    client = jwt.PyJWKClient(auth.APPLE_KEYS_URL, cache_jwk_set=False)
    client.fetch_data = lambda: jwk_set((apple_key, KID))
    monkeypatch.setattr(auth, "_apple_keys_client", client)
    return client


def apple_token(key=apple_key, kid=KID, **changes) -> str:
    """An identity token like Apple's for our app, with any claim changed (None drops it)."""
    now = int(time.time())
    claims = {
        "iss": auth.APPLE_ISSUER,
        "aud": BUNDLE_ID,
        "exp": now + 600,
        "iat": now,
        "sub": APPLE_USER,
        "auth_time": now,
    }
    claims.update(changes)
    claims = {name: value for name, value in claims.items() if value is not None}
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": kid})


def client(**settings) -> TestClient:
    values = {"AUTH_DISABLED": False, "SESSION_SECRET": SECRET, "APPLE_BUNDLE_ID": BUNDLE_ID, **settings}
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None, **values)
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def clear_overrides():
    yield
    app.dependency_overrides.clear()


def assert_error(response, status: int, code: str) -> str:
    assert response.status_code == status, response.text
    body = response.json()
    assert set(body) == {"error"}
    assert body["error"]["code"] == code
    assert body["error"]["message"]
    return body["error"]["message"]


def sign_in(api: TestClient, token: str | None = None):
    return api.post("/v1/auth/apple", json={"identityToken": apple_token() if token is None else token})


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def session_token(user_id: str = APPLE_USER, **changes) -> str:
    now = int(time.time())
    claims = {"sub": user_id, "iat": now, "exp": now + 3600, **changes}
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, SECRET, algorithm="HS256")


def appraise(api: TestClient, token: str | None = None):
    headers = bearer(token) if token else None
    return api.post("/v1/appraisal", data={"check": json.dumps(CHECK)}, headers=headers)


# POST /v1/auth/apple


def test_apple_token_swaps_for_a_session_token():
    api = client()
    response = sign_in(api)
    assert response.status_code == 200, response.text
    assert set(response.json()) == {"token"}

    token = response.json()["token"]
    claims = jwt.decode(token, SECRET, algorithms=["HS256"])
    assert set(claims) == {"sub", "iat", "exp"}
    assert claims["sub"] == APPLE_USER
    assert claims["exp"] - claims["iat"] == auth.SESSION_DAYS * 24 * 60 * 60

    precheck = api.post("/v1/precheck", json=LISTING, headers=bearer(token))
    assert precheck.status_code == 200, precheck.text


def test_sign_in_needs_no_session_token():
    # The app has no token yet when it signs in.
    assert sign_in(client()).status_code == 200


def test_sign_in_checks_apple_even_with_auth_disabled():
    api = client(AUTH_DISABLED=True)
    assert sign_in(api).status_code == 200
    assert_error(sign_in(api, "made.up.token"), 401, "unauthorized")


def edited(token: str, part: int) -> str:
    """The token with one character changed in its header (0), claims (1) or signature (2)."""
    parts = token.split(".")
    middle = len(parts[part]) // 2
    swapped = "A" if parts[part][middle] != "A" else "B"
    parts[part] = parts[part][:middle] + swapped + parts[part][middle + 1:]
    return ".".join(parts)


@pytest.mark.parametrize("part", [0, 1, 2])
def test_an_edited_apple_token_is_unauthorized(part):
    assert_error(sign_in(client(), edited(apple_token(), part)), 401, "unauthorized")


@pytest.mark.parametrize(
    "token",
    [
        "made-up",
        "made.up.token",
        "",
        # alg "none": no signature at all.
        jwt.encode({"iss": auth.APPLE_ISSUER, "aud": BUNDLE_ID, "sub": APPLE_USER}, None, algorithm="none",
                   headers={"kid": KID}),
        # HS256 signed with Apple's public key as the secret, the classic confusion.
        jwt.encode({"iss": auth.APPLE_ISSUER, "aud": BUNDLE_ID, "sub": APPLE_USER, "exp": 2_000_000_000,
                    "iat": 1}, "any-secret-at-all-that-is-32-bytes-long", algorithm="HS256", headers={"kid": KID}),
    ],
    ids=["no-dots", "three-words", "empty", "alg-none", "hs256"],
)
def test_a_made_up_apple_token_is_unauthorized(token):
    assert_error(sign_in(client(), token), 401, "unauthorized")


@pytest.mark.parametrize(
    "changes",
    [
        {"aud": "com.example.another.app"},
        {"iss": "https://example.com"},
        {"exp": int(time.time()) - 3600},
        {"sub": None},
        {"exp": None},
        {"aud": None},
        {"iss": None},
    ],
    ids=["wrong-audience", "wrong-issuer", "expired", "no-sub", "no-exp", "no-aud", "no-iss"],
)
def test_apple_token_claims_are_checked(changes):
    assert_error(sign_in(client(), apple_token(**changes)), 401, "unauthorized")


def test_audience_comes_from_the_setting():
    token = apple_token(aud="com.example.renamed")
    assert_error(sign_in(client(), token), 401, "unauthorized")
    assert sign_in(client(APPLE_BUNDLE_ID="com.example.renamed"), token).status_code == 200


def test_a_key_apple_does_not_publish_is_unauthorized():
    # Right kid, wrong key: the signature check fails.
    assert_error(sign_in(client(), apple_token(key=other_key)), 401, "unauthorized")
    # A kid Apple doesn't list.
    assert_error(sign_in(client(), apple_token(key=other_key, kid="someone-else")), 401, "unauthorized")


def test_apple_rotating_keys_is_fine(apple_keys):
    apple_keys.fetch_data = lambda: jwk_set((other_key, "new-key"), (apple_key, KID))
    assert sign_in(client(), apple_token(key=other_key, kid="new-key")).status_code == 200


def test_apple_out_of_reach_is_upstream_unavailable(apple_keys):
    def down():
        raise jwt.PyJWKClientConnectionError("no route to host")

    apple_keys.fetch_data = down
    assert_error(sign_in(client()), 503, "upstream_unavailable")


def test_body_without_identity_token_is_invalid_input():
    assert_error(client().post("/v1/auth/apple", json={}), 422, "invalid_input")


@pytest.mark.parametrize("secret", ["", "too-short"])
def test_no_session_secret_is_internal_not_a_token(secret):
    message = assert_error(sign_in(client(SESSION_SECRET=secret)), 500, "internal")
    assert "SESSION_SECRET" not in message
    assert_error(client(SESSION_SECRET=secret).post("/v1/precheck", json=LISTING), 500, "internal")


# Session tokens on the /v1 routes


def test_a_session_token_works_on_every_v1_route():
    api = client()
    token = sign_in(api).json()["token"]
    headers = bearer(token)
    assert api.post("/v1/precheck", json=LISTING, headers=headers).status_code == 200
    started = appraise(api, token)
    assert started.status_code == 202, started.text
    assert api.get(f"/v1/appraisal/{started.json()['jobId']}", headers=headers).status_code == 200


@pytest.mark.parametrize(
    "headers",
    [
        None,
        {"Authorization": ""},
        {"Authorization": "Bearer"},
        {"Authorization": "Bearer abc"},
        {"Authorization": f"Basic {session_token()}"},
        {"Authorization": f"Bearer {session_token(exp=int(time.time()) - 3600)}"},
        {"Authorization": "Bearer " + jwt.encode({"sub": APPLE_USER, "iat": 1, "exp": 2_000_000_000},
                                                 "another-secret-entirely-but-long-enough!", algorithm="HS256")},
        {"Authorization": f"Bearer {session_token(sub=None)}"},
        {"Authorization": f"Bearer {session_token(exp=None)}"},
        # Apple's own token isn't a session token.
        {"Authorization": f"Bearer {apple_token()}"},
    ],
    ids=["none", "empty", "no-token", "made-up", "basic", "expired", "other-secret", "no-sub", "no-exp", "apple"],
)
def test_a_missing_or_bad_session_token_is_unauthorized(headers):
    api = client()
    assert_error(api.post("/v1/precheck", json=LISTING, headers=headers), 401, "unauthorized")
    assert_error(api.post("/v1/appraisal", data={"check": json.dumps(CHECK)}, headers=headers), 401, "unauthorized")


def test_an_edited_session_token_is_unauthorized():
    api = client()
    token = sign_in(api).json()["token"]
    for part in (1, 2):
        assert_error(api.post("/v1/precheck", json=LISTING, headers=bearer(edited(token, part))), 401, "unauthorized")


def test_tokens_stop_working_when_the_secret_changes():
    token = sign_in(client()).json()["token"]
    api = client(SESSION_SECRET="a-brand-new-secret-after-a-leak-0123456789")
    assert_error(api.post("/v1/precheck", json=LISTING, headers=bearer(token)), 401, "unauthorized")


def test_auth_disabled_is_dev_without_a_token():
    api = client(AUTH_DISABLED=True)
    assert api.post("/v1/precheck", json=LISTING).status_code == 200
    assert api.post("/v1/precheck", json=LISTING, headers={"Authorization": "Bearer abc"}).status_code == 200
    assert auth.current_user(Settings(_env_file=None, AUTH_DISABLED=True), None) == "dev"


# Daily caps


def test_second_appraisal_of_the_day_is_rate_limited_with_one_a_day():
    api = client(MAX_CHECKS_PER_DAY=1)
    token = session_token()
    assert appraise(api, token).status_code == 202
    message = assert_error(appraise(api, token), 429, "rate_limited")
    assert "(1 a day)" in message


def test_each_person_has_their_own_count():
    api = client(MAX_CHECKS_PER_DAY=1)
    assert appraise(api, session_token("person-a")).status_code == 202
    assert appraise(api, session_token("person-b")).status_code == 202
    assert_error(appraise(api, session_token("person-a")), 429, "rate_limited")


def test_the_count_starts_over_the_next_day(monkeypatch):
    api = client(MAX_CHECKS_PER_DAY=1)
    token = session_token()
    monkeypatch.setattr(auth, "today", lambda: date(2026, 11, 28))
    assert appraise(api, token).status_code == 202
    assert_error(appraise(api, token), 429, "rate_limited")
    monkeypatch.setattr(auth, "today", lambda: date(2026, 11, 28) + timedelta(days=1))
    assert appraise(api, token).status_code == 202


def test_default_cap_is_twenty():
    api = client()
    token = session_token()
    for _ in range(20):
        assert appraise(api, token).status_code == 202
    assert_error(appraise(api, token), 429, "rate_limited")


def test_an_invalid_appraisal_still_counts():
    api = client(MAX_CHECKS_PER_DAY=1)
    token = session_token()
    assert_error(api.post("/v1/appraisal", data={"check": "{}"}, headers=bearer(token)), 422, "invalid_input")
    assert_error(appraise(api, token), 429, "rate_limited")


def test_unauthorized_calls_do_not_count():
    api = client(MAX_CHECKS_PER_DAY=1)
    assert_error(appraise(api, "abc"), 401, "unauthorized")
    assert appraise(api, session_token()).status_code == 202


def test_polling_a_job_does_not_count():
    api = client(MAX_CHECKS_PER_DAY=1)
    token = session_token()
    job_id = appraise(api, token).json()["jobId"]
    for _ in range(5):
        assert api.get(f"/v1/appraisal/{job_id}", headers=bearer(token)).status_code == 200


def test_listing_reads_and_prechecks_share_a_looser_cap():
    api = client(MAX_CHECKS_PER_DAY=1)
    headers = bearer(session_token())
    for _ in range(auth.LOOKUPS_PER_CHECK):
        assert api.post("/v1/precheck", json=LISTING, headers=headers).status_code == 200
    assert_error(api.post("/v1/precheck", json=LISTING, headers=headers), 429, "rate_limited")
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
    response = api.post("/v1/listing/read", files={"screenshot": ("ad.png", png, "image/png")}, headers=headers)
    assert_error(response, 429, "rate_limited")
    # Appraisals have their own count.
    assert appraise(api, session_token()).status_code == 202


def test_auth_disabled_shares_one_dev_allowance():
    api = client(AUTH_DISABLED=True, MAX_CHECKS_PER_DAY=1)
    assert appraise(api).status_code == 202
    assert_error(appraise(api, session_token("someone-else")), 429, "rate_limited")


def test_counter_keeps_only_today():
    counter = auth.DailyCounter()
    day = date(2026, 11, 28)
    assert counter.take("a", 2, day) and counter.take("a", 2, day)
    assert not counter.take("a", 2, day)
    assert counter.used("a", day) == 2
    assert counter.take("b", 2, day + timedelta(days=1))
    assert counter.used("a", day) == 0  # yesterday's counts are gone
    assert counter.used("b", day + timedelta(days=1)) == 1


def test_day_is_kelowna_time():
    assert str(auth.DAY_ZONE) == "America/Vancouver"
