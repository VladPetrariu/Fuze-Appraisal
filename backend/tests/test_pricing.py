"""Price model v1 (#5): input checks, the range's shape and the comparable sales.

The range and comps tests read the committed files in backend/models/ (retrain with
`python -m ml.train.train_price_model` from the repo root). Run from backend/: `pytest`.
"""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

from app.errors import ApiError
from app.schemas import ListingDetails
from app.services import comps, features, pricing

REPO = Path(__file__).resolve().parents[2]
HAVE_MODELS = features.META_PATH.exists() and all(
    (features.MODELS_DIR / f"price_{key}.txt").exists() for key in pricing.KEYS
)
needs_models = pytest.mark.skipif(not HAVE_MODELS, reason="no model files in backend/models")
needs_comps = pytest.mark.skipif(not comps.COMPS_PATH.exists(), reason="no comps.parquet in backend/models")

FOCUS = ListingDetails(year=2014, make="Ford", model="Focus", trim="SE", kilometres=128_000)


def test_features_imports_nothing_from_app():
    tree = ast.parse(Path(features.__file__).read_text())
    modules = [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
    modules += [alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names]
    relative = [node for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.level]
    assert not relative
    assert not [name for name in modules if name == "app" or name.startswith("app.")]


def test_features_imports_from_the_repo_root():
    """The training script and #25 import it as backend.app.services.features."""
    result = subprocess.run([sys.executable, "-c", "import backend.app.services.features"],
                            cwd=REPO, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("field", ["year", "make", "model", "kilometres"])
def test_missing_field_is_invalid_input(field):
    blank = {"year": None, "make": "", "model": "  ", "kilometres": None}[field]
    listing = FOCUS.model_copy(update={field: blank})
    for lookup in (pricing.predict_range, comps.find_comps):
        with pytest.raises(ApiError) as caught:
            lookup(listing)
        assert caught.value.code == "invalid_input"
        assert field in caught.value.message


def test_every_missing_field_is_named():
    with pytest.raises(ApiError) as caught:
        pricing.predict_range(ListingDetails(make="Ford"))
    assert caught.value.message == "Add the year, model and kilometres to price this car."


@pytest.mark.parametrize("update", [{"year": 20014}, {"year": 1850}, {"kilometres": -5}])
def test_impossible_values_are_invalid_input(update):
    with pytest.raises(ApiError) as caught:
        pricing.predict_range(FOCUS.model_copy(update=update))
    assert caught.value.code == "invalid_input"


@needs_models
def test_focus_range_rises_in_hundreds():
    price_range = pricing.predict_range(FOCUS)
    prices = [getattr(price_range, key) for key in pricing.KEYS]
    assert prices == sorted(prices) and len(set(prices)) == 5
    assert all(price > 0 and price % 100 == 0 for price in prices)


@needs_models
def test_names_are_normalized_before_lookup():
    shouted = FOCUS.model_copy(update={"make": " FORD ", "model": "focus se hatchback"})
    assert pricing.predict_range(shouted) == pricing.predict_range(FOCUS)


@needs_models
def test_unseen_car_still_gets_a_range():
    price_range = pricing.predict_range(FOCUS.model_copy(update={"make": "Zzyzx", "model": "Qwerty"}))
    assert price_range.p10 <= price_range.p50 <= price_range.p90


@needs_models
def test_more_kilometres_costs_less():
    low = pricing.predict_range(FOCUS.model_copy(update={"kilometres": 60_000}))
    high = pricing.predict_range(FOCUS.model_copy(update={"kilometres": 260_000}))
    assert high.p50 < low.p50


@needs_comps
def test_focus_comps():
    count, ads = comps.find_comps(FOCUS)
    assert count > 0 and 1 <= len(ads) <= comps.MAX_ADS
    for ad in ads:
        year, name = ad.title.split(" ", 1)
        assert name == "Focus" and year.isdigit()
        assert ad.kilometres % 1000 == 0 and ad.price % 100 == 0
        assert abs(ad.kilometres - FOCUS.kilometres) <= comps.KM_WINDOW + 500


@needs_comps
def test_unseen_car_has_no_comps():
    assert comps.find_comps(FOCUS.model_copy(update={"make": "Zzyzx", "model": "Qwerty"})) == (0, [])


@pytest.mark.parametrize(("make", "base_model", "title"), [
    ("ford", "focus", "Focus"), ("ford", "f150", "F-150"), ("honda", "crv", "CR-V"),
    ("bmw", "x5", "X5"), ("acura", "mdx", "MDX"), ("mazda", "3", "Mazda3"), ("bmw", "3", "3 Series"),
    ("jeep", "grandcherokee", "Grand Cherokee"), ("ram", "1500", "1500"),
])
def test_display_model(make, base_model, title):
    assert comps.display_model(make, base_model) == title
