"""Other cars that sell for about the same: the report's "Same money, other cars" (#28).

Pass comps.load_comps() as the listings: private sellers only, without reposts, the same
table the past ads come from (#5). The full clean table from #24 also runs, with its dealer
ads left out because this car's P50 is a private-sale price, but it keeps reposted ads, so
counts there are inflated and results can differ.

Quick check, from backend/:

    python -m app.services.similar
"""

from __future__ import annotations

import functools
import re

import pandas as pd

from .comps import display_model, load_comps
# #24's helpers, by way of features.py, which finds ml/ when run from backend/.
from .features import model_key, normalize_make

YEAR_WINDOW = 2
MIN_ROWS = 20  # the app calls fewer comparable sales than this thin (Precheck.isThin)
PRICE_WINDOW = 0.10  # a group's median must be within this share of this car's P50
PRIVATE_SELLER = "owner"
# Brands whose older cars cost far more to keep running than a mainstream car bought for the
# same money. A mainstream car never gets these as "same money"; a car from one of them can.
PREMIUM_MAKES = {
    "acura", "alfa-romeo", "aston-martin", "audi", "bmw", "cadillac", "ferrari", "infiniti",
    "jaguar", "land rover", "lexus", "lincoln", "mercedes-benz", "porsche", "tesla", "volvo",
}
COLUMNS = ["make", "model", "year", "price_cad", "body_type"]

# Model keys that aren't one car, so they're never suggested: #24's first-word rule leaves
# these from names such as "benz e350", "super duty", Range Rover "sport", Grand Marquis,
# Prix or Am, and "romeo giulia".
NOT_A_MODEL = {"benz", "super", "sport", "grand", "new", "other", "all"}
NOT_A_CAR = {
    ("alfa-romeo", "romeo"), ("harley-davidson", "davidson"), ("land rover", "hse"),
    ("chevrolet", "2500"), ("chevrolet", "3500"), ("chevrolet", "gmt400"),
    ("ford", "e"), ("ford", "f"), ("toyota", "pickup"), ("toyota", "scion"),
    ("mercedes-benz", "amg"),
}

# The same rule splits one model line into a family key and trim keys: Lexus "es" and
# "es350", Mercedes "cclass" and "c300". Each whole key must match, so GL, GLA, GLC, GLE
# and GLK stay different cars.
LEXUS_LINE = re.compile(r"(ct|es|gs|gx|hs|is|lc|ls|lx|nx|rc|rx|rz|sc|tx|ux)(?:\d{3}[a-z]*)?")
MERCEDES_LINE = re.compile(
    r"(cla|clk|cls|cl|gla|glb|glc|gle|glk|gls|gl|ml|slc|slk|sl|a|b|c|e|g|m|r|s)(?:class|\d{2,3}[a-z]*)?")
INFINITI_LINE = re.compile(r"(g|m|fx|ex|jx|i)(?:\d{2}x?)?|(q\d\d|qx\d\d)[sl]?")
BMW_SERIES = re.compile(r"([1-8])(?:\d\d[a-z]*)?")  # "3" and "328i"
BMW_TRIM = re.compile(r"\d{3}[a-z]+")  # "328i" is written in lower case
# Other pairs of keys for one car, shown under the second name.
RENAMED = {
    ("mazda", "3"): "mazda3", ("mazda", "5"): "mazda5", ("mazda", "6"): "mazda6",
    ("mazda", "miata"): "mx5", ("subaru", "xv"): "crosstrek",
    ("tesla", "3"): "model3", ("tesla", "s"): "models", ("chrysler", "300c"): "300",
}
FORD_VAN = {"econoline", "e150", "e250", "e350", "e450", "e550"}  # one van under many names

# The issue's capitals, kept here: importing them from vin.py doesn't work from the repo root.
CAPITAL_MAKES = {"BMW", "GMC", "MINI", "MG", "AMC", "SRT"}
MAKE_TITLES = {"alfa-romeo": "Alfa Romeo", "aston-martin": "Aston Martin",
               "harley-davidson": "Harley-Davidson"}
# Names comps.display_model() would get wrong. Some of its titles ignore the make, which
# turns Lincoln's Town Car into Chrysler's "Town & Country".
TITLES = {
    ("lincoln", "town"): "Town Car", ("toyota", "crown"): "Crown", ("toyota", "fj"): "FJ Cruiser",
    ("chevrolet", "el"): "El Camino", ("kia", "rio"): "Rio", ("buick", "lacrosse"): "LaCrosse",
    ("buick", "lesabre"): "LeSabre", ("cadillac", "deville"): "DeVille",
    ("ford", "ecosport"): "EcoSport", ("ford", "cmax"): "C-Max", ("ford", "e450"): "E-450",
    ("ford", "f550"): "F-550", ("ford", "f650"): "F-650", ("ford", "f750"): "F-750",
    ("jaguar", "epace"): "E-Pace", ("jaguar", "fpace"): "F-Pace", ("jaguar", "ipace"): "I-Pace",
    ("mazda", "cx50"): "CX-50", ("ram", "promaster"): "ProMaster", ("bmw", "i3"): "i3",
    ("volkswagen", "eurovan"): "EuroVan",
}


