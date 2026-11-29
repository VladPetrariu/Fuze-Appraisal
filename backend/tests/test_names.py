"""Make and model names that need each other: "Dodge" "Ram 1500" and a model that repeats the make.

The clean table files every Ram pickup under make "ram", so a listing typed as Dodge used to
miss all of them, get the rare-car price and no past ads, and (with vPIC saying RAM) a VIN red
flag. Run from backend/: `pytest`.
"""

import pandas as pd
import pytest

from app.schemas import ListingDetails
from app.services import comps, features, pricing, vin
from ml.pipeline.normalize import normalize_names

HAVE_MODELS = features.META_PATH.exists() and all(
    (features.MODELS_DIR / f"price_{key}.txt").exists() for key in pricing.KEYS
)
needs_models = pytest.mark.skipif(not HAVE_MODELS, reason="no model files in backend/models")
needs_comps = pytest.mark.skipif(not comps.COMPS_PATH.exists(), reason="no comps.parquet in backend/models")


@pytest.mark.parametrize(
    ("make", "model", "expected"),
    [
        ("Dodge", "Ram 1500", ("ram", "1500")),
        ("dodge", "RAM 2500 Laramie", ("ram", "2500")),
        ("Ram", "1500 Big Horn", ("ram", "1500")),
        ("Ram", "Ram 1500", ("ram", "1500")),
        ("Mazda", "Mazda CX-5", ("mazda", "cx5")),
        ("MINI", "Mini Cooper", ("mini", "cooper")),
        ("Ford", "F-150 XLT", ("ford", "f150")),
        ("Dodge", "Grand Caravan", ("dodge", "grandcaravan")),
        ("Dodge", "Ram", ("dodge", "ram")),
    ],
)
def test_normalize_names(make, model, expected):
    assert normalize_names(make, model) == expected


def test_add_keys_leaves_table_style_names_alone():
    """The clean table's models are keys without spaces, so the paired rules never touch them."""
    table = pd.DataFrame({"make": ["ram", "dodge", "mazda"], "model": ["1500", "ram", "mazda3"]})
    keys = features.add_keys(table)
    assert keys["make"].tolist() == ["ram", "dodge", "mazda"]
    assert keys["base_model"].tolist() == ["1500", "ram", "mazda3"]


def test_add_keys_reads_a_dodge_ram_listing_as_ram():
    keys = features.add_keys(pd.DataFrame({"make": ["Dodge"], "model": ["Ram 1500"]}))
    assert (keys.at[0, "make"], keys.at[0, "base_model"]) == ("ram", "1500")


@needs_models
@needs_comps
def test_dodge_ram_is_priced_and_compared_like_ram():
    dodge = ListingDetails(year=2014, make="Dodge", model="Ram 1500", kilometres=150_000)
    ram = ListingDetails(year=2014, make="Ram", model="1500", kilometres=150_000)
    assert pricing.predict_range(dodge) == pricing.predict_range(ram)
    dodge_count, _ = comps.find_comps(dodge)
    ram_count, _ = comps.find_comps(ram)
    assert dodge_count == ram_count > 0


@pytest.mark.parametrize(("decoded", "ad"), [("RAM", "Dodge"), ("DODGE", "Ram"), ("RAM", "Ram")])
def test_vin_maker_treats_dodge_and_ram_as_one_maker(decoded, ad):
    assert vin.maker(decoded) == vin.maker(ad)


def test_vin_maker_still_tells_other_makers_apart():
    assert vin.maker("CHEVROLET") != vin.maker("GMC")
    assert vin.maker("MERCEDES-BENZ") == vin.maker("Mercedes")
