"""US used-car inflation (FRED) and the USD to CAD rate (Bank of Canada).

Each download is saved in data/raw/ and reused, so re-runs work offline.
Delete the saved file to fetch it again.
"""

import io
import json
from pathlib import Path

import pandas as pd
import requests

CPI_SERIES = "CUSR0000SETA02"
CPI_URL = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={CPI_SERIES}"
FX_SERIES = "FXUSDCAD"
FX_URL = f"https://www.bankofcanada.ca/valet/observations/{FX_SERIES}/json?recent=30"

CACHE_DIR = Path(__file__).resolve().parents[2] / "data" / "raw"


def _fetch(url: str, filename: str) -> str:
    path = CACHE_DIR / filename
    if path.exists():
        return path.read_text(encoding="utf-8")
    response = requests.get(url, timeout=60)
    response.raise_for_status()
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(response.text, encoding="utf-8")
    return response.text


def cpi_by_month() -> pd.Series:
    """CPI for used cars and trucks, indexed by "YYYY-MM"."""
    table = pd.read_csv(io.StringIO(_fetch(CPI_URL, f"cpi_{CPI_SERIES}.csv")))
    # Read by position: FRED's header names have changed over time.
    months = pd.to_datetime(table.iloc[:, 0]).dt.strftime("%Y-%m")
    values = pd.to_numeric(table.iloc[:, 1], errors="coerce")
    return pd.Series(values.to_numpy(), index=months.to_numpy()).dropna().sort_index()


def usd_cad() -> tuple[float, str, str]:
    """Mean of the last 30 daily rates, with the first and last dates averaged."""
    payload = json.loads(_fetch(FX_URL, f"fx_{FX_SERIES}.json"))
    rows = sorted(
        (obs["d"], float(obs[FX_SERIES]["v"])) for obs in payload["observations"]
    )
    rate = sum(value for _, value in rows) / len(rows)
    return rate, rows[0][0], rows[-1][0]