def display_make(make: str) -> str:
    """"ford" -> "Ford", "bmw" -> "BMW", "mercedes-benz" -> "Mercedes-Benz"."""
    if make in MAKE_TITLES:
        return MAKE_TITLES[make]
    return make.upper() if make.upper() in CAPITAL_MAKES else make.title()


def _is_a_car(make: str, model: str) -> bool:
    if model in NOT_A_MODEL or (make, model) in NOT_A_CAR:
        return False
    # A bare Mercedes number such as "300" or "560" covers several models.
    return not (make == "mercedes-benz" and model[:1].isdigit())


def _name(make: str, model: str) -> str:
    """The make and model as shown. Lexus and Mercedes trims show their model line."""
    model = RENAMED.get((make, model), model)
    if make == "lexus" and (line := LEXUS_LINE.fullmatch(model)):
        title = line.group(1).upper()
    elif make == "mercedes-benz" and (line := MERCEDES_LINE.fullmatch(model)):
        letters = "m" if line.group(1) == "ml" else line.group(1)  # ML350 is an M-Class
        newer_suv = letters in ("gla", "glb", "glc", "gle", "gls")
        title = letters.upper() if newer_suv else f"{letters.upper()}-Class"
    elif (make, model) in TITLES:
        title = TITLES[(make, model)]
    elif make == "bmw" and BMW_TRIM.fullmatch(model):
        title = model
    else:
        title = display_model(make, model)
    return f"{display_make(make)} {title}"


def _same_car_key(make: str, model: str) -> str:
    """Equal for two keys that mean one car, however each is spelled."""
    model = RENAMED.get((make, model), model)
    if make == "bmw" and (series := BMW_SERIES.fullmatch(model)):
        return f"bmw series {series.group(1)}"
    # The GTI is a Golf: ads say "golf gti" or just "gti". Each keeps its own shown name.
    if make == "volkswagen" and model in ("golf", "gti"):
        return "volkswagen golf"
    if make == "infiniti" and (line := INFINITI_LINE.fullmatch(model)):
        return f"infiniti {line.group(1) or line.group(2)}"
    if make == "ford":
        if model in FORD_VAN:
            return "ford econoline"
        if model.startswith("transit"):
            return "ford transit"
        model = model.removesuffix("sd")  # "f350sd" is the F-350
    return _name(make, model)


@functools.lru_cache(maxsize=1)
def listings() -> pd.DataFrame:
    """comps.load_comps(), read once per process (about 57,000 rows). Callers only filter it."""
    return load_comps()


def similar_cars(make: str, model: str, year: int, p50: int, listings: pd.DataFrame,
                 limit: int = 3) -> list[str]:
    """Up to `limit` other models of the same body type and about the same price, as
    "<year> <Make> <Model> · about $<typical asking price>". The most often listed come first.
    A mainstream car never gets premium makes. [] when nothing qualifies.
    """
    if limit <= 0 or p50 <= 0:
        return []
    table = listings
    if "seller_type" in table.columns:
        table = table[table["seller_type"] == PRIVATE_SELLER]

    make_key, model_name = normalize_make(make), model_key(model)
    premium_ok = make_key in PREMIUM_MAKES
    this_car = table[(table["make"] == make_key) & (table["model"] == model_name)]
    body_types = this_car["body_type"].dropna().astype(str)
    if body_types.empty:
        return []
    body_type = body_types.mode().iloc[0]

    near = table[(table["body_type"] == body_type)
                 & ((table["year"].astype("int64") - year).abs() <= YEAR_WINDOW)]
    near = near[COLUMNS].astype({"make": str, "model": str})
    if near.empty:
        return []

    groups = []
    for (other_make, other_model), group in near.groupby(["make", "model"], sort=True):
        if len(group) < MIN_ROWS or not _is_a_car(other_make, other_model):
            continue
        if other_make in PREMIUM_MAKES and not premium_ok:
            continue
        median = float(group["price_cad"].median())
        gap = abs(median - p50)
        if gap > PRICE_WINDOW * p50:
            continue
        # The most common model year; the newer one when two tie.
        common_year = int(group["year"].mode().max())
        typical = int(round(median / 100) * 100)
        groups.append((-len(group), gap, _name(other_make, other_model),
                       _same_car_key(other_make, other_model), common_year, typical))

    results: list[str] = []
    # One car can sit under two keys, so compare what each key means, not the key itself.
    taken = {_same_car_key(make_key, model_name)}
    for _, _, name, same_car, common_year, typical in sorted(groups):
        if same_car in taken:
            continue
        taken.add(same_car)
        results.append(f"{common_year} {name} · about ${typical:,}")
        if len(results) == limit:
            break
    return results


def _main() -> None:
    from ..schemas import ListingDetails
    from .comps import load_comps
    from .pricing import predict_range

    listings = load_comps()
    for year, make, model, kilometres in [(2014, "Ford", "Focus", 128_000), (2016, "Honda", "Civic", 96_000),
                                          (2015, "Subaru", "Outback", 160_000)]:
        listing = ListingDetails(year=year, make=make, model=model, kilometres=kilometres)
        p50 = predict_range(listing).p50
        cars = similar_cars(make, model, year, p50, listings)
        print(f"{year} {make} {model}, {kilometres:,} km, P50 ${p50:,}: {cars}")


if __name__ == "__main__":
    _main()
