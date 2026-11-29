"""The precheck (#7): the price range, past ads, owner complaints, recalls and what to check.

POST /v1/precheck answers with build_precheck(), and the appraisal (#9) calls it too when the
app's check arrives without a precheck.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable

from ..schemas import ListingDetails, Precheck
from . import advice, comps, pricing, safety

logger = logging.getLogger("fuze.precheck")

# The app gives up on a request after 30 s. Claude gets what's left of this after the NHTSA
# lookup, and the precheck uses the fixed advice lines when too little is left. The NHTSA lookup
# itself isn't capped by it: a slow first lookup of a car can still pass 30 s, which is why the
# demo cars are prewarmed (app/scripts/prewarm.py).
PRECHECK_SECONDS = 25.0


async def build_precheck(listing: ListingDetails) -> Precheck:
    """Pricing, comps and the safety lookup run at the same time; Claude's advice starts as soon
    as the safety record is in. No verdict: the app works it out from the range.

    Raises ApiError("invalid_input") naming every missing field (year, make, model,
    kilometres), and ApiError("upstream_unavailable") when NHTSA is down and nothing is cached.
    """
    year, make, model, _ = pricing.listing_inputs(listing)
    timings: dict[str, float] = {}

    async def timed[T](name: str, work: Awaitable[T]) -> T:
        began = time.monotonic()
        try:
            return await work
        finally:
            timings[name] = time.monotonic() - began

    async def safety_and_advice() -> tuple[safety.SafetyRecord, tuple[list[str], list[str]]]:
        record = await timed("safety", safety.safety_record(make, model, year))
        left = PRECHECK_SECONDS - (time.monotonic() - started)
        return record, await timed("claude", advice.precheck_advice(listing, record, timeout=left))

    started = time.monotonic()
    price_range, (count, past_ads), (record, (test_drive, questions)) = await asyncio.gather(
        timed("pricing", asyncio.to_thread(pricing.predict_range, listing)),
        timed("comps", asyncio.to_thread(comps.find_comps, listing)),
        safety_and_advice(),
    )
    logger.info(
        "Precheck %s %s %s in %.2f s: %s",
        year, make, model, time.monotonic() - started,
        ", ".join(f"{name} {timings[name]:.2f} s" for name in ("pricing", "comps", "safety", "claude")),
    )
    return Precheck(
        range=price_range,
        comparableCount=count,
        pastAds=past_ads,
        complaints=record.complaints,  # None = no complaint records found
        recalls=record.nhtsa_recalls,
        testDrive=test_drive,
        questions=questions,
        standardChecks=advice.STANDARD_CHECKS,
    )
