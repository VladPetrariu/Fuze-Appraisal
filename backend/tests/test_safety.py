"""Tests for app.services.safety.

The offline tests answer every HTTP call from tests/fixtures/nhtsa/: real answers saved on
Nov 28, 2026, cut to a few results each, with the counts set to match. The network test, run
with `pytest -m network`, checks the live APIs against the numbers in issue #4.
"""

import asyncio
import json
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from app.errors import ApiError
from app.schemas import ComplaintSummary
from app.services import safety

FIXTURES = Path(__file__).parent / "fixtures" / "nhtsa"


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def run(coroutine):
    return asyncio.run(coroutine)


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Every test starts with an empty cache folder and memory, and no pause between retries."""
    monkeypatch.setattr(safety, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(safety, "_memory", {})
    monkeypatch.setattr(safety, "_client", None)
    monkeypatch.setattr(safety, "RETRY_PAUSE_SECONDS", 0)
    monkeypatch.setattr(safety, "_model_lists", {})


def serve(monkeypatch, respond: Callable[[httpx.Request], httpx.Response]) -> list[httpx.Request]:
    """Answer the service's HTTP calls with `respond`; returns the list of requests made."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return respond(request)

    monkeypatch.setattr(safety, "_transport", httpx.MockTransport(handler))
    monkeypatch.setattr(safety, "_client", None)
    return requests


def run_with(monkeypatch, respond, make, model, year):
    """safety_record for one car, with the service's HTTP calls answered by `respond`."""
    serve(monkeypatch, respond)
    return run(safety.safety_record(make, model, year))


def focus_apis(request: httpx.Request) -> httpx.Response:
    """The 2014 Focus samples for complaints and NHTSA recalls, the F-150 one for Transport Canada."""
    if request.url.path.endswith("/complaintsByVehicle"):
        return httpx.Response(200, json=fixture("complaints_ford_focus_2014.json"))
    if request.url.path.endswith("/recallsByVehicle"):
        return httpx.Response(200, json=fixture("recalls_ford_focus_2014.json"))
    if request.url.host == "data.tc.gc.ca":
        return httpx.Response(200, json=fixture("tc_recalls_ford_f-150_2015.json"))
    if request.url.path.endswith("/products/vehicle/models"):
        return httpx.Response(200, json={"count": 0, "results": []})
    raise AssertionError(f"unexpected call to {request.url}")


