"""The trade-in range: what wholesale buyers pay, from two quantile boosters (#27).

Training (ml/train/train_tradein.py) and serving both build the model's input with
encode(), so a car is described the same way in both. Like features.py (#5), this file
imports no app.* modules, so it imports as app.services.tradein (run from backend/) and
as backend.app.services.tradein (run from the repo root).

Prices come from 2014-15 auction sales, converted to 2026 CAD. A car is priced like
same-model cars that were the same age when they were sold.

predict_tradein() is the model on its own. The report should use trade_in_estimate(),
which falls back to a simple share of #5's private-sale range when the model has too few
similar sales, or when its Excellent range isn't below the private one. It also keeps a
worse condition word from ever getting a higher estimate than a better one.

Body type and transmission are optional. Pass real values when they're known; an unknown
one is left missing and never guessed from the make and model (guesses made held-out
error worse). Training hides each of them in half the rows, so the model copes without.
"""

from __future__ import annotations

import json
import math
import re
import sys
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import lightgbm as lgb
import pandas as pd

try:
    from ml.pipeline.normalize import model_key, normalize_make
except ModuleNotFoundError as exc:
    if exc.name not in ("ml", "ml.pipeline", "ml.pipeline.normalize"):
        raise
    # Run from backend/ without PYTHONPATH=..: ml/ sits beside backend/ at the repo root.
    sys.path.append(str(Path(__file__).resolve().parents[3]))
    from ml.pipeline.normalize import model_key, normalize_make

CATEGORICAL = ["make", "model", "body", "transmission"]
NUMERIC = ["age_at_sale", "odometer_km", "condition"]
FEATURES = CATEGORICAL + NUMERIC  # the model's column order
AS_OF_YEAR = 2026  # serving prices every car as of this year
CONDITION_RANGE = (1.0, 5.0)
NOT_GRADED = "Not graded"  # the report's word when there's no photo grade (#9)
# The fallback's share of #5's private P25 and P75: MockData's factors, which #9 used
# while waiting for this model. A simple stand-in, not a tested trade-in estimate.
PLACEHOLDER_FACTORS = (0.78, 0.77)

MODELS_DIR = Path(__file__).resolve().parents[2] / "models"  # backend/models
META_NAME = "tradein_meta.json"
MODEL_NAMES = {"p25": "tradein_p25.txt", "p75": "tradein_p75.txt"}


# The auction file's own spellings of some makes, applied after normalize_make.
MAKE_ALIASES = {
    "chev truck": "chevrolet", "dodge tk": "dodge", "ford tk": "ford", "ford truck": "ford",
    "gmc truck": "gmc", "hyundai tk": "hyundai", "mazda tk": "mazda",
    "mercedes-b": "mercedes-benz", "landrover": "land rover",
}
# Dodge's pickups became the Ram make: "Ram 1500", "Dodge Ram Pickup 1500" and plain "1500"
# under Ram are one truck. Ram vans don't match.
RAM_PICKUP = re.compile(r"^(?:ram )?(?:pickup )?(1500|2500|3500)\b")
MAZDA_NUMBER = re.compile(r"^(?:mazda ?)?([2356])\b")  # "3" and "Mazda 3" are the Mazda3
# The auction file names BMWs by series ("3 Series"); ads often give the trim ("328i").
BMW_TRIM = re.compile(r"^([1-8])\d\d[a-z]{0,3}\b")
# Likewise "C-Class" against "C300", "C 300" or "C Class". Longer prefixes come first.
MERCEDES_TRIM = re.compile(
    r"^(cla|clk|cls|cl|gla|glk|gl|ml|slk|sl|c|e|g|m|r|s)(?:[ -]?\d{2,3}[a-z]{0,3}\b|[ -]class\b)")
# "ES350" and "ES 350" are both the ES.
LEXUS_TRIM = re.compile(r"^(ct|es|gs|gx|hs|is|ls|lx|nx|rc|rx|sc) ?\d{3}[a-z]?\b")


