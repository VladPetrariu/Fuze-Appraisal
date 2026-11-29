"""Fixed sample answers, copied from ios/FuzeAppraisals/Models/MockData.swift.

The 2014 Ford Focus example: `focus_listing` (MockData.focusListing), `focus_precheck`
(MockData.focusPrecheck) and `focus_report`, which is what MockData.report(for:) returns for
that car with a valid VIN and all eight walk-around photos. Only the tests and
tests/fixtures/*.json use them; the routes answer from the real services. The prices are
samples; the complaint and recall counts are the real NHTSA figures MockData.swift quotes.

The IDs are fixed so the answers and tests/fixtures/*.json stay the same between runs.
Regenerate the fixtures after changing anything here: `python -m app.sample_data`.
"""

import json
from pathlib import Path
from uuid import UUID

from .schemas import (
    CheckItem,
    ComplaintSummary,
    InspectionStep,
    ListingDetails,
    PastAd,
    Precheck,
    PriceRange,
    Report,
    StandardCheck,
)


def _id(n: int) -> UUID:
    return UUID(f"5a3e0000-0000-4000-8000-{n:012x}")


focus_listing = ListingDetails(
    year=2014,
    make="Ford",
    model="Focus",
    trim="SE",
    kilometres=128_000,
    askingPrice=8_400,
    seller="Private",
    location="Kelowna, BC",
)

standard_checks = [
    StandardCheck(symbol="circle.circle", title="Tires", detail="Even wear across each tire, and plenty of tread."),
    StandardCheck(symbol="magnifyingglass", title="Rust", detail="Wheel arches, rocker panels and under the doors."),
    StandardCheck(symbol="drop", title="Fluids", detail="Clean oil on the dipstick, no drips underneath."),
    StandardCheck(symbol="gauge.with.needle", title="Warning lights", detail="All lights go out once the engine is running."),
]

focus_precheck = Precheck(
    range=PriceRange(p10=6_800, p25=7_600, p50=8_100, p75=8_700, p90=9_400),
    comparableCount=1_240,
    pastAds=[
        PastAd(id=_id(1), title="2014 Focus SE", kilometres=121_000, price=8_050),
        PastAd(id=_id(2), title="2015 Focus SE", kilometres=140_000, price=7_400),
        PastAd(id=_id(3), title="2013 Focus Titanium", kilometres=115_000, price=8_300),
    ],
    complaints=ComplaintSummary(total=2_661, topArea="powertrain", topAreaCount=1_597),
    recalls=12,
    testDrive=[
        "Pull away gently from a stop. Does it shudder or hesitate?",
        "Drive in stop-and-go traffic for a few minutes.",
    ],
    questions=["Has the transmission or clutch been repaired?", "Any accidents?", "Do you have service records?"],
    standardChecks=standard_checks,
)

focus_report = Report(
    offer=7_600,  # min(p25, asking)
    privateLow=7_600,  # p25
    privateHigh=8_700,  # p75
    tradeInLow=5_900,  # p25 x 0.78, to the nearest hundred
    tradeInHigh=6_700,  # p75 x 0.77, to the nearest hundred
    condition="Good",
    checks=[
        CheckItem(id=_id(101), state="passed", title="VIN matches the ad", detail="Check digit is valid"),
        CheckItem(id=_id(102), state="passed", title="Odometer matches the ad", detail="Photo reads 128,140 km"),
        CheckItem(id=_id(103), state="warning", title="12 recalls on this model", detail="Ask for proof the work was done"),
    ],
    similarCars=["2013 Mazda3 GS", "2013 Hyundai Elantra GL", "2012 Honda Civic LX"],
    redFlag=None,
    inspectionGuide=[
        InspectionStep(
            id=_id(201),
            source="photos",
            title="Look closely at the front left tire",
            detail="Your photo shows wear on the inside edge. Check the other three, and ask when the alignment was last done.",
            reason="From your walk-around photos.",
        ),
        InspectionStep(
            id=_id(202),
            source="model",
            title="Test the transmission",
            detail="Pull away gently from a stop several times, then drive in stop-and-go traffic. Feel for shudder or hesitation.",
            reason="1,597 of 2,661 owner complaints about the 2014 Focus are about the powertrain.",
        ),
        InspectionStep(
            id=_id(203),
            source="recall",
            title="Ask for proof of the recall work",
            detail="Ask for the dealer receipts, or look the VIN up on the maker's recall page.",
            reason="12 recalls cover this model in NHTSA's records.",
        ),
        InspectionStep(
            id=_id(204),
            source="standard",
            title="Start it from cold",
            detail="Ask the seller not to warm it up before you arrive. Listen for rattles at start-up and watch the warning lights.",
            reason="A standard check for any used car.",
        ),
        InspectionStep(
            id=_id(205),
            source="standard",
            title="Look underneath and check the fluids",
            detail="Look for drips where it was parked, and clean oil on the dipstick.",
            reason="A standard check for any used car.",
        ),
    ],
)

FIXTURES = {
    "listing.json": focus_listing,
    "precheck.json": focus_precheck,
    "report.json": focus_report,
}


def write_fixtures(folder: Path = Path(__file__).resolve().parents[1] / "tests" / "fixtures") -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, model in FIXTURES.items():
        text = json.dumps(model.model_dump(mode="json"), indent=2, ensure_ascii=False)
        (folder / name).write_text(text + "\n", encoding="utf-8")
        print(f"wrote {folder / name}")


if __name__ == "__main__":
    write_fixtures()
