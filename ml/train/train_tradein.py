"""Train the trade-in range on wholesale auction sales (#27).

Run from the repo root:
    python ml/train/train_tradein.py --raw data/raw/car_prices.csv --out backend/models

Writes tradein_p25.txt, tradein_p75.txt and tradein_meta.json to --out, then prints
trade-in and private-sale ranges side by side for three sample cars.
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[2]
# Lets "python ml/train/train_tradein.py" import the backend and ml packages.
sys.path.insert(0, str(REPO))

from backend.app.services import features as private_features  # noqa: E402  (#5)
from backend.app.services import tradein as T  # noqa: E402
from ml.pipeline import fx  # noqa: E402
from ml.pipeline.normalize import MILES_TO_KM  # noqa: E402

# Raw column name -> our name. If the CSV header differs, fix this map only.
COLUMN_MAP = {
    "year": "year",
    "make": "make",
    "model": "model",
    "body": "body",
    "transmission": "transmission",
    "condition": "condition",
    "odometer": "odometer_miles",
    "sellingprice": "price_usd",
    "saledate": "saledate",
}
REQUIRED = ["price_usd", "year", "make", "model", "odometer_miles", "condition", "saledate"]
# "Tue Dec 16 2014 12:30:00 GMT-0800 (PST)". Month names are mapped by hand, so the
# result doesn't depend on the computer's language settings.
SALE_DATE = r"^[A-Za-z]{3} (?P<month>[A-Za-z]{3}) (?P<day>\d{2}) (?P<year>\d{4}) "
MONTHS = {name: number for number, name in enumerate(
    "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), start=1)}

# The condition column mixes two scales: whole numbers 1-5, and 11-49. Reading 11-49 as
# 1.1-4.9 lines both up: against the auction's market estimate (MMR), cars scored 3, 4 and
# 5 sell like those scored 30-49, and cars scored 1 and 2 like the low end of 11-24.
CONDITION_RULE = "values above 5 are divided by 10; the result is a score from 1.0 to 5.0"
# The app's word -> score, the middle of four equal bands. A proposal until the lead agrees.
APP_CONDITION_LABELS = {"Excellent": 4.5, "Good": 3.5, "Fair": 2.5, "Poor": 1.5}
NOT_GRADED_SCORE = 3.5  # no photo grade: assume a typical car (the training median is about 3.6)
MAPPING_AGREED_WITH_LEAD = False
# Fewer training sales than this of the model, within AGE_WINDOW years of the age asked
# about, counts as limited data. 20 is where the app already calls private comparables
# thin (Precheck.isThin).
MIN_SIMILAR_SALES = 20
AGE_WINDOW = 1

# The app often won't know these. In training, each is hidden (made missing) in this share of
# rows, picked independently with a fixed seed, so the model learns to price without them.
OPTIONAL = ("body", "transmission")
HIDE_SHARE = 0.5
HIDE_SEED = 7
TEST_SHARE = 0.10
VALID_SHARE = 0.10  # newest training rows, used to pick the number of rounds
# A size cap. In a comparison on an earlier feature set, 3,000 rounds made 36 MB of model
# files for a held-out pinball loss only about 1-2% lower than 600, which keeps them near
# 9 MB for the repo. Held-out results were seen when choosing it.
MAX_ROUNDS = 600
EARLY_STOPPING = 100
QUANTILES = {"p25": 0.25, "p75": 0.75}
PARAMS = {
    "objective": "quantile", "metric": "quantile", "learning_rate": 0.05, "num_leaves": 63,
    "min_child_samples": 50, "bagging_fraction": 0.8, "bagging_freq": 1, "seed": 7,
    "deterministic": True, "force_col_wise": True, "verbose": -1,
}
SIZE_WARNING_MB = 10
# (year, make, model, km): the three cars #27 names, with the km used for #5.
SAMPLE_CARS = [(2014, "Ford", "Focus", 128_000), (2016, "Honda", "Civic", 96_000),
               (2015, "Subaru", "Outback", 160_000)]


def clean(raw: pd.DataFrame, limits: dict) -> tuple[pd.DataFrame, dict[str, int]]:
    drops: dict[str, int] = {}

    def keep(df: pd.DataFrame, mask, rule: str) -> pd.DataFrame:
        drops[rule] = int(len(df) - mask.sum())
        return df[mask].copy()

    df = raw.rename(columns=COLUMN_MAP)
    df = keep(df, df[REQUIRED].notna().all(axis=1), "missing_required")
    for column in ("price_usd", "year", "odometer_miles", "condition"):
        df[column] = pd.to_numeric(df[column], errors="coerce")
    parts = df["saledate"].astype(str).str.extract(SALE_DATE)
    df["sale_date"] = pd.to_datetime(
        pd.DataFrame({"year": pd.to_numeric(parts["year"]),
                      "month": parts["month"].map(MONTHS),
                      "day": pd.to_numeric(parts["day"])}),
        errors="coerce")
    readable = df[["price_usd", "year", "odometer_miles", "condition", "sale_date"]].notna().all(axis=1)
    df = keep(df, readable, "unreadable_value")

    df = keep(df, df["price_usd"].between(*limits["price_usd"]), "price_out_of_range")
    df = keep(df, df["year"].between(*limits["year"]), "year_out_of_range")
    df = keep(df, df["odometer_miles"].between(*limits["odometer_miles"]), "odometer_out_of_range")

    df["condition"] = df["condition"].where(df["condition"] <= T.CONDITION_RANGE[1], df["condition"] / 10)
    df = keep(df, df["condition"].between(*T.CONDITION_RANGE), "condition_out_of_range")

    # Once per distinct pair, with the same function predict_tradein() uses.
    pairs = list(zip(df["make"], df["model"]))
    names = {pair: T.trade_in_names(*pair) for pair in set(pairs)}
    df["make"] = [names[pair][0] for pair in pairs]
    df["model"] = [names[pair][1] for pair in pairs]
    df = keep(df, (df["make"] != "") & (df["model"] != ""), "bad_model_name")

    # The same functions predict_tradein() uses. The file also has shifted rows with body
    # names in the transmission column; those become unknown.
    for column, normalize in (("body", T.normalize_body), ("transmission", T.normalize_transmission)):
        names = {value: normalize(value) for value in df[column].dropna().unique()}
        df[column] = df[column].map(names)
    df["year"] = df["year"].astype("int64")
    df["odometer_km"] = (df["odometer_miles"] * MILES_TO_KM).round().astype("int64")
    df["age_at_sale"] = (df["sale_date"].dt.year - df["year"]).clip(lower=0)
    return df, drops


def convert_to_cad(df: pd.DataFrame) -> tuple[pd.DataFrame, dict, dict]:
    """price_usd * (CPI_latest / CPI_sale_month) * USDCAD, with #24's fx functions."""
    cpi = fx.cpi_by_month()
    rate, first_date, last_date = fx.usd_cad()
    latest_month, latest_cpi = cpi.index[-1], float(cpi.iloc[-1])
    sale_month = df["sale_date"].dt.strftime("%Y-%m")
    # A month newer than the latest CPI month, or a gap, takes the value at or before it.
    month_cpi = cpi.reindex(sorted(set(cpi.index) | set(sale_month))).ffill()
    factor = latest_cpi / sale_month.map(month_cpi).astype("float64")
    if factor.isna().any():
        raise ValueError("Some sale months are older than the CPI series.")
    df["price_cad"] = df["price_usd"] * factor * rate
    return (df,
            {"series": fx.CPI_SERIES, "latest_month": latest_month, "latest_value": latest_cpi},
            {"series": fx.FX_SERIES, "rate": rate, "first_date": first_date, "last_date": last_date})


