"""The appraisal (#9): an in-memory job store, and the report at the end of a check.

POST /v1/appraisal starts a job and answers 202 straight away; the app polls GET
/v1/appraisal/{jobId} every 1.5 s until the job is done or failed. A job:

1. Uses the check's precheck, or makes one with #7's code when the app sent none.
2. Checks the VIN (check digit, then NHTSA's decode against the ad) and grades the photos with
   Claude, at the same time.
3. Looks for red flags we can check, in this order, and the first one found holds the offer:
   the VIN's check digit is wrong, the VIN's year or make differs from the ad, or the odometer
   photo disagrees with the ad by more than 5% and more than 3,000 km. An asking price below P10
   only adds a warning: the app's price verdict already calls it suspiciously low, and a cheap
   car isn't proof that anything is wrong. Title status (rebuilt or salvage) isn't checked: the
   ad reader (#6) doesn't read it yet.
4. Builds the report: offer = min(P25, asking price) with no red flag; the private-sale range is
   P25 to P75; the checks; and the inspection guide, built in code from Claude's photo findings,
   this model's complaints, recalls and two standard checks.

Every number in the report comes from the price model (#5), NHTSA (#4) or the ad, inserted here.
Claude writes only the photo findings' and the model test's titles and details, with no digits.

Jobs live in this process's memory, so the server must run as one process (one uvicorn worker).
Each job's photos are kept on the job only while it runs and are dropped when it ends; they are
never written to disk or logged. Jobs are dropped 30 minutes after they start.
"""

import asyncio
import logging
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID, uuid4

from ..errors import ApiError
from ..schemas import (
    AppraisalJob,
    CarCheck,
    CheckItem,
    ErrorBody,
    InspectionStep,
    ListingDetails,
    Precheck,
    PriceRange,
    RedFlag,
    Report,
)
from . import condition, pricing, similar, tradein, vin
from . import precheck as precheck_service
from .condition import Grading, Photo

logger = logging.getLogger("fuze.appraisal")

JOB_TTL_SECONDS = 30 * 60
# The odometer photo disagrees with the ad when it's off by more than both of these.
ODOMETER_SHARE = 0.05
ODOMETER_KM = 3_000
GUIDE_STEPS = 5
INTERNAL = "Something went wrong on our side. Try again."
STANDARD_REASON = "A standard check for any used car."
PHOTO_REASON = "From your walk-around photos."
NO_COMPLAINTS_REASON = "No complaint records were found for this model, which can mean missing records."

# MockData.modelTest: a test-drive check for the three areas the app's samples cover.
MODEL_TESTS = {
    "powertrain": (
        "Test the transmission",
        "Pull away gently from a stop several times, then drive in stop-and-go traffic. "
        "Feel for shudder or hesitation.",
    ),
    "steering": (
        "Test the steering",
        "Turn the wheel all the way each way while parked, then on a slow drive. "
        "Listen for clicks and feel for stiffness.",
    ),
    "visibility and wipers": (
        "Check the windshield and wipers",
        "Run the wipers at every speed and look along the windshield for cracks.",
    ),
}
GENERIC_MODEL_TEST = "Test what owners complain about"
GENERIC_TEST_DRIVE = "Start it from cold and listen for knocks or rattles as it warms up."

Status = Literal["queued", "running", "done", "failed"]


# The job store


@dataclass
class Job:
    id: UUID
    created_at: float  # clock() seconds
    photos: dict[int, Photo] | None  # dropped when the job ends
    status: Status = "queued"
    report: Report | None = None
    error: ErrorBody | None = None
    task: asyncio.Task | None = field(default=None, repr=False)

    def view(self) -> AppraisalJob:
        return AppraisalJob(status=self.status, report=self.report, error=self.error)


jobs: dict[UUID, Job] = {}
# A function, so tests can move time on.
clock = time.monotonic


def prune() -> None:
    """Drop every job that started more than 30 minutes ago."""
    cutoff = clock() - JOB_TTL_SECONDS
    for job_id in [job_id for job_id, job in jobs.items() if job.created_at <= cutoff]:
        job = jobs.pop(job_id)
        if job.task is not None and not job.task.done():
            job.task.cancel()
        job.photos = None


