"""Train price model v1 (#5): five LightGBM quantile boosters on log(price_cad), plus the
comparable-sales table the app shows as past ads.

Run from the repo root:

    python -m ml.train.train_price_model

Reads data/clean/listings.parquet and data/clean/listings_meta.json (#24). Uses private sellers'
ads only (seller_type "owner"): dealers ask retail, and the app prices private sales. Trains only on
rows where is_test is false: #24 flagged the newest 10% as is_test and #25 scores exactly those, so
this script never re-splits. Training drops reposts (the same make, model, year, km and price in
another region). The newest 10% of the training rows pick the number of rounds (early stopping);
each booster is then refitted on all training rows with that many rounds.

Writes to backend/models/: price_p10.txt ... price_p90.txt, price_meta.json and comps.parquet.
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from backend.app.services import features as F

REPO = Path(__file__).resolve().parents[2]

QUANTILES = {"p10": 0.10, "p25": 0.25, "p50": 0.50, "p75": 0.75, "p90": 0.90}
VALID_SHARE = 0.10  # newest training rows held back to pick the number of rounds
MAX_ROUNDS = 2000
EARLY_STOPPING = 100
PARAMS = {
    "objective": "quantile",
    "metric": "quantile",
    "learning_rate": 0.05,
    "num_leaves": 63,
    "min_child_samples": 50,
    "bagging_fraction": 0.8,
    "bagging_freq": 1,
    "seed": 7,
    "deterministic": True,
    "force_col_wise": True,
    "verbose": -1,
}

SELLER = "owner"  # private sellers; the table's other seller_type is "dealer" (#54)
REPOST_KEY = ["make", "model", "year", "odometer_km", "price_usd"]  # one ad posted in several regions
LISTING_COLUMNS = {"make", "model", "model_raw", "year", "odometer_km", "price_cad", "price_usd",
                   "posted_date", "body_type", "is_test"}
COMPS_COLUMNS = ["make", "base_model", "model", "model_raw", "year", "odometer_km", "price_cad", "posted_date", "body_type"]
COMPS_LIMIT_MB = 50  # bigger than this and comps.parquet stays out of git (backend/README.md)
SANITY_CARS = [(2014, "Ford", "Focus", 128_000), (2016, "Honda", "Civic", 96_000), (2015, "Ford", "F-150", 171_000)]


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--listings", type=Path, default=REPO / "data/clean/listings.parquet")
    parser.add_argument("--meta", type=Path, default=REPO / "data/clean/listings_meta.json")
    parser.add_argument("--out", type=Path, default=F.MODELS_DIR)
    return parser.parse_args(argv)


def find_key(meta: dict, word: str):
    """The first value whose key contains word, nested dicts included (#24 names the keys)."""
    for key, value in meta.items():
        if word in key.lower():
            return value
    for value in meta.values():
        if isinstance(value, dict) and (found := find_key(value, word)) is not None:
            return found
    return None


def predict_quantiles(boosters: dict[str, lgb.Booster], X: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Prices in dollars, one column per quantile, sorted per row; and which rows crossed."""
    prices = np.column_stack([np.exp(boosters[key].predict(X)) for key in QUANTILES])
    crossed = (np.diff(prices, axis=1) < 0).any(axis=1)
    return np.sort(prices, axis=1), crossed


def holdout_metrics(prices: np.ndarray, crossed: np.ndarray, actual: np.ndarray) -> dict:
    p10, p25, p50, p75, p90 = prices.T
    return {
        "n_test": int(len(actual)),
        "median_abs_pct_error_p50": round(float(np.median(np.abs(p50 - actual) / actual) * 100), 2),
        "coverage_p10_p90": round(float(np.mean((p10 <= actual) & (actual <= p90))), 4),
        "coverage_p25_p75": round(float(np.mean((p25 <= actual) & (actual <= p75))), 4),
        "median_width_p10_p90_pct_of_p50": round(float(np.median((p90 - p10) / p50) * 100), 1),
        "crossed_share": round(float(crossed.mean()), 4),
    }


def comps_table(df: pd.DataFrame) -> pd.DataFrame:
    """Every private seller's listing, train and holdout alike, without reposts, keyed for
    find_comps() and #28."""
    comps = F.add_keys(df.drop_duplicates(REPOST_KEY))[COMPS_COLUMNS].copy()
    comps["posted_date"] = comps["posted_date"].dt.date
    comps = comps.astype({"year": "int16", "odometer_km": "int32", "price_cad": "int32"})
    for col in ("make", "base_model", "model", "body_type"):
        comps[col] = comps[col].astype("category")
    return comps.sort_values(["make", "base_model", "year", "odometer_km"]).reset_index(drop=True)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    started = time.perf_counter()
    args.out.mkdir(parents=True, exist_ok=True)

    df = pd.read_parquet(args.listings)
    missing = LISTING_COLUMNS - set(df.columns)
    if missing:
        raise SystemExit(f"{args.listings} is missing columns {sorted(missing)} (see #46)")
    listings_meta = json.loads(args.meta.read_text())
    df["posted_date"] = pd.to_datetime(df["posted_date"])

    is_test = df["is_test"].astype(bool)
    cutoff = df.loc[is_test, "posted_date"].min()
    meta_cutoff = find_key(listings_meta, "cutoff")
    if isinstance(meta_cutoff, str) and pd.Timestamp(meta_cutoff[:10]) != cutoff:
        print(f"WARNING: listings_meta.json says the cutoff is {meta_cutoff}, the rows say {cutoff.date()}")
    if df.loc[~is_test, "posted_date"].max() > cutoff:
        raise SystemExit("Training rows posted after the holdout cutoff: is_test isn't the newest 10%")
    posted = [df["posted_date"].min().date().isoformat(), df["posted_date"].max().date().isoformat()]
    n_listings = len(df)
    if "seller_type" in df.columns:
        df = df[df["seller_type"] == SELLER]
    is_test = df["is_test"].astype(bool)
    train_all, test = df[~is_test], df[is_test]
    train = train_all.drop_duplicates(REPOST_KEY)

    by_date = train.sort_values("posted_date", kind="stable")
    n_valid = int(len(by_date) * VALID_SHARE)
    fit, valid = by_date.iloc[:-n_valid], by_date.iloc[-n_valid:]
    print(f"{n_listings:,} listings posted {posted[0]} to {posted[1]}, {len(df):,} from {SELLER}s."
          f" Training {len(train):,} ({len(train_all) - len(train):,} reposts dropped):"
          f" {len(fit):,} fit + {len(valid):,} validation from {valid.posted_date.min().date()}."
          f" Holdout {len(test):,} from {cutoff.date()}")

    categories = F.fit_categories(train)
    print(f"Categories: {len(categories['make'])} makes, {len(categories['base_model'])} base models"
          f" (fewer than {F.MIN_ROWS} rows -> {F.OTHER!r})")

    def dataset(part: pd.DataFrame, **kwargs) -> lgb.Dataset:
        X = F.build_features(part, categories=categories)
        y = np.log(part["price_cad"].to_numpy(dtype="float64"))
        return lgb.Dataset(X, y, categorical_feature=F.CATEGORICAL, free_raw_data=False, **kwargs)

    ds_fit = dataset(fit)
    ds_valid = dataset(valid, reference=ds_fit)
    ds_train = dataset(train)

    boosters: dict[str, lgb.Booster] = {}
    rounds: dict[str, int] = {}
    for key, alpha in QUANTILES.items():
        tick = time.perf_counter()
        params = {**PARAMS, "alpha": alpha}
        probe = lgb.train(params, ds_fit, MAX_ROUNDS, valid_sets=[ds_valid],
                          callbacks=[lgb.early_stopping(EARLY_STOPPING, verbose=False)])
        rounds[key] = probe.best_iteration or MAX_ROUNDS
        boosters[key] = lgb.train(params, ds_train, rounds[key])
        boosters[key].save_model(args.out / f"price_{key}.txt")
        print(f"  {key}: {rounds[key]:>4} rounds, {time.perf_counter() - tick:5.1f} s")

    prices, crossed = predict_quantiles(boosters, F.build_features(test, categories=categories))
    metrics = holdout_metrics(prices, crossed, test["price_cad"].to_numpy(dtype="float64"))
    print(f"Holdout ({metrics['n_test']:,} listings from {cutoff.date()}):"
          f" median error of P50 {metrics['median_abs_pct_error_p50']:.1f}%,"
          f" P10-P90 holds {metrics['coverage_p10_p90']:.1%} of real prices (aim: about 80%),"
          f" P25-P75 {metrics['coverage_p25_p75']:.1%}, crossed {metrics['crossed_share']:.1%}")

    cars = pd.DataFrame(SANITY_CARS, columns=["year", "make", "model", "odometer_km"])
    car_prices, _ = predict_quantiles(boosters, F.build_features(cars, as_of_year=F.AS_OF_YEAR, categories=categories))
    for (year, make, model, km), row in zip(SANITY_CARS, car_prices):
        print(f"  {year} {make} {model}, {km:,} km, as of {F.AS_OF_YEAR}: " + " / ".join(f"${p:,.0f}" for p in row))

    meta = {
        "model": "price v1 (#5): LightGBM quantile boosters on log(price_cad)",
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "target": "log(price_cad)",
        "quantiles": QUANTILES,
        "files": {key: f"price_{key}.txt" for key in QUANTILES},
        "features": F.features_meta(),
        "categories": categories,
        "holdout_cutoff_date": cutoff.date().isoformat(),
        "validation_start_date": valid["posted_date"].min().date().isoformat(),
        "posted_dates": posted,
        "seller_type": SELLER,
        "rows": {"listings": n_listings, SELLER: len(df), "train": len(train), "reposts_dropped": len(train_all) - len(train),
                 "fit": len(fit), "validation": len(valid), "holdout": len(test)},
        "params": {**PARAMS, "max_rounds": MAX_ROUNDS, "early_stopping": EARLY_STOPPING},
        "rounds": rounds,
        "holdout": metrics,
        "cpi": find_key(listings_meta, "cpi"),
        "fx": find_key(listings_meta, "fx"),
        "listings_meta": listings_meta,
        "lightgbm_version": lgb.__version__,
    }
    (args.out / "price_meta.json").write_text(json.dumps(meta, indent=2, default=str) + "\n")

    comps_path = args.out / "comps.parquet"
    comps_table(df).to_parquet(comps_path, index=False, compression="zstd")
    size_mb = comps_path.stat().st_size / 1e6
    note = "commit it" if size_mb < COMPS_LIMIT_MB else "too big for git: upload it to the host (backend/README.md)"
    print(f"Wrote 5 boosters, price_meta.json and comps.parquet ({size_mb:.1f} MB: {note})"
          f" to {args.out} in {time.perf_counter() - started:.0f} s")


if __name__ == "__main__":
    main()