def hide_optional(frame: pd.DataFrame) -> pd.DataFrame:
    """A copy of the training rows with each optional input missing in HIDE_SHARE of them."""
    out = frame.copy()
    random = np.random.default_rng(HIDE_SEED)
    for column in OPTIONAL:
        out.loc[random.random(len(out)) < HIDE_SHARE, column] = None
    return out


def holdout_scores(boosters: dict, frame: pd.DataFrame, categories: dict, actual: np.ndarray) -> dict:
    """Coverage, misses on each side and crossings for one set of model inputs."""
    X = T.encode(frame, categories)
    predictions = np.column_stack([boosters[key].predict(X) for key in QUANTILES])
    crossed = predictions[:, 0] > predictions[:, 1]
    predictions.sort(axis=1)
    coverage = float(np.mean((predictions[:, 0] <= actual) & (actual <= predictions[:, 1])))
    pinball = np.mean([np.mean(np.maximum(a * (actual - predictions[:, i]), (a - 1) * (actual - predictions[:, i])))
                       for i, a in enumerate(QUANTILES.values())])
    return {"coverage_p25_p75": round(coverage, 4),
            "mean_pinball_loss": round(float(pinball), 1),
            "share_below_p25": round(float(np.mean(actual < predictions[:, 0])), 4),
            "share_above_p75": round(float(np.mean(actual > predictions[:, 1])), 4),
            "crossed_predictions": int(crossed.sum())}