def start(check: CarCheck, photos: Mapping[int, Photo]) -> UUID:
    """Queue an appraisal of this check and its photos (keyed by WalkAroundShot.all index), to
    run on this event loop. Answers with the job's id straight away."""
    prune()
    job = Job(id=uuid4(), created_at=clock(), photos=dict(photos))
    jobs[job.id] = job
    job.task = asyncio.create_task(_run(job, check))
    return job.id


def find(job_id: UUID) -> Job | None:
    prune()
    return jobs.get(job_id)


async def _run(job: Job, check: CarCheck) -> None:
    """Run one job to done or failed. Never raises."""
    job.status = "running"
    started = time.monotonic()
    photo_count = len(job.photos or {})
    try:
        report = await appraise(check, job.photos or {})
    except ApiError as exc:
        job.status, job.error = "failed", ErrorBody(code=exc.code, message=exc.message)
    except asyncio.CancelledError:
        job.status, job.error = "failed", ErrorBody(code="internal", message=INTERNAL)
        raise
    except Exception:
        # The traceback and the job, never the check or the photos.
        logger.exception("Appraisal %s: unexpected error", str(job.id)[:8])
        job.status, job.error = "failed", ErrorBody(code="internal", message=INTERNAL)
    else:
        job.status, job.report = "done", report
    finally:
        job.photos = None
    if job.error is not None:
        outcome = job.error.code
    else:
        outcome = f"red flag: {job.report.redFlag.title}" if job.report.redFlag else "no red flag"
    logger.info("Appraisal %s %s in %.1f s with %d photos (%s)",
                str(job.id)[:8], job.status, time.monotonic() - started, photo_count, outcome)


# The report


def similar_for(listing: ListingDetails, p50: int) -> list[str]:
    """The report's "Same money, other cars". Never fails the report: [] on any error."""
    if listing.year is None or not p50:
        return []
    try:
        return similar.similar_cars(listing.make, listing.model, listing.year, p50, similar.listings())
    except Exception:
        logger.exception("Similar cars failed; the report goes on without them")
        return []


def placeholder_trade_in(price_range: PriceRange) -> tuple[int, int]:
    """MockData's trade-in factors on the private-sale range: what the report used before #27."""
    return pricing.round_to(price_range.p25 * 0.78, 100), pricing.round_to(price_range.p75 * 0.77, 100)


def trade_in_for(listing: ListingDetails, price_range: PriceRange, condition_word: str) -> tuple[int, int]:
    """The report's trade-in range (#27). Never fails the report: the placeholder on any error.

    trade_in_estimate() itself falls back to the same factors when the model has too few
    similar sales or its range isn't below the private one. Body type and transmission aren't
    known yet, so they're left unknown. It uses the ad's kilometres, like the private range shown.
    """
    if listing.year is None or listing.kilometres is None or not (price_range.p25 and price_range.p75):
        return placeholder_trade_in(price_range)
    try:
        estimate = tradein.trade_in_estimate(
            listing.year, listing.make, listing.model, listing.kilometres, condition_word,
            price_range.p25, price_range.p75,
        )
    except Exception:
        logger.exception("Trade-in estimate failed; the report uses the placeholder")
        return placeholder_trade_in(price_range)
    return estimate.low, estimate.high


async def appraise(check: CarCheck, photos: Mapping[int, Photo]) -> Report:
    """The report for a check and its walk-around photos (keyed by WalkAroundShot.all index)."""
    listing = check.listing
    precheck = check.precheck or await precheck_service.build_precheck(listing)
    top_area = precheck.complaints.topArea if precheck.complaints else None

    async def check_vin() -> vin.VinResult | None:
        return await vin.check_vin(check.vin, listing) if check.vin else None

    async def grade() -> Grading | None:
        return await condition.grade_photos(photos, listing, top_area) if photos else None

    vin_result, grading = await asyncio.gather(check_vin(), grade())

    photo_km = photo_kilometres(grading, listing.kilometres)
    odometer_flag = None
    repriced = None
    if photo_km is not None and odometer_differs(listing.kilometres, photo_km):
        repriced = await asyncio.to_thread(pricing.predict_range, listing.model_copy(update={"kilometres": photo_km}))
        odometer_flag = odometer_red_flag(listing.kilometres, photo_km, repriced)

    red_flag = vin_red_flag(vin_result, listing) or odometer_flag
    price_range = precheck.range
    # After an odometer red flag the car is priced at the photo's kilometres, so the same money
    # is the repriced P50.
    same_money = repriced.p50 if repriced is not None else price_range.p50
    similar_cars = await asyncio.to_thread(similar_for, listing, same_money)
    condition_word = grading.condition if grading else condition.NOT_GRADED
    trade_low, trade_high = await asyncio.to_thread(trade_in_for, listing, price_range, condition_word)
    return Report(
        offer=None if red_flag else min(price_range.p25, listing.askingPrice),
        privateLow=price_range.p25,
        privateHigh=price_range.p75,
        # What a dealer would pay (#27), or MockData's factors when the model can't price it.
        tradeInLow=trade_low,
        tradeInHigh=trade_high,
        condition=condition_word,
        checks=checks(listing, precheck, vin_result, grading, photos, photo_km),
        # Other models that sell for about the same (#28); [] when none qualify.
        similarCars=similar_cars,
        redFlag=red_flag,
        inspectionGuide=inspection_guide(listing, precheck, grading, odometer_flag),
    )