def trade_in_names(make: str, model: str) -> tuple[str, str]:
    """(make, model) as the trade-in model groups them. Training and serving both use this.

    It starts from #24's normalize_make and model_key and adds rules for the places where
    the auction file and a typed ad name the same car differently. #5 isn't affected.
    """
    make_name = normalize_make(make)
    make_name = MAKE_ALIASES.get(make_name, make_name)
    text = " ".join(str(model).lower().split())
    if make_name in ("dodge", "ram"):
        match = RAM_PICKUP.match(text)
        if match and (make_name == "ram" or text.startswith("ram ")):
            return "ram", match.group(1)
    elif make_name == "mazda" and (match := MAZDA_NUMBER.match(text)):
        return make_name, f"mazda{match.group(1)}"
    elif make_name == "bmw" and (match := BMW_TRIM.match(text)):
        return make_name, match.group(1)
    elif make_name == "mercedes-benz" and (match := MERCEDES_TRIM.match(text)):
        prefix = "m" if match.group(1) == "ml" else match.group(1)  # ML350 is an M-Class
        return make_name, f"{prefix}class"
    elif make_name == "lexus" and (match := LEXUS_TRIM.match(text)):
        return make_name, match.group(1)
    return make_name, model_key(text)


# Body styles the training sales use. Pickups are recorded by cab style.
BODY_TYPES = ("sedan", "suv", "hatchback", "minivan", "coupe", "wagon", "convertible", "van")
CAB_STYLES = (
    "crew cab", "supercrew", "supercab", "regular cab", "extended cab", "quad cab", "double cab",
    "crewmax cab", "king cab", "access cab", "club cab", "mega cab", "xtracab", "cab plus", "cab plus 4",
)
# Other names for those styles, including NHTSA vPIC's "Body Class" values (#4's VIN decode).
BODY_ALIASES = {
    "sedan/saloon": "sedan",
    "hatchback/liftback/notchback": "hatchback",
    "convertible/cabriolet": "convertible", "roadster": "convertible",
    "crossover utility vehicle [cuv]": "suv",
    "sport utility vehicle [suv]/multipurpose vehicle [mpv]": "suv",
    "sport utility vehicle (suv)/multi-purpose vehicle (mpv)": "suv",
    "mini-van": "minivan", "mini van": "minivan", "cargo van": "van", "koup": "coupe",
    "regular-cab": "regular cab", "super crew": "supercrew", "super cab": "supercab",
    "crewmax": "crewmax cab",
}


def normalize_body(text: str | None) -> str | None:
    """A body style as the training data names it, or None for unknown.

    Never guesses: "Pickup" or "Truck" alone doesn't say which cab, so it's unknown.
    """
    if not isinstance(text, str):
        return None
    body = " ".join(text.lower().split())
    body = body.removesuffix(" pickup")  # "Crew Cab Pickup"
    body = BODY_ALIASES.get(body, body)
    if body in BODY_TYPES or body in CAB_STYLES:
        return body
    # Brand-specific names end in the plain style: "g sedan", "cts wagon", "e-series van".
    last = body.rsplit(" ", 1)[-1]
    return last if " " in body and last in BODY_TYPES else None


def normalize_transmission(text: str | None) -> str | None:
    """"automatic", "manual" or None for unknown.

    CVTs count as automatic. Semi-automatic, automated manual and dual-clutch gearboxes
    could be listed either way, so they're unknown, as is "non-automatic" and any text
    naming both or neither.
    """
    if not isinstance(text, str):
        return None
    value = " ".join(text.lower().split())
    if "automated manual" in value or "dual-clutch" in value or "dual clutch" in value:
        return None
    if re.search(r"\b(?:semi|non)\b", value):
        return None
    automatic = "automatic" in value or "continuously variable" in value or value in ("auto", "cvt")
    manual = "manual" in value
    if automatic == manual:
        return None
    return "automatic" if automatic else "manual"


def body_seen_for_model(df: pd.DataFrame, bodies_by_model: dict[str, list[str]]) -> pd.DataFrame:
    """df with any body its model never sold as, in training, made unknown.

    A "crew cab" Focus is a mistake somewhere, and the model's answer for a combination it
    never saw isn't worth trusting. df already holds normalized names.
    """
    seen = [body in bodies_by_model.get(f"{make}|{model}", ())
            for make, model, body in zip(df["make"], df["model"], df["body"])]
    return df.assign(body=df["body"].where(pd.Series(seen, index=df.index), None))