def train_models(train: pd.DataFrame, categories: dict) -> tuple[dict, dict]:
    """Early stopping on the newest training rows picks the rounds, then a refit on all of them."""
    n_valid = int(len(train) * VALID_SHARE)
    fit, valid = train.iloc[:-n_valid], train.iloc[-n_valid:]

    def dataset(part, **kwargs):
        return lgb.Dataset(T.encode(part, categories), part["price_cad"].to_numpy(),
                           categorical_feature=T.CATEGORICAL, free_raw_data=False, **kwargs)

    ds_fit = dataset(fit)
    ds_valid, ds_train = dataset(valid, reference=ds_fit), dataset(train)
    boosters, rounds = {}, {}
    for key, alpha in QUANTILES.items():
        params = {**PARAMS, "alpha": alpha}
        probe = lgb.train(params, ds_fit, MAX_ROUNDS, valid_sets=[ds_valid],
                          callbacks=[lgb.early_stopping(EARLY_STOPPING, verbose=False)])
        rounds[key] = probe.best_iteration or MAX_ROUNDS
        boosters[key] = lgb.train(params, ds_train, rounds[key])
        print(f"  {key}: {rounds[key]} rounds", flush=True)
    return boosters, rounds


def private_range(year: int, make: str, model: str, km: int) -> tuple[int, int] | None:
    """#5's private-sale P25 and P75, or None if its model files aren't there."""
    meta_path = private_features.MODELS_DIR / "price_meta.json"
    if not meta_path.is_file():
        return None
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    row = pd.DataFrame([{"make": make, "model": model, "year": year, "odometer_km": km}])
    X = private_features.build_features(row, as_of_year=T.AS_OF_YEAR, categories=meta["categories"])
    prices = sorted(
        np.exp(lgb.Booster(model_str=(private_features.MODELS_DIR / meta["files"][key])
                           .read_text(encoding="utf-8")).predict(X)[0])
        for key in ("p10", "p25", "p50", "p75", "p90"))
    return round(prices[1] / 100) * 100, round(prices[3] / 100) * 100


