"""Build the clean listings table from the raw Craigslist download.

Run from the repo root:
    python ml/pipeline/build_listings.py --raw data/raw/vehicles.csv --out data/clean/listings.parquet
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

# Lets "python ml/pipeline/build_listings.py" import ml.pipeline from the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ml.pipeline import fx  # noqa: E402
from ml.pipeline.normalize import MILES_TO_KM, model_key, normalize_make  # noqa: E402

DATASET_SLUG = "austinreese/craigslist-carstrucks-data"

# Raw column name -> our name. If the CSV header differs, fix this map only.
COLUMN_MAP = {
    "price": "price_usd",
    "year": "year",
    "manufacturer": "make",
    "model": "model_raw",
    "odometer": "odometer_miles",
    "condition": "condition",
    "title_status": "title_status",
    "fuel": "fuel",
    "transmission": "transmission",
    "drive": "drive",
    "type": "body_type",
    "state": "state",
    "region": "region",
    "posting_date": "posting_date",
    "seller_type": "seller_type",  # "owner" or "dealer"
}

PRICE_USD_LIMITS = (500, 150_000)
YEAR_LIMITS = (1981, 2026)  # 17-character VINs start in 1981
ODOMETER_MILES_LIMITS = (100, 500_000)
MAX_MODEL_RAW_LENGTH = 40
MIN_GROUP_ROWS = 5
TEST_SHARE = 0.10

TEXT_COLUMNS = [
    "state", "region", "condition", "title_status", "fuel",
    "transmission", "drive", "body_type", "seller_type",
]
OUTPUT_COLUMNS = [
    "make", "model", "model_raw", "year", "odometer_km", "price_cad", "price_usd",
    "posted_date", "state", "region", "condition", "title_status", "fuel",
    "transmission", "drive", "body_type", "is_test", "seller_type",
]


def map_unique(column: pd.Series, func) -> pd.Series:
    """Apply func once per distinct value, which is much faster on repeated text."""
    return column.map({value: func(value) for value in column.unique()})


def clean(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    drops: dict[str, int] = {}

    def keep(df: pd.DataFrame, mask, rule: str) -> pd.DataFrame:
        drops[rule] = int(len(df) - mask.sum())
        return df[mask].copy()

    df = raw.rename(columns=COLUMN_MAP)
    for column in ("price_usd", "year", "odometer_miles"):
        df[column] = pd.to_numeric(df[column], errors="coerce")
    df["posted_at"] = pd.to_datetime(
        df.pop("posting_date"), utc=True, errors="coerce", format="ISO8601"
    )

    required = ["price_usd", "year", "make", "model_raw", "odometer_miles", "posted_at"]
    df = keep(df, df[required].notna().all(axis=1), "missing_required")
    df = keep(df, df["price_usd"].between(*PRICE_USD_LIMITS), "price_out_of_range")
    df = keep(df, df["year"].between(*YEAR_LIMITS), "year_out_of_range")
    df = keep(df, df["odometer_miles"].between(*ODOMETER_MILES_LIMITS), "odometer_out_of_range")

    df["make"] = map_unique(df["make"], normalize_make)
    df["model"] = map_unique(df["model_raw"], model_key)
    df["model_raw"] = df["model_raw"].str.lower().str.strip()
    good_names = (
        (df["make"] != "")
        & (df["model"] != "")
        & (df["model_raw"].str.len() <= MAX_MODEL_RAW_LENGTH)
    )
    df = keep(df, good_names, "bad_model_name")

    df["year"] = df["year"].astype("int64")
    df["price_usd"] = df["price_usd"].round().astype("int64")
    df["odometer_km"] = (df.pop("odometer_miles") * MILES_TO_KM).round().astype("int64")
    df["posted_date"] = df["posted_at"].dt.date

    duplicate_key = ["make", "model", "year", "odometer_km", "price_usd", "region"]
    df = keep(df, ~df.duplicated(subset=duplicate_key), "duplicate")

    group_size = df.groupby(["make", "model"])["year"].transform("size")
    df = keep(df, group_size >= MIN_GROUP_ROWS, "rare_model")

    for column in TEXT_COLUMNS:
        df[column] = df[column].str.lower()
    return df, drops


def convert_to_cad(df: pd.DataFrame) -> tuple[pd.DataFrame, dict, dict]:
    cpi = fx.cpi_by_month()
    rate, first_date, last_date = fx.usd_cad()
    latest_month, latest_cpi = cpi.index[-1], float(cpi.iloc[-1])

    posting_month = df["posted_at"].dt.strftime("%Y-%m")
    # A month newer than the latest CPI month, or a gap in the series,
    # takes the most recent published value at or before it.
    months = sorted(set(cpi.index) | set(posting_month))
    month_cpi = cpi.reindex(months).ffill()
    factor = latest_cpi / posting_month.map(month_cpi).astype("float64")
    if factor.isna().any():
        raise ValueError("Some posting months are older than the CPI series.")
    df["price_cad"] = (df["price_usd"] * factor * rate).round().astype("int64")

    cpi_info = {"series": fx.CPI_SERIES, "latest_month": latest_month, "latest_value": latest_cpi}
    fx_info = {"series": fx.FX_SERIES, "rate": rate, "first_date": first_date, "last_date": last_date}
    return df, cpi_info, fx_info


def mark_test_set(df: pd.DataFrame) -> pd.DataFrame:
    """Hold out the newest 10% by posting date (ties keep the original row order)."""
    df = df.sort_index().sort_values("posted_date", kind="stable")
    test_rows = round(len(df) * TEST_SHARE)
    df["is_test"] = False
    df.iloc[len(df) - test_rows:, df.columns.get_loc("is_test")] = True
    return df


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    # low_memory=False reads each column in one pass, so its type is consistent.
    raw = pd.read_csv(args.raw, usecols=list(COLUMN_MAP), low_memory=False)
    rows_read = len(raw)

    df, drops = clean(raw)
    if df.empty:
        raise SystemExit(f"No rows left after cleaning. Drops per rule: {drops}")
    df, cpi_info, fx_info = convert_to_cad(df)
    df = mark_test_set(df)
    test = df[df["is_test"]]
    cutoff = test["posted_date"].min()

    table = df[OUTPUT_COLUMNS].reset_index(drop=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    table.to_parquet(args.out, index=False)

    meta = {
        "dataset": DATASET_SLUG,
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rows_read": rows_read,
        "rows_kept": len(table),
        "rows_dropped": drops,
        "limits": {
            "price_usd": PRICE_USD_LIMITS,
            "year": YEAR_LIMITS,
            "odometer_miles": ODOMETER_MILES_LIMITS,
            "model_raw_max_length": MAX_MODEL_RAW_LENGTH,
            "min_rows_per_model": MIN_GROUP_ROWS,
        },
        "cpi": cpi_info,
        "fx": fx_info,
        "test_rows": len(test),
        "is_test_cutoff_date": cutoff.isoformat(),
    }
    meta_path = args.out.with_name(f"{args.out.stem}_meta.json")
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    print(f"Rows read: {rows_read:,}   kept: {len(table):,}")
    print("Dropped per rule:")
    for rule, count in drops.items():
        print(f"  {rule}: {count:,}")
    print("10 most common makes:")
    print(table["make"].value_counts().head(10).to_string())
    p10, p50, p90 = table["price_cad"].quantile([0.1, 0.5, 0.9])
    print(f"price_cad p10/p50/p90: {p10:,.0f} / {p50:,.0f} / {p90:,.0f}")
    print(f"Years: {table['year'].min()} to {table['year'].max()}")
    print(f"Posted: {table['posted_date'].min()} to {table['posted_date'].max()}")
    print(f"Test rows: {len(test):,}   cutoff date: {cutoff}")
    print(f"CPI: {cpi_info}")
    print(f"FX: {fx_info}")
    print(f"Wrote {args.out} and {meta_path}")


if __name__ == "__main__":
    main()