def odometer_differs(ad_km: int, photo_km: int) -> bool:
    """More than 5% and more than 3,000 km apart."""
    gap = abs(photo_km - ad_km)
    return gap > ODOMETER_KM and gap > ODOMETER_SHARE * ad_km


def photo_kilometres(grading: Grading | None, ad_km: int) -> int | None:
    """The Dashboard photo's reading in km. With no km or mi label visible it's taken as km,
    unless only the reading in miles lines up with the ad."""
    if grading is None or grading.odometer_km is None:
        return None
    if not grading.odometer_unit_known and grading.odometer_raw is not None:
        as_miles = condition.odometer_km(grading.odometer_raw, "mi")
        if odometer_differs(ad_km, grading.odometer_km) and not odometer_differs(ad_km, as_miles):
            return as_miles
    return grading.odometer_km


def km(value: int) -> str:
    """128,000 km, as the app's Format.km writes it."""
    return f"{value:,} km"


def plural(count: int, one: str, many: str) -> str:
    return f"{count:,} {one if count == 1 else many}"


def odometer_red_flag(ad_km: int, photo_km: int, repriced: PriceRange) -> RedFlag:
    return RedFlag(
        title="Odometer doesn't match the ad",
        detail=f"The photo reads {km(photo_km)}. The ad says {km(ad_km)}.",
        photoKilometres=photo_km,
        repricedLow=repriced.p25,
        repricedHigh=repriced.p75,
    )


def vin_red_flag(result: vin.VinResult | None, listing: ListingDetails) -> RedFlag | None:
    """A red flag for a VIN that doesn't add up or doesn't match the ad. It has no photo reading,
    so photoKilometres and the repriced range stay null."""
    if result is None:
        return None
    if result.outcome == "bad_check_digit":
        return RedFlag(
            title="This VIN doesn't add up",
            detail="Its check digit is wrong, so it was misread or it isn't this car's VIN. "
            "Scan it again from the windshield and the driver's door frame.",
        )
    if result.outcome == "mismatch":
        return RedFlag(
            title="The VIN doesn't match the ad",
            detail=f"The VIN is for a {result.decoded_year} {result.decoded_make}. "
            f"The ad says {listing.year} {listing.make}.",
        )
    return None