def encode(df: pd.DataFrame, categories: dict[str, list[str]]) -> pd.DataFrame:
    """Model input in FEATURES order. df already holds normalized names.

    A category the training data never had becomes a missing value.
    """
    out = pd.DataFrame(index=df.index)
    for column in CATEGORICAL:
        out[column] = pd.Categorical(
            df[column].where(df[column].isin(categories[column])), categories=categories[column])
    for column in NUMERIC:
        out[column] = pd.to_numeric(df[column]).astype("float64")
    return out[FEATURES]


def load(models_dir: Path = MODELS_DIR) -> tuple[dict, dict]:
    """(boosters, meta), read once per process and folder."""
    # One cache key per folder: load() and load(MODELS_DIR) return the same objects.
    return _load(Path(models_dir).resolve())


@lru_cache(maxsize=4)
def _load(models_dir: Path) -> tuple[dict, dict]:
    meta = json.loads((models_dir / META_NAME).read_text(encoding="utf-8"))
    if meta["features"] != FEATURES:
        raise RuntimeError(
            f"{META_NAME} was trained on {meta['features']} but tradein.py builds {FEATURES}. "
            "Retrain with ml/train/train_tradein.py.")
    # read_text turns Windows line endings back into the ones LightGBM wrote, so a
    # checkout with core.autocrlf=true still loads.
    boosters = {
        key: lgb.Booster(model_str=(models_dir / name).read_text(encoding="utf-8"))
        for key, name in MODEL_NAMES.items()
    }
    return boosters, meta


def condition_from_label(label: str, models_dir: Path = MODELS_DIR) -> float:
    """The score for the app's condition word. The mapping lives in tradein_meta.json.

    "Not graded" gets a typical car's score. The report should still say "Not graded",
    and that a typical condition was assumed.
    """
    condition = load(models_dir)[1]["condition"]
    word = str(label).strip().lower()
    if word == NOT_GRADED.lower():
        return float(condition["not_graded_score"])
    for name, score in condition["app_labels"].items():
        if name.lower() == word:
            return float(score)
    raise ValueError(
        f"Unknown condition {label!r}. Expected one of {sorted(condition['app_labels'])} or {NOT_GRADED!r}.")


def _round_hundred(value: float) -> int:
    """Half rounds up, like the app's Format.hundreds."""
    return int(math.floor(value / 100 + 0.5)) * 100


def _serving_age(meta: dict, year: int) -> int:
    return max(meta["as_of_year"] - year, 0)


def similar_sales(year: int, make: str, model: str, *, models_dir: Path = MODELS_DIR) -> int:
    """How many training sales are this model, within the meta file's age window of the
    age the model is asked about."""
    meta = load(models_dir)[1]
    make_name, model_name = trade_in_names(make, model)
    by_age = meta["support"]["sales_by_model_and_age"].get(f"{make_name}|{model_name}", {})
    age, window = _serving_age(meta, year), meta["support"]["age_window"]
    return sum(by_age.get(str(a), 0) for a in range(age - window, age + window + 1))


def placeholder_range(private_p25: int, private_p75: int) -> tuple[int, int]:
    """The fallback: 78% of the private P25 and 77% of the private P75, to the nearest $100."""
    low = max(_round_hundred(private_p25 * PLACEHOLDER_FACTORS[0]), 100)
    # A very narrow private range could otherwise put the high at or under the low.
    return low, max(_round_hundred(private_p75 * PLACEHOLDER_FACTORS[1]), low + 100)


class TradeInEstimate(NamedTuple):
    low: int
    high: int
    source: str  # "model", or "placeholder": a share of the private range, not the model
    fallback_reason: str | None  # "limited_data" or "overlaps_private" for a placeholder
    condition_assumed: bool  # True when the condition was "Not graded"


