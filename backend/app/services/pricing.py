"""The private-sale price range for a listing, from the five quantile boosters (#5).

Every private-sale range in the app comes from here, never from Claude (past ads and similar
cars show prices straight from the ads table; the trade-in range comes from tradein.py). The boosters and price_meta.json in backend/models/ load
once, on first use; call load() to load them early.

Quick check, from backend/:

    python -m app.services.pricing 2014 Ford Focus 128000
"""

from __future__ import annotations

import json
import math
import sys
from dataclasses import dataclass
from functools import lru_cache

import lightgbm as lgb
import pandas as pd

from ..errors import ApiError
from ..schemas import ListingDetails, PriceRange
from . import features as F

KEYS = ("p10", "p25", "p50", "p75", "p90")
MAX_KILOMETRES = 2_000_000


@dataclass(frozen=True)
class PriceModel:
    boosters: dict[str, lgb.Booster]
    meta: dict


@lru_cache(maxsize=1)
def load() -> PriceModel:
    """The five boosters and price_meta.json, read once per process."""
    meta = json.loads(F.META_PATH.read_text())
    if meta["features"]["order"] != F.FEATURES:
        raise RuntimeError(
            f"backend/models/ was trained on {meta['features']['order']} but features.py builds"
            f" {F.FEATURES}. Retrain: python -m ml.train.train_price_model"
        )
    boosters = {key: lgb.Booster(model_file=str(F.MODELS_DIR / meta["files"][key])) for key in KEYS}
    return PriceModel(boosters=boosters, meta=meta)


def round_to(value: float, step: int) -> int:
    """value rounded half up to a multiple of step (Python's round() goes to even)."""
    return int(math.floor(value / step + 0.5)) * step


def _listed(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def listing_inputs(listing: ListingDetails) -> tuple[int, str, str, int]:
    """(year, make, model, kilometres) from the listing, or ApiError("invalid_input") that
    names what's missing or wrong. comps.find_comps() checks listings the same way."""
    make, model = listing.make.strip(), listing.model.strip()
    present = {"year": listing.year is not None, "make": bool(make), "model": bool(model),
               "kilometres": listing.kilometres is not None}
    missing = [name for name, ok in present.items() if not ok]
    if missing:
        raise ApiError("invalid_input", f"Add the {_listed(missing)} to price this car.")
    if not 1900 <= listing.year <= F.AS_OF_YEAR + 1:
        raise ApiError("invalid_input", f"The year {listing.year} doesn't look right. Check it against the ad.")
    if not 0 <= listing.kilometres <= MAX_KILOMETRES:
        raise ApiError("invalid_input", f"{listing.kilometres:,} km doesn't look right. Check it against the ad.")
    return listing.year, make, model, listing.kilometres


def predict_range(listing: ListingDetails) -> PriceRange:
    """P10 to P90 of the private-sale price in 2026 CAD, rising, each a multiple of $100."""
    year, make, model, kilometres = listing_inputs(listing)
    price_model = load()
    row = pd.DataFrame({"make": [make], "model": [model], "year": [year], "odometer_km": [kilometres]})
    X = F.build_features(row, as_of_year=price_model.meta["features"]["as_of_year"],
                         categories=price_model.meta["categories"])
    log_prices = [float(price_model.boosters[key].predict(X)[0]) for key in KEYS]
    # Five separate models can cross, so sort before rounding.
    prices = [max(100, round_to(math.exp(value), 100)) for value in sorted(log_prices)]
    return PriceRange(**dict(zip(KEYS, prices)))


def _main(argv: list[str]) -> None:
    if len(argv) < 4:
        raise SystemExit("Usage: python -m app.services.pricing YEAR MAKE MODEL KILOMETRES"
                         "  (e.g. 2014 Ford Focus 128000)")
    year, make, *model, kilometres = argv
    listing = ListingDetails(year=int(year), make=make, model=" ".join(model),
                             kilometres=int(kilometres.replace(",", "").replace("_", "")))
    from . import comps  # the quick check shows the past ads too

    price_range = predict_range(listing)
    count, ads = comps.find_comps(listing)
    print(f"{listing.year} {listing.make} {listing.model}, {listing.kilometres:,} km,"
          f" priced as of {load().meta['features']['as_of_year']} in CAD")
    print(repr(price_range))
    print("  " + "  ".join(f"{key.upper()} ${getattr(price_range, key):,}" for key in KEYS))
    print(f"Comparable sales: {count:,}" + ("  (under 20: the app shows its thin-data note)" if count < 20 else ""))
    for ad in ads:
        print(f"  {ad.title:<24} {ad.kilometres:>9,} km  ${ad.price:>7,}")


if __name__ == "__main__":
    _main(sys.argv[1:])
