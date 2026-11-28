"""Fakes shared by the route tests, so pytest never calls the price model, NHTSA or Claude."""

import pytest

from app import auth, sample_data
from app.schemas import ListingDetails
from app.services import advice, comps, pricing, safety


def focus_record(**changes) -> safety.SafetyRecord:
    """The 2014 Focus's safety record as #4 returns it, with the counts MockData.swift quotes."""
    record = safety.SafetyRecord(
        complaints=sample_data.focus_precheck.complaints,
        top_areas=[("powertrain", 1_597), ("engine", 412), ("electrical system", 301)],
        sample_complaints=[
            "THE TRANSMISSION SHUDDERS WHEN ACCELERATING FROM A STOP.",
            "CAR HESITATES AND JERKS IN STOP AND GO TRAFFIC. DEALER REPLACED THE CLUTCH TWICE.",
        ],
        nhtsa_recalls=sample_data.focus_precheck.recalls,
        recall_components=["POWER TRAIN:AUTOMATIC TRANSMISSION"],
        tc_recalls=13,
    )
    return record.model_copy(update=changes)


@pytest.fixture(name="focus_record")
def focus_record_fixture():
    """focus_record itself, for tests that build a changed copy."""
    return focus_record


@pytest.fixture
def sample_sources(monkeypatch):
    """Pricing, comps, safety and the advice answer with MockData's 2014 Focus sample, so the
    precheck route returns exactly tests/fixtures/precheck.json."""
    sample = sample_data.focus_precheck

    def predict_range(listing: ListingDetails):
        return sample.range

    def find_comps(listing: ListingDetails):
        return sample.comparableCount, sample.pastAds

    async def safety_record(make: str, model: str, year: int, **kwargs):
        return focus_record()

    async def precheck_advice(listing: ListingDetails, record: safety.SafetyRecord, **kwargs):
        return list(sample.testDrive), list(sample.questions)

    monkeypatch.setattr(pricing, "predict_range", predict_range)
    monkeypatch.setattr(comps, "find_comps", find_comps)
    monkeypatch.setattr(safety, "safety_record", safety_record)
    monkeypatch.setattr(advice, "precheck_advice", precheck_advice)


@pytest.fixture(autouse=True)
def fresh_daily_caps():
    """Every test starts with no appraisals or lookups used today (#12). With AUTH_DISABLED=1
    every caller is "dev", so without this the tests would share one day's allowance."""
    auth.appraisals.clear()
    auth.lookups.clear()
    yield
    auth.appraisals.clear()
    auth.lookups.clear()