def _ordered_model_range(year: int, make: str, model: str, odometer_km: int, score: float,
                         **inputs) -> tuple[int, int]:
    """The model's range at score, capped by its range for every better condition word.

    The boosters aren't forced to rise with condition (LightGBM can't constrain a quantile
    model), so this is what keeps the words in order. Each end takes the lowest value among
    this score and the better words' scores; low stays below high.
    """
    labels = load(inputs["models_dir"])[1]["condition"]["app_labels"].values()
    scores = {score, *(float(s) for s in labels if s > score)}
    ranges = [predict_tradein(year, make, model, odometer_km, s, **inputs) for s in scores]
    return min(low for low, _ in ranges), min(high for _, high in ranges)


def trade_in_estimate(year: int, make: str, model: str, odometer_km: int, condition_label: str,
                      private_p25: int, private_p75: int, *,
                      body: str | None = None, transmission: str | None = None,
                      models_dir: Path = MODELS_DIR) -> TradeInEstimate:
    """The trade-in range for the report (#9), given #5's private P25 and P75.

    The placeholder is used when there are fewer similar sales than the meta file's
    minimum, or when the model's range for the best condition word has a low that isn't
    under the private P25 or a high that isn't under the private P75. Neither test depends
    on the condition asked about, so one car gets the same source for every word. For the
    same car and private range, a worse word never gets a higher estimate. The placeholder
    ignores condition. Only a "model" source may be presented as the trade-in model's.

    body and transmission are optional, as in predict_tradein(). The placeholder ignores
    them too, because #5's private-sale range doesn't use them.
    """
    meta = load(models_dir)[1]
    assumed = str(condition_label).strip().lower() == NOT_GRADED.lower()
    score = condition_from_label(condition_label, models_dir)
    if similar_sales(year, make, model, models_dir=models_dir) < meta["support"]["min_sales"]:
        reason = "limited_data"
    else:
        best = max(meta["condition"]["app_labels"].values())
        # No word's capped range is above the best word's, so if this one is below the
        # private range, they all are.
        inputs = {"body": body, "transmission": transmission, "models_dir": models_dir}
        best_low, best_high = predict_tradein(year, make, model, odometer_km, best, **inputs)
        if best_low < private_p25 and best_high < private_p75:
            low, high = _ordered_model_range(year, make, model, odometer_km, score, **inputs)
            return TradeInEstimate(low, high, "model", None, assumed)
        reason = "overlaps_private"
    return TradeInEstimate(*placeholder_range(private_p25, private_p75), "placeholder", reason, assumed)


def predict_tradein(year: int, make: str, model: str, odometer_km: int, condition: float,
                    *, body: str | None = None, transmission: str | None = None,
                    models_dir: Path = MODELS_DIR) -> tuple[int, int]:
    """(low, high) trade-in price in 2026 CAD, each a multiple of $100, low below high.

    condition is a score from 1.0 (worst) to 5.0 (best). condition_from_label() turns the
    app's word into a score. body and transmission are this car's real values, as typed or
    as NHTSA names them; leave them out, or pass "", when unknown. Names the model doesn't
    recognise count as unknown, and so does a body this model never sold as in training.
    """
    if not CONDITION_RANGE[0] <= condition <= CONDITION_RANGE[1]:
        raise ValueError(f"condition must be from {CONDITION_RANGE[0]} to {CONDITION_RANGE[1]}.")
    if odometer_km < 0:
        raise ValueError("odometer_km can't be negative.")
    boosters, meta = load(models_dir)
    make_name, model_name = trade_in_names(make, model)
    row = pd.DataFrame([{
        "make": make_name,
        "model": model_name,
        "body": normalize_body(body),
        "transmission": normalize_transmission(transmission),
        "age_at_sale": _serving_age(meta, year),
        "odometer_km": odometer_km,
        "condition": condition,
    }])
    features = encode(body_seen_for_model(row, meta["bodies_by_model"]), meta["categories"])
    low, high = sorted(float(boosters[key].predict(features)[0]) for key in ("p25", "p75"))
    low_rounded = max(_round_hundred(low), 100)
    return low_rounded, max(_round_hundred(high), low_rounded + 100)