def checks(
    listing: ListingDetails,
    precheck: Precheck,
    vin_result: vin.VinResult | None,
    grading: Grading | None,
    photos: Mapping[int, Photo],
    photo_km: int | None,
) -> list[CheckItem]:
    """The checks, in MockData.report(for:)'s style, with failed ones first."""
    items: list[CheckItem] = []

    if vin_result is None:
        items.append(CheckItem(state="warning", title="VIN not checked", detail="Scan the VIN to compare it with the ad"))
    elif vin_result.outcome == "bad_check_digit":
        items.append(CheckItem(state="failed", title="VIN doesn't add up", detail="Scan it again before you go further"))
    elif vin_result.outcome == "mismatch":
        items.append(CheckItem(
            state="failed", title="VIN doesn't match the ad",
            detail=f"It's for a {vin_result.decoded_year} {vin_result.decoded_make}",
        ))
    elif vin_result.outcome == "matches":
        items.append(CheckItem(state="passed", title="VIN matches the ad", detail="Check digit is valid"))
    else:
        items.append(CheckItem(
            state="passed", title="VIN check digit is valid", detail="Couldn't compare it with NHTSA's records",
        ))

    if photo_km is None:
        if condition.DASHBOARD not in photos:
            detail = "No dashboard photo to read it from"
        elif grading is not None and grading.condition == condition.NOT_GRADED:
            detail = "The photos don't show the car"
        else:
            detail = "Couldn't read it in the dashboard photo"
        items.append(CheckItem(state="warning", title="Odometer not checked", detail=detail))
    elif odometer_differs(listing.kilometres, photo_km):
        gap = photo_km - listing.kilometres
        items.append(CheckItem(
            state="failed", title="Odometer doesn't match",
            detail=f"{km(abs(gap))} {'more' if gap > 0 else 'less'} than the ad",
        ))
    else:
        items.append(CheckItem(state="passed", title="Odometer matches the ad", detail=f"Photo reads {km(photo_km)}"))

    if listing.askingPrice < precheck.range.p10:
        items.append(CheckItem(
            state="warning", title="Asking price is far below similar cars",
            detail="Make sure the car and the seller are real before you pay anything",
        ))

    if precheck.recalls > 0:
        items.append(CheckItem(
            state="warning", title=f"{plural(precheck.recalls, 'recall', 'recalls')} on this model",
            detail="Ask for proof the work was done",
        ))

    return sorted(items, key=lambda item: item.state != "failed")


def short_title(listing: ListingDetails) -> str:
    """"2014 Focus", as the app's ListingDetails.shortTitle."""
    return " ".join(part for part in (str(listing.year or ""), listing.model) if part)


def model_test(area: str, precheck: Precheck, grading: Grading | None) -> tuple[str, str]:
    """Claude's model test when it wrote one with no digit, else MockData.modelTest's."""
    if grading is not None and grading.model_test is not None:
        return grading.model_test
    if area in MODEL_TESTS:
        return MODEL_TESTS[area]
    lines = [line for line in precheck.testDrive if not any(ch.isdigit() for ch in line)]
    return GENERIC_MODEL_TEST, " ".join(lines) or GENERIC_TEST_DRIVE


def inspection_guide(
    listing: ListingDetails, precheck: Precheck, grading: Grading | None, odometer_flag: RedFlag | None
) -> list[InspectionStep]:
    """What to check in person, most important first, at most five steps: the odometer red
    flag, the photo findings, this model's top complaint area, recall proof, then two standard
    checks. Numbers in the reasons come from the data; Claude's text has no digits."""
    steps: list[InspectionStep] = []

    if odometer_flag is not None:
        steps.append(InspectionStep(
            source="photos",
            title="Ask about the odometer before anything else",
            detail="Ask for service records that show the kilometres over time. If they don't line up, walk away.",
            reason=odometer_flag.detail,
        ))

    for finding in grading.findings if grading else []:
        steps.append(InspectionStep(source="photos", title=finding.title, detail=finding.detail, reason=PHOTO_REASON))

    complaints = precheck.complaints
    if complaints is not None:
        title, detail = model_test(complaints.topArea, precheck, grading)
        steps.append(InspectionStep(
            source="model",
            title=title,
            detail=detail,
            reason=f"{complaints.topAreaCount:,} of {complaints.total:,} owner complaints about the "
            f"{short_title(listing)} are about the {complaints.topArea}.",
        ))
    else:
        for standard in [check for check in precheck.standardChecks if check.title != "Tires"][:2]:
            steps.append(InspectionStep(
                source="standard", title=standard.title, detail=standard.detail, reason=NO_COMPLAINTS_REASON,
            ))

    if precheck.recalls > 0:
        steps.append(InspectionStep(
            source="recall",
            title="Ask for proof of the recall work",
            detail="Ask for the dealer receipts, or look the VIN up on the maker's recall page.",
            reason=f"{plural(precheck.recalls, 'recall covers', 'recalls cover')} this model in NHTSA's records.",
        ))

    steps.append(InspectionStep(
        source="standard",
        title="Start it from cold",
        detail="Ask the seller not to warm it up before you arrive. "
        "Listen for rattles at start-up and watch the warning lights.",
        reason=STANDARD_REASON,
    ))
    steps.append(InspectionStep(
        source="standard",
        title="Look underneath and check the fluids",
        detail="Look for drips where it was parked, and clean oil on the dipstick.",
        reason=STANDARD_REASON,
    ))
    return steps[:GUIDE_STEPS]