def offline(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("network is off", request=request)


def complaint_calls(requests: list[httpx.Request]) -> list[httpx.Request]:
    return [r for r in requests if r.url.path.endswith("/complaintsByVehicle")]


# --- Reading the answers ------------------------------------------------------------------


def test_components_split_on_bare_commas_only():
    assert safety.split_components("POWER TRAIN,ENGINE") == ["POWER TRAIN", "ENGINE"]
    # A comma followed by a space is part of the name.
    assert safety.split_components("FUEL SYSTEM, GASOLINE,POWER TRAIN") == ["FUEL SYSTEM, GASOLINE", "POWER TRAIN"]
    assert safety.split_components("") == []
    assert safety.split_components(None) == []


@pytest.mark.parametrize(
    ("component", "area"),
    [
        ("POWER TRAIN", "powertrain"),
        ("STEERING", "steering"),
        ("VISIBILITY/WIPER", "visibility and wipers"),
        ("AIR BAGS", "air bags"),
        ("FORWARD COLLISION AVOIDANCE", "forward collision avoidance"),
        ("ENGINE", "engine"),
        ("ELECTRICAL SYSTEM", "electrical system"),
        ("FUEL/PROPULSION SYSTEM", "fuel and propulsion system"),
        # Anything else: lowercase, "/" read as "and".
        ("SERVICE BRAKES", "service brakes"),
        ("BODY/FRAME", "body and frame"),
        # A name with a comma inside counts as its system.
        ("FUEL SYSTEM, GASOLINE", "fuel system"),
        ("SERVICE BRAKES, HYDRAULIC", "service brakes"),
        ("UNKNOWN OR OTHER", "unknown or other"),
    ],
)
def test_friendly_area_names(component, area):
    assert safety.friendly_area(component) == area


def test_complaints_count_each_listed_area_and_skip_unknown_or_other():
    summary, top_areas, _ = safety.summarize_complaints(fixture("complaints_ford_focus_2014.json"))
    # 15 complaints; "UNKNOWN OR OTHER" is the most common component (6), so it's skipped.
    assert summary == ComplaintSummary(total=15, topArea="powertrain", topAreaCount=6)
    assert top_areas == [("powertrain", 6), ("engine", 3), ("fuel system", 2)]


def test_samples_are_the_newest_top_area_complaints_cut_to_400_characters():
    body = fixture("complaints_ford_focus_2014.json")
    _, _, samples = safety.summarize_complaints(body)
    powertrain = sorted(
        (r for r in body["results"] if "POWER TRAIN" in r["components"]),
        key=lambda r: datetime.strptime(r["dateComplaintFiled"], "%m/%d/%Y"),
        reverse=True,
    )
    assert len(powertrain) == 6 and len(samples) == 5  # the oldest one is left out
    assert all(len(sample) <= 400 for sample in samples)
    assert any(sample.endswith("…") for sample in samples)
    for sample, complaint in zip(samples, powertrain):
        assert " ".join(complaint["summary"].split()).startswith(sample.removesuffix("…"))


def test_transport_canada_counts_distinct_recall_numbers():
    # 5 rows, the last one repeating the first recall number.
    assert safety.count_tc_recalls(fixture("tc_recalls_ford_f-150_2015.json")) == 4
    assert safety.count_tc_recalls(fixture("tc_no_records.json")) == 0


def test_model_spellings_to_try():
    assert safety.model_variants("F-150") == ["F-150", "f-150", "f150", "f 150"]
    assert safety.model_variants("F150") == ["F150", "f150", "f-150", "f 150"]
    assert safety.model_variants("Model 3") == ["Model 3", "model 3", "model3", "model-3"]
    assert safety.model_variants("focus") == ["focus"]


# --- safety_record --------------------------------------------------------------------------


def test_safety_record_from_the_three_sources(monkeypatch):
    serve(monkeypatch, focus_apis)
    record = run(safety.safety_record("Ford", "Focus", 2014))
    assert record.complaints == ComplaintSummary(total=15, topArea="powertrain", topAreaCount=6)
    assert record.top_areas == [("powertrain", 6), ("engine", 3), ("fuel system", 2)]
    assert len(record.sample_complaints) == 5
    assert record.nhtsa_recalls == 3
    assert record.recall_components == [
        "FUEL SYSTEM, GASOLINE:STORAGE",
        "FUEL SYSTEM, GASOLINE:STORAGE",
        "ELECTRICAL SYSTEM:WIRING",
    ]
    assert record.tc_recalls == 4


def test_http_400_with_count_0_under_every_spelling_means_no_complaint_records(monkeypatch):
    def respond(request):
        if request.url.path.endswith("/complaintsByVehicle"):
            return httpx.Response(400, json=fixture("complaints_no_records.json"))
        return focus_apis(request)

    requests = serve(monkeypatch, respond)
    record = run(safety.safety_record("Ford", "F-150", 2015))
    assert record.complaints is None  # "no records found", never zero problems
    assert record.top_areas == [] and record.sample_complaints == []
    assert record.nhtsa_recalls == 3
    tried = [r.url.params["model"] for r in complaint_calls(requests)]
    assert tried == ["F-150", "f-150", "f150", "f 150"]


def test_the_first_spelling_with_records_is_used(monkeypatch):
    def respond(request):
        path = request.url.path
        if path.endswith("/complaintsByVehicle") or path.endswith("/recallsByVehicle"):
            if request.url.params["model"] != "f-150":
                name = "complaints" if path.endswith("/complaintsByVehicle") else "recalls"
                return httpx.Response(400, json=fixture(f"{name}_no_records.json"))
        elif "/model-name/f-150/" not in path:
            return httpx.Response(200, json=fixture("tc_no_records.json"))
        return focus_apis(request)

    record = run_with(monkeypatch, respond, "ford", "F150", 2015)
    assert record.complaints is not None and record.complaints.total == 15
    assert record.nhtsa_recalls == 3
    assert record.tc_recalls == 4


MINI_2015_MODELS = ["COOPER HARDTOP", "COOPER COUNTRYMAN", "COOPER S COUNTRYMAN",
                    "COOPER S COUNTRYMAN ALL4", "COOPER PACEMAN", "CLUBMAN"]


def test_listed_names_that_contain_the_model():
    assert safety.listed_matches("Countryman", MINI_2015_MODELS) == [
        "COOPER COUNTRYMAN", "COOPER S COUNTRYMAN", "COOPER S COUNTRYMAN ALL4"]
    assert safety.listed_matches("Clubman", MINI_2015_MODELS) == []  # exact name: already tried
    assert safety.listed_matches("Man", MINI_2015_MODELS) == []  # whole words only
    # The ad's model carries the trim, in another order than NHTSA's name.
    assert safety.listed_matches("Countryman S ALL4", MINI_2015_MODELS)[0] == "COOPER S COUNTRYMAN ALL4"
    # Trim words NHTSA never uses: fall back to the first word.
    assert safety.listed_matches("Countryman Sport Pkg", MINI_2015_MODELS) == safety.listed_matches(
        "Countryman", MINI_2015_MODELS
    )


def test_a_model_nhtsa_files_under_a_longer_name_is_found(monkeypatch):
    """The 2015 MINI Countryman: NHTSA files its complaints under "COOPER COUNTRYMAN"."""
    def respond(request):
        path, params = request.url.path, request.url.params
        if path.endswith("/products/vehicle/models"):
            assert params["make"] == "MINI" and params["modelYear"] == "2015"
            return httpx.Response(200, json={"count": 6, "results": [
                {"modelYear": "2015", "make": "MINI", "model": m} for m in MINI_2015_MODELS]})
        if path.endswith("/complaintsByVehicle"):
            if params["model"] != "COOPER COUNTRYMAN":
                return httpx.Response(200, json=fixture("complaints_no_records.json"))
            return httpx.Response(200, json=fixture("complaints_ford_focus_2014.json"))
        if path.endswith("/recallsByVehicle"):
            if params["model"] != "COOPER S COUNTRYMAN":
                return httpx.Response(200, json=fixture("recalls_no_records.json"))
            return httpx.Response(200, json=fixture("recalls_ford_focus_2014.json"))
        return httpx.Response(200, json=fixture("tc_no_records.json"))

    requests = serve(monkeypatch, respond)
    record = run(safety.safety_record("MINI", "Countryman", 2015))
    assert record.complaints is not None and record.complaints.total == 15
    assert record.nhtsa_recalls == 3
    tried = [r.url.params["model"] for r in complaint_calls(requests)]
    assert tried == ["Countryman", "countryman", "COOPER COUNTRYMAN"]
    recall_tried = [r.url.params["model"] for r in requests if r.url.path.endswith("/recallsByVehicle")]
    assert recall_tried == ["Countryman", "countryman", "COOPER COUNTRYMAN", "COOPER S COUNTRYMAN"]


def test_transport_canada_down_gives_none_and_the_rest_still_works(monkeypatch):
    def respond(request):
        if request.url.host == "data.tc.gc.ca":
            return httpx.Response(503)
        return focus_apis(request)

    record = run_with(monkeypatch, respond, "ford", "focus", 2014)
    assert record.tc_recalls is None
    assert record.complaints is not None and record.complaints.topArea == "powertrain"
    assert record.nhtsa_recalls == 3


def test_each_call_is_retried_once(monkeypatch):
    tries: Counter[str] = Counter()

    def respond(request):
        tries[request.url.host + request.url.path] += 1
        if tries[request.url.host + request.url.path] == 1:
            raise httpx.ReadTimeout("slow Wi-Fi", request=request)
        return focus_apis(request)

    record = run_with(monkeypatch, respond, "ford", "focus", 2014)
    assert record.complaints is not None and record.tc_recalls == 4
    assert set(tries.values()) == {2}


def test_network_off_and_empty_cache_raises_upstream_unavailable(monkeypatch):
    requests = serve(monkeypatch, offline)
    with pytest.raises(ApiError) as caught:
        run(safety.safety_record("ford", "focus", 2014))
    assert caught.value.code == "upstream_unavailable"
    assert caught.value.status_code == 503
    assert len(complaint_calls(requests)) == 2  # one try and one retry


def test_unreadable_nhtsa_answer_is_not_turned_into_no_records(monkeypatch):
    def respond(request):
        if request.url.path.endswith("/complaintsByVehicle"):
            return httpx.Response(400, text="<html>Bad Request</html>")
        return focus_apis(request)

    serve(monkeypatch, respond)
    with pytest.raises(ApiError) as caught:
        run(safety.safety_record("ford", "focus", 2014))
    assert caught.value.code == "upstream_unavailable"


def test_a_cached_record_answers_with_the_network_off(monkeypatch):
    serve(monkeypatch, focus_apis)
    online = run(safety.safety_record("Ford", "Focus", 2014))
    assert (safety.CACHE_DIR / "safety" / "ford_focus_2014.json").is_file()

    monkeypatch.setattr(safety, "_memory", {})  # as if the server restarted
    requests = serve(monkeypatch, offline)
    assert run(safety.safety_record("ford", "focus", 2014)) == online
    assert requests == []  # fresh, so nothing was asked


def test_an_old_cached_record_is_still_used_when_the_apis_are_down(monkeypatch):
    serve(monkeypatch, focus_apis)
    online = run(safety.safety_record("ford", "focus", 2014))
    path = safety.CACHE_DIR / "safety" / "ford_focus_2014.json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    saved["fetched_at"] = (datetime.now(UTC) - timedelta(days=30)).isoformat()
    path.write_text(json.dumps(saved), encoding="utf-8")

    monkeypatch.setattr(safety, "_memory", {})
    requests = serve(monkeypatch, offline)
    assert run(safety.safety_record("ford", "focus", 2014)) == online
    assert requests  # it tried to refresh first


def test_cache_file_names():
    assert safety._record_key("Tesla", "Model 3", 2019) == "tesla_model_3_2019"
    assert safety._record_key("Ford", "F-150", 2015) == "ford_f-150_2015"
    assert safety._record_key("ford", "../../etc", 2015) == "ford_etc_2015"


# --- decode_vin -------------------------------------------------------------------------------


def test_vin_decode(monkeypatch):
    serve(monkeypatch, lambda request: httpx.Response(200, json=fixture("vpic_1FADP3F26EL999999.json")))
    decode = run(safety.decode_vin(" 1fadp3f26el999999 "))
    assert decode == safety.VinDecode(
        make="FORD",
        model="Focus",
        model_year=2014,
        trim="SE",
        body_class="Sedan/Saloon",
        error_code="0",
        error_text="0 - VIN decoded clean. Check Digit (9th position) is correct",
    )
    assert decode.decoded_clean
    assert (safety.CACHE_DIR / "vin" / "1FADP3F26EL999999.json").is_file()

    monkeypatch.setattr(safety, "_memory", {})
    serve(monkeypatch, offline)
    assert run(safety.decode_vin("1FADP3F26EL999999")) == decode  # from the file


def test_vin_decode_offline_without_cache_gives_none(monkeypatch):
    serve(monkeypatch, offline)
    assert run(safety.decode_vin("1FADP3F26EL999999")) is None


def test_text_that_is_not_a_vin_is_not_looked_up(monkeypatch):
    requests = serve(monkeypatch, offline)
    assert run(safety.decode_vin("1FADP3F26EL99999")) is None  # 16 characters
    assert run(safety.decode_vin("1FADP3F26EL99999O")) is None  # a VIN never has an O
    assert run(safety.decode_vin("../../../etc/passwd")) is None
    assert requests == []


# --- Live check -------------------------------------------------------------------------------

# Issue #4's table: the live APIs on Nov 27 and 28, 2026. Counts only grow, so they're checked
# with >=; the top areas must match exactly.
EXPECTED = [
    ("ford", "focus", 2014, 2661, "powertrain", 1597, 12),
    ("honda", "civic", 2016, 1084, "steering", 447, 5),
    ("tesla", "model 3", 2019, 628, "forward collision avoidance", 171, 22),
    ("subaru", "outback", 2015, 510, "visibility and wipers", 130, 5),
    ("toyota", "corolla", 2014, 271, "air bags", 69, 2),
]


@pytest.mark.network
def test_live_apis_match_the_values_checked_in_issue_4():
    async def check():
        try:
            for make, model, year, total, area, area_count, recalls in EXPECTED:
                record = await safety.safety_record(make, model, year)
                assert record.complaints is not None, (make, model)
                assert record.complaints.total >= total, (make, model)
                assert record.complaints.topArea == area, (make, model)
                assert record.complaints.topAreaCount >= area_count, (make, model)
                assert record.nhtsa_recalls >= recalls, (make, model)
                assert len(record.recall_components) == record.nhtsa_recalls
                assert 1 <= len(record.sample_complaints) <= 5
                if (make, model) == ("ford", "focus"):
                    assert record.tc_recalls is not None and record.tc_recalls >= 13

            f150 = await safety.safety_record("ford", "f-150", 2015)
            assert f150.complaints is None  # NHTSA has no complaint records under any spelling
            assert f150.nhtsa_recalls >= 14
            assert f150.tc_recalls is not None and f150.tc_recalls >= 15

            decode = await safety.decode_vin("1FADP3F26EL999999")
            assert decode is not None
            assert (decode.make, decode.model, decode.model_year, decode.trim, decode.error_code) == (
                "FORD", "Focus", 2014, "SE", "0",
            )
        finally:
            await safety.close_client()

    run(check())