def sanity_check(out: Path) -> None:
    score = APP_CONDITION_LABELS["Good"]
    print(f"\nSample cars (condition Good = {score}), CAD:")
    print(f"  {'car':<36} {'trade-in P25-P75':>20} {'private P25-P75':>20}")
    for year, make, model, km in SAMPLE_CARS:
        low, high = T.predict_tradein(year, make, model, km, score, models_dir=out)
        private = private_range(year, make, model, km)
        if private is None:
            private_text, note = "no #5 models", ""
        else:
            private_text = f"{private[0]:,} - {private[1]:,}"
            # Below means both ends sit under the matching private-sale ends.
            note = "below" if low < private[0] and high < private[1] else "NOT BELOW"
        print(f"  {f'{year} {make} {model}, {km:,} km':<36} {f'{low:,} - {high:,}':>20} "
              f"{private_text:>20}  {note}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--raw", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--listings-meta", type=Path, default=REPO / "data/clean/listings_meta.json",
                        help="#24's meta file, for the price, year and mileage limits")
    args = parser.parse_args(argv)

    limits = json.loads(args.listings_meta.read_text(encoding="utf-8"))["limits"]
    raw = pd.read_csv(args.raw, usecols=list(COLUMN_MAP), low_memory=False)
    print("Raw saledate samples:", raw["saledate"].dropna().head(3).tolist())
    condition = pd.to_numeric(raw["condition"], errors="coerce")
    print("Raw condition:\n" + condition.describe().to_string())
    print("Raw condition value counts:", condition.value_counts().sort_index().to_dict())

    df, drops = clean(raw, limits)
    if len(df) < 100:
        raise SystemExit(f"Only {len(df)} rows left after cleaning. Drops: {drops}")
    df, cpi_info, fx_info = convert_to_cad(df)

    df = df.sort_values("sale_date", kind="stable")
    n_test = round(len(df) * TEST_SHARE)
    train, test = df.iloc[:-n_test], df.iloc[-n_test:]
    print(f"Rows read {len(raw):,}, kept {len(df):,}. Dropped: {drops}")
    print(f"Sales {df.sale_date.min().date()} to {df.sale_date.max().date()}: "
          f"{len(train):,} training, {len(test):,} held out from {test.sale_date.min().date()}")

    categories = {c: sorted(str(v) for v in train[c].dropna().unique()) for c in T.CATEGORICAL}
    boosters, rounds = train_models(hide_optional(train), categories)

    # The body styles each model sold as; serving treats any other as unknown.
    bodies_by_model = {
        f"{make}|{model}": sorted(group.dropna().unique())
        for (make, model), group in train.groupby(["make", "model"])["body"]
    }

    # How many training sales each model has at each age, for the limited-data rule.
    support: dict[str, dict[str, int]] = {}
    for (make, model, age), count in train.groupby(["make", "model", "age_at_sale"]).size().items():
        support.setdefault(f"{make}|{model}", {})[str(int(age))] = int(count)

    # The same held-out sales with each optional input known or not.
    actual = test["price_cad"].to_numpy()
    by_inputs = {
        label: holdout_scores(boosters, T.body_seen_for_model(test, bodies_by_model).assign(
            **{c: None for c in hidden}), categories, actual)
        for label, hidden in (("both_known", ()), ("body_only", ("transmission",)),
                              ("transmission_only", ("body",)), ("neither", OPTIONAL))
    }
    scores = by_inputs["both_known"]  # as the sales file records them
    print("Held-out coverage (actual between P25 and P75; honest is near 50%):")
    for label, result in by_inputs.items():
        print(f"  {label:<18} {result['coverage_p25_p75']:.1%}  below P25 {result['share_below_p25']:.1%}, "
              f"above P75 {result['share_above_p75']:.1%}, mean pinball loss {result['mean_pinball_loss']:,}")

    args.out.mkdir(parents=True, exist_ok=True)
    for key, name in T.MODEL_NAMES.items():
        path = args.out / name
        boosters[key].save_model(str(path))
        # On Windows the last lines are written with CRLF. Keep the whole file LF.
        path.write_bytes(path.read_bytes().replace(bytes([13, 10]), bytes([10])))  # CR LF -> LF
    meta = {
        "model": "trade-in range (#27): LightGBM quantile boosters on price_cad",
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dataset": "syedanwarafridi/vehicle-sales-data",
        "features": T.FEATURES,
        "categorical": T.CATEGORICAL,
        "categories": categories,
        "as_of_year": T.AS_OF_YEAR,
        "bodies_by_model": bodies_by_model,
        "condition": {
            "scale_rule": CONDITION_RULE,
            "range": list(T.CONDITION_RANGE),
            "app_labels": APP_CONDITION_LABELS,
            "not_graded_score": NOT_GRADED_SCORE,
            "agreed_with_lead": MAPPING_AGREED_WITH_LEAD,
        },
        "cpi": cpi_info,
        "fx": fx_info,
        "limits": limits,
        "rows": {"read": len(raw), "kept": len(df), "dropped": drops,
                 "train": len(train), "holdout": len(test)},
        "holdout_cutoff_date": test["sale_date"].min().date().isoformat(),
        "holdout_coverage_p25_p75": scores["coverage_p25_p75"],
        "holdout_share_below_p25": scores["share_below_p25"],
        "holdout_share_above_p75": scores["share_above_p75"],
        "holdout_crossed_predictions": scores["crossed_predictions"],
        # "neither" is what the app gets until it passes real body and transmission values.
        "holdout_by_inputs": by_inputs,
        "optional_inputs": {"names": list(OPTIONAL), "hidden_share_in_training": HIDE_SHARE,
                            "seed": HIDE_SEED, "unknown": "left missing, never guessed"},
        # What trade_in_estimate() uses to decide between the model and the placeholder.
        "support": {"min_sales": MIN_SIMILAR_SALES, "age_window": AGE_WINDOW,
                    "sales_by_model_and_age": support},
        "fallback": {"private_p25_factor": T.PLACEHOLDER_FACTORS[0],
                     "private_p75_factor": T.PLACEHOLDER_FACTORS[1],
                     "when": "limited data, or the model's low or high for the best condition word "
                             "isn't under the private P25 or P75 (the same source for every word)"},
        "params": {**PARAMS, "max_rounds": MAX_ROUNDS, "early_stopping": EARLY_STOPPING},
        "rounds": rounds,
        "lightgbm_version": lgb.__version__,
    }
    (args.out / T.META_NAME).write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8", newline="\n")

    for name in [*T.MODEL_NAMES.values(), T.META_NAME]:
        size = (args.out / name).stat().st_size / 1e6
        warning = "  <- large: tell the lead before committing" if size > SIZE_WARNING_MB else ""
        print(f"Wrote {args.out / name} ({size:.2f} MB){warning}")

    T._load.cache_clear()
    sanity_check(args.out)


if __name__ == "__main__":
    main()
