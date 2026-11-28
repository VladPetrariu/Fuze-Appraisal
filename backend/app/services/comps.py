"""Comparable past sales for a listing (#5): the count behind Precheck.comparableCount (the app
calls fewer than 20 thin) and up to five past ads it shows as evidence.

Comparable means a private seller's ad for the same make and base model, kilometres within
25,000 and, with MATCH_ON = "age" (agreed with the lead), an age when posted within 2 years of
the listing's age now: the same rows the model prices it from. For ads posted in 2026 that's the
same as a model year within 2 (MATCH_ON = "model_year", the plan's original rule). The two only
differ for older ads, which model-year matching would show at the prices of younger cars.

The table is backend/models/comps.parquet: every private seller's clean listing (no dealers, no
reposts) with its price in 2026 CAD, written by ml/train/train_price_model.py and loaded once,
on first use.
"""

from __future__ import annotations

from functools import lru_cache

import pandas as pd

from ..schemas import ListingDetails, PastAd
from . import features as F
from .pricing import listing_inputs, round_to

COMPS_PATH = F.MODELS_DIR / "comps.parquet"
MATCH_ON = "age"  # or "model_year": see above
YEAR_WINDOW = 2
KM_WINDOW = 25_000
MAX_ADS = 5
JUNK_BELOW, JUNK_ABOVE = 0.4, 2.5  # ads priced outside these shares of the matches' median don't count

# Names title case gets wrong, by (make, base model) or by base model alone.
TITLES = {
    ("bmw", "3"): "3 Series", ("bmw", "5"): "5 Series", ("bmw", "7"): "7 Series",
    ("mazda", "3"): "Mazda3", ("mazda", "6"): "Mazda6", ("mazda", "5"): "Mazda5",
    "crv": "CR-V", "hrv": "HR-V", "chr": "C-HR", "crz": "CR-Z", "rav4": "RAV4", "4runner": "4Runner",
    "cx3": "CX-3", "cx30": "CX-30", "cx5": "CX-5", "cx7": "CX-7", "cx9": "CX-9", "mx5": "MX-5",
    "mazda3": "Mazda3", "mazda6": "Mazda6", "mazda5": "Mazda5",
    "f150": "F-150", "f250": "F-250", "f350": "F-350", "f450": "F-450",
    "e150": "E-150", "e250": "E-250", "e350": "E-350",
    "grandcherokee": "Grand Cherokee", "grandcaravan": "Grand Caravan", "santafe": "Santa Fe",
    "model3": "Model 3", "models": "Model S", "modelx": "Model X", "modely": "Model Y",
    "cclass": "C-Class", "eclass": "E-Class", "sclass": "S-Class", "mclass": "M-Class", "glclass": "GL-Class",
    "crown": "Crown Victoria", "town": "Town & Country", "monte": "Monte Carlo", "pt": "PT Cruiser",
    "land": "Land Cruiser", "range": "Range Rover", "new": "New Beetle",
    "fit": "Fit", "ram": "Ram", "van": "Van", "ion": "Ion",
}


@lru_cache(maxsize=1)
def load_comps() -> pd.DataFrame:
    """Every clean listing: make, base_model, model, model_raw, year, odometer_km, price_cad,
    posted_date and body_type, plus age_then (age when posted). #28 reads this table too."""
    table = pd.read_parquet(COMPS_PATH)
    posted_year = pd.to_datetime(table["posted_date"]).dt.year
    table["age_then"] = (posted_year - table["year"]).astype("int16")
    return table


def display_model(make: str, base_model: str) -> str:
    """"focus" -> "Focus", "f150" -> "F-150", "x5" -> "X5", "mdx" -> "MDX"."""
    if (make, base_model) in TITLES:
        return TITLES[(make, base_model)]
    if base_model in TITLES:
        return TITLES[base_model]
    has_digit = any(ch.isdigit() for ch in base_model)
    if (has_digit and any(ch.isalpha() for ch in base_model)) or (base_model.isalpha() and len(base_model) <= 3):
        return base_model.upper()
    return base_model.title()


def find_comps(listing: ListingDetails) -> tuple[int, list[PastAd]]:
    """(how many comparable sales there are, up to five of them closest first)."""
    year, make, model, kilometres = listing_inputs(listing)
    keys = F.add_keys(pd.DataFrame({"make": [make], "model": [model]}))
    make_key, base_model = keys.at[0, "make"], keys.at[0, "base_model"]

    table = load_comps()
    same = table[(table["make"] == make_key) & (table["base_model"] == base_model)]
    if MATCH_ON == "age":
        year_gap = (same["age_then"].astype("int32") - (F.AS_OF_YEAR - year)).abs()
    else:
        year_gap = (same["year"].astype("int32") - year).abs()
    km_gap = (same["odometer_km"].astype("int64") - kilometres).abs()
    near = same.assign(year_gap=year_gap, km_gap=km_gap)
    near = near[(near["year_gap"] <= YEAR_WINDOW) & (near["km_gap"] <= KM_WINDOW)]
    if len(near):  # junk prices, like a $1,400 2016 Civic, aren't evidence
        median = near["price_cad"].median()
        near = near[near["price_cad"].between(median * JUNK_BELOW, median * JUNK_ABOVE)]

    title_model = display_model(make_key, base_model)
    ads: list[PastAd] = []
    seen: set[tuple[int, int, int]] = set()
    for row in near.sort_values(["year_gap", "km_gap"], kind="stable").itertuples():
        ad_key = (int(row.year), round_to(row.odometer_km, 1000), round_to(row.price_cad, 100))
        if ad_key in seen:  # the same car reposted in another region
            continue
        seen.add(ad_key)
        ads.append(PastAd(title=f"{ad_key[0]} {title_model}", kilometres=ad_key[1], price=ad_key[2]))
        if len(ads) == MAX_ADS:
            break
    return len(near), ads
