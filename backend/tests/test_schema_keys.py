import json
from uuid import UUID

from fastapi.testclient import TestClient

from app import schemas
from app.main import app
from app.services import appraisal
from app.settings import Settings, get_settings

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32


def _assert_keys(payload: dict, required: set[str], optional: set[str]) -> None:
    keys = set(payload.keys())
    assert required.issubset(keys), f"Missing required keys: {required - keys}"
    assert keys.issubset(required | optional), f"Unexpected extra keys: {keys - (required | optional)}"


def test_model_json_key_sets_and_types():
    listing_obj = schemas.ListingDetails(
        year=2014,
        make="Ford",
        model="Focus",
        trim="SE",
        kilometres=128_000,
        askingPrice=8_400,
        seller="Private",
        location="Kelowna, BC",
    )
    listing_data = listing_obj.model_dump(mode="json")
    _assert_keys(
        listing_data,
        required={"make", "model", "trim", "seller", "location"},
        optional={"year", "kilometres", "askingPrice"},
    )
    for str_key in ("make", "model", "trim", "seller", "location"):
        assert isinstance(listing_data[str_key], str)

    price_range_data = schemas.PriceRange(p10=6_800, p25=7_600, p50=8_100, p75=8_700, p90=9_400).model_dump(mode="json")
    _assert_keys(price_range_data, required={"p10", "p25", "p50", "p75", "p90"}, optional=set())

    past_ad_data = schemas.PastAd(title="2014 Focus SE", kilometres=121_000, price=8_050).model_dump(mode="json")
    _assert_keys(past_ad_data, required={"id", "title", "kilometres", "price"}, optional=set())
    UUID(past_ad_data["id"])

    complaints_data = schemas.ComplaintSummary(total=2_661, topArea="powertrain", topAreaCount=1_597).model_dump(mode="json")
    _assert_keys(complaints_data, required={"total", "topArea", "topAreaCount"}, optional=set())

    std_check_data = schemas.StandardCheck(symbol="drop", title="Fluids", detail="Check oil").model_dump(mode="json")
    _assert_keys(std_check_data, required={"symbol", "title", "detail"}, optional=set())

    precheck_data = schemas.Precheck(
        range=schemas.PriceRange(p10=6_800, p25=7_600, p50=8_100, p75=8_700, p90=9_400),
        comparableCount=120,
        pastAds=[schemas.PastAd(title="2014 Focus SE", kilometres=121_000, price=8_050)],
        complaints=schemas.ComplaintSummary(total=2_661, topArea="powertrain", topAreaCount=1_597),
        recalls=12,
        testDrive=["Check transmission"],
        questions=["Any accidents?"],
        standardChecks=[schemas.StandardCheck(symbol="drop", title="Fluids", detail="Check oil")],
    ).model_dump(mode="json")
    _assert_keys(
        precheck_data,
        required={"range", "comparableCount", "pastAds", "recalls", "testDrive", "questions", "standardChecks"},
        optional={"complaints"},
    )

    check_item_data = schemas.CheckItem(state="passed", title="VIN matches the ad", detail="Valid").model_dump(mode="json")
    _assert_keys(check_item_data, required={"id", "state", "title", "detail"}, optional=set())
    assert check_item_data["state"] in {"passed", "warning", "failed"}
    UUID(check_item_data["id"])

    red_flag_data = schemas.RedFlag(
        title="Odometer doesn't match the ad",
        detail="Mismatch",
        photoKilometres=150_000,
        repricedLow=6_000,
        repricedHigh=7_100,
    ).model_dump(mode="json")
    _assert_keys(
        red_flag_data,
        required={"title", "detail"},
        optional={"photoKilometres", "repricedLow", "repricedHigh"},
    )

    step_data = schemas.InspectionStep(
        source="model",
        title="Test the transmission",
        detail="Feel for shudder",
        reason="Top complaint area",
    ).model_dump(mode="json")
    _assert_keys(step_data, required={"id", "source", "title", "detail", "reason"}, optional=set())
    assert step_data["source"] in {"model", "photos", "recall", "standard"}
    UUID(step_data["id"])

    report_data = schemas.Report(
        offer=7_600,
        privateLow=7_600,
        privateHigh=8_700,
        tradeInLow=5_900,
        tradeInHigh=6_700,
        condition="Good",
        checks=[schemas.CheckItem(state="passed", title="VIN matches the ad", detail="Valid")],
        similarCars=["2013 Mazda3 GS"],
        redFlag=None,
        inspectionGuide=[
            schemas.InspectionStep(
                source="standard",
                title="Start it from cold",
                detail="Listen for knocks",
                reason="Standard check",
            )
        ],
    ).model_dump(mode="json")
    _assert_keys(
        report_data,
        required={"privateLow", "privateHigh", "tradeInLow", "tradeInHigh", "condition", "checks", "similarCars"},
        optional={"offer", "redFlag", "inspectionGuide"},
    )


def test_post_appraisal_with_car_check_and_eight_photos_returns_202(monkeypatch):
    async def noop_run(job, check):
        job.status = "done"
        job.photos = None

    monkeypatch.setattr(appraisal, "_run", noop_run)
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None, AUTH_DISABLED=True)

    car_check = {
        "id": "E621E1F8-C36C-495A-93FC-0C247A3E6E5F",
        "createdAt": "2026-11-28T17:00:00Z",
        "listing": {
            "year": 2014,
            "make": "Ford",
            "model": "Focus",
            "trim": "SE",
            "kilometres": 128000,
            "askingPrice": 8400,
            "seller": "Private",
            "location": "Kelowna, BC",
        },
        "step": 7,
        "precheck": None,
        "vin": "1FADP3F26EL999999",
        "photosTaken": 8,
        "report": None,
    }
    files = [(f"photo{i}", (f"photo{i}.jpg", JPEG, "image/jpeg")) for i in range(8)]

    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            res = client.post("/v1/appraisal", data={"check": json.dumps(car_check)}, files=files)
    finally:
        app.dependency_overrides.clear()

    assert res.status_code == 202
    body = res.json()
    assert "jobId" in body
    UUID(body["jobId"])