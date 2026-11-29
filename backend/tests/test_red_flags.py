import asyncio

import pytest

from app.schemas import CarCheck, ListingDetails, PriceRange
from app.services import appraisal, condition, pricing, safety, vin


VALID_VINS = [
    "1M8GDM9AXKP042788",
    "1HGCM82633A004352",
    "1FADP3K28EL000000",
]
INVALID_CHECK_DIGIT_VIN = "1HGCM82643A004352"


def _check(listing: ListingDetails, price_range: PriceRange, vin_code: str | None = None) -> CarCheck:
    return CarCheck(
        id="E621E1F8-C36C-495A-93FC-0C247A3E6E5F",
        createdAt="2026-11-28T17:00:00Z",
        listing=listing,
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


@pytest.mark.parametrize("code", VALID_VINS)
def test_valid_vins_pass_check_digit(code):
    assert vin.is_valid(code)


def test_bad_vin_check_digit_is_flagged():
    assert not vin.is_valid(INVALID_CHECK_DIGIT_VIN)
    listing = ListingDetails(year=2003, make="Honda", model="Accord", kilometres=150_000, askingPrice=6_500)
    flag = appraisal.vin_red_flag(vin.VinResult("bad_check_digit"), listing)
    assert flag is not None


def test_vin_year_or_make_mismatch_is_flagged_and_match_is_not(monkeypatch):
    listing = ListingDetails(year=2014, make="Ford", model="Focus", kilometres=128_000, askingPrice=8_400)

    async def mismatch_decode(number, *, refresh=False, save=True):
        return safety.VinDecode(
            make="FORD",
            model="Focus",
            model_year=2011,
            trim="SE",
            body_class="Sedan",
            error_code="0",
            error_text="",
        )

    monkeypatch.setattr(safety, "decode_vin", mismatch_decode)
    mismatch_res = asyncio.run(vin.check_vin("1FADP3F26EL999999", listing))
    assert mismatch_res.outcome == "mismatch"
    assert appraisal.vin_red_flag(mismatch_res, listing) is not None

    async def match_decode(number, *, refresh=False, save=True):
        return safety.VinDecode(
            make="FORD",
            model="Focus",
            model_year=2014,
            trim="SE",
            body_class="Sedan",
            error_code="0",
            error_text="",
        )

    monkeypatch.setattr(safety, "decode_vin", match_decode)
    match_res = asyncio.run(vin.check_vin("1FADP3F26EL999999", listing))
    assert match_res.outcome == "matches"
    assert appraisal.vin_red_flag(match_res, listing) is None


def test_odometer_photo_threshold_uses_appraisal_constants():
    ad_km = 100_000
    # Just within both ODOMETER_SHARE and ODOMETER_KM -> not flagged
    within_km = ad_km + min(appraisal.ODOMETER_KM, int(ad_km * appraisal.ODOMETER_SHARE))
    assert not appraisal.odometer_differs(ad_km, within_km)

    # Exceeding both ODOMETER_SHARE and ODOMETER_KM -> flagged
    exceeding_km = ad_km + max(appraisal.ODOMETER_KM + 1, int(ad_km * appraisal.ODOMETER_SHARE) + 100)
    assert appraisal.odometer_differs(ad_km, exceeding_km)


def test_asking_price_below_p10_adds_warning(monkeypatch):
    price_range = PriceRange(p10=7_000, p25=7_600, p50=8_100, p75=8_700, p90=9_400)
    monkeypatch.setattr(pricing, "round_to", lambda val, step: int(round(val / step) * step))

    low_check = _check(
        ListingDetails(year=2014, make="Ford", model="Focus", kilometres=128_000, askingPrice=price_range.p10 - 500),
        price_range,
    )
    low_report = asyncio.run(appraisal.appraise(low_check, {}))
    assert any(item.title == "Asking price is far below similar cars" and item.state == "warning" for item in low_report.checks)

    ok_check = _check(
        ListingDetails(year=2014, make="Ford", model="Focus", kilometres=128_000, askingPrice=price_range.p10 + 500),
        price_range,
    )
    ok_report = asyncio.run(appraisal.appraise(ok_check, {}))
    assert not any(item.title == "Asking price is far below similar cars" for item in ok_report.checks)


@pytest.mark.skip(reason="Title status isn't checked yet: the listing reader doesn't read it (README, Known limits)")
def test_rebuilt_or_salvage_title_flag():
    pass