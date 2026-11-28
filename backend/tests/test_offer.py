import asyncio

from app.schemas import CarCheck, ListingDetails, PriceRange, RedFlag
from app.services import appraisal, condition, pricing, safety, vin


def _make_check(*, asking_price: int, price_range: PriceRange, vin_code: str | None = None) -> CarCheck:
    return CarCheck(
        id="E621E1F8-C36C-495A-93FC-0C247A3E6E5F",
        createdAt="2026-11-28T17:00:00Z",
        listing=ListingDetails(
            year=2014,
            make="Ford",
            model="Focus",
            trim="SE",
            kilometres=128_000,
            askingPrice=asking_price,
            seller="Private",
            location="Kelowna, BC",
        ),
        step=7,
        precheck={
            "range": price_range.model_dump(),
            "comparableCount": 100,
            "pastAds": [],
            "complaints": None,
            "recalls": 0,
            "testDrive": [],
            "questions": [],
            "standardChecks": [],
        },
        vin=vin_code,
        photosTaken=0,
    )


def test_offer_is_p25_when_asking_above_p25(monkeypatch):
    price_range = PriceRange(p10=6_500, p25=7_600, p50=8_100, p75=8_700, p90=9_400)
    monkeypatch.setattr(pricing, "round_to", lambda val, step: int(round(val / step) * step))
    check = _make_check(asking_price=8_400, price_range=price_range)
    report = asyncio.run(appraisal.appraise(check, {}))
    assert report.offer == price_range.p25


def test_offer_is_asking_price_when_asking_below_p25(monkeypatch):
    price_range = PriceRange(p10=6_500, p25=7_600, p50=8_100, p75=8_700, p90=9_400)
    monkeypatch.setattr(pricing, "round_to", lambda val, step: int(round(val / step) * step))
    check = _make_check(asking_price=7_000, price_range=price_range)
    report = asyncio.run(appraisal.appraise(check, {}))
    assert report.offer == 7_000


def test_offer_is_none_when_any_red_flag_is_present(monkeypatch):
    price_range = PriceRange(p10=6_500, p25=7_600, p50=8_100, p75=8_700, p90=9_400)
    monkeypatch.setattr(pricing, "round_to", lambda val, step: int(round(val / step) * step))

    async def fake_grade(photos, listing, top_area):
        return condition.Grading(
            condition="Good",
            odometer_km=160_000,
            odometer_raw=160_000,
            odometer_unit_known=True,
            findings=[],
            model_test=None,
        )

    monkeypatch.setattr(condition, "grade_photos", fake_grade)
    monkeypatch.setattr(pricing, "predict_range", lambda listing: PriceRange(p10=5_000, p25=5_800, p50=6_300, p75=6_900, p90=7_500))

    check = _make_check(asking_price=8_400, price_range=price_range)
    photos = {condition.DASHBOARD: condition.Photo(b"\xff\xd8\xff\xe0" + b"\x00" * 16, "image/jpeg")}
    report = asyncio.run(appraisal.appraise(check, photos))
    assert isinstance(report.redFlag, RedFlag)
    assert report.offer is None