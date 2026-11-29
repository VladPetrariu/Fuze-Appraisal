"""The price model's input, built the same way everywhere.

Training (ml/train/train_price_model.py), the accuracy script (#25) and the live backend
(app/services/pricing.py) all call build_features(), so a car is described identically in all
three. This file imports only pandas, numpy and ml.pipeline.normalize, never app.*, so it imports
as app.services.features (run from backend/) and as backend.app.services.features (run from the
repo root).

Why age_years and not year: training uses age_years = posted year - model year and serving uses
2026 - model year, so a car is priced like same-model cars that were the same age when their ads
went up, in 2026 dollars, whenever the ads were posted. The model doesn't get
the model year as well: when most ads went up in one year the two say the same thing, and a
model given both can price a car at the age it would have had back then instead of its age now.
"""

from __future__ import annotations

import json
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

try:
    from ml.pipeline.normalize import model_key, normalize_make, normalize_names
except ModuleNotFoundError as exc:
    if exc.name not in ("ml", "ml.pipeline", "ml.pipeline.normalize"):
        raise
    # Run from backend/ without PYTHONPATH=..: ml/ sits beside backend/ at the repo root.
    sys.path.append(str(Path(__file__).resolve().parents[3]))
    from ml.pipeline.normalize import model_key, normalize_make, normalize_names

CATEGORICAL = ["make", "base_model"]
NUMERIC = ["age_years", "odometer_km"]
FEATURES = CATEGORICAL + NUMERIC  # the model's column order

AS_OF_YEAR = 2026  # serving prices every car as of this year
OTHER = "other"  # makes and base models too rare to learn on their own, or never seen
MIN_ROWS = 30  # a make or base model with fewer training rows than this becomes OTHER

MODELS_DIR = Path(__file__).resolve().parents[2] / "models"  # backend/models
META_PATH = MODELS_DIR / "price_meta.json"


def _normalized(values: pd.Series, fn) -> pd.Series:
    """fn applied once per distinct value, so 300k rows cost a few thousand calls."""
    distinct = values.dropna().unique()
    return values.map(dict(zip(distinct, (fn(str(v)) for v in distinct))))


def add_keys(df: pd.DataFrame) -> pd.DataFrame:
    """make and base_model as the lookups use them: make through normalize_make, base_model
    through model_key. On the clean table both are no-ops (#24 already applied them), but an
    app's "Ford" "F-150" becomes "ford" "f150" here.

    A model typed with a space can also need the make: normalize_names reads "Dodge" "Ram 1500"
    as "ram" "1500" and drops a repeated make ("Mazda" "Mazda CX-5"). The clean table's models
    have no spaces, so this pass skips every training row."""
    out = df.copy()
    out["make"] = _normalized(df["make"], normalize_make)
    out["base_model"] = _normalized(df["model"], model_key)
    spaced = df["model"].notna() & df["make"].notna() & df["model"].astype(str).str.strip().str.contains(" ")
    for index in df.index[spaced]:
        out.at[index, "make"], out.at[index, "base_model"] = normalize_names(
            str(df.at[index, "make"]), str(df.at[index, "model"])
        )
    return out


def fit_categories(df: pd.DataFrame, *, min_rows: int = MIN_ROWS) -> dict[str, list[str]]:
    """The category lists saved in price_meta.json: every make and base model with at least
    min_rows rows in df (the training rows), sorted, then OTHER."""
    keys = add_keys(df)
    lists = {}
    for col in CATEGORICAL:
        counts = keys[col].value_counts()
        kept = sorted(str(v) for v in counts[counts >= min_rows].index if v != OTHER)
        lists[col] = kept + [OTHER]
    return lists


@lru_cache(maxsize=1)
def saved_categories() -> dict[str, list[str]]:
    """The category lists the shipped boosters were trained with."""
    return json.loads(META_PATH.read_text())["categories"]


def build_features(
    df: pd.DataFrame,
    *,
    as_of_year: int | None = None,
    categories: dict[str, list[str]] | None = None,
) -> pd.DataFrame:
    """One model-input row per row of df, with the columns in FEATURES order.

    df needs make, model, year and odometer_km, plus posted_date when as_of_year is None.
    Training and the accuracy script leave as_of_year as None, so age_years = posted_date.year
    - year; serving passes AS_OF_YEAR, so age_years = 2026 - year. Ages below 0 count as 0.

    categories defaults to the lists in backend/models/price_meta.json; training passes the
    lists it just fitted. A make or base model that isn't in its list becomes OTHER (rare in
    training, or never seen), so unseen cars get the rare-model estimate instead of crashing.
    """
    lists = saved_categories() if categories is None else categories
    keys = add_keys(df)

    if as_of_year is None:
        reference_year = pd.to_datetime(df["posted_date"]).dt.year
    else:
        reference_year = as_of_year
    age = (reference_year - pd.to_numeric(df["year"])).clip(lower=0)

    out = pd.DataFrame(index=df.index)
    for col in CATEGORICAL:
        values = keys[col].where(keys[col].isin(lists[col]), OTHER if OTHER in lists[col] else np.nan)
        out[col] = pd.Categorical(values, categories=lists[col])
    out["age_years"] = age.astype("float64")
    out["odometer_km"] = pd.to_numeric(df["odometer_km"]).clip(lower=0).astype("float64")
    return out[FEATURES]


def features_meta() -> dict:
    """What price_meta.json records about the features, checked by pricing.py at load time."""
    return {
        "categorical": CATEGORICAL,
        "numeric": NUMERIC,
        "order": FEATURES,
        "as_of_year": AS_OF_YEAR,
        "other": OTHER,
        "min_rows": MIN_ROWS,
    }
