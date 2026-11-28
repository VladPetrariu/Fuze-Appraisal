"""Score the price model on the held-out listings, and optionally Claude alone (#25).

Run from the repo root:
    python ml/eval/accuracy.py                              # model only, no API key
    python ml/eval/accuracy.py --claude-sample 5 --seed 7   # needs ANTHROPIC_API_KEY, costs money

Scores the rows #24 flagged is_test and never re-splits. Writes results.json and results.md
to --out. The headline metrics cover the whole test set (#25). Private sellers are also
reported on their own, because the model is trained on them only (#5).

Claude can answer the same prompt differently each time, so each completed reply is saved in
--claude-cache (git-ignored). A re-run reuses the saved replies: same numbers, no new cost
for them, and a run that stopped partway continues where it left off. Refused, cut-off and
empty replies aren't saved, so they're asked again. Delete the file to ask everything again.
The API key is needed only when a reply isn't saved yet.

A run never replaces Claude results in --out with no baseline, a smaller sample or another
seed unless you pass --replace-claude-results.
"""

import argparse
import calendar
import functools
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[2]
# Lets "python ml/eval/accuracy.py" import the backend and ml packages from the repo root.
sys.path.insert(0, str(REPO))

from backend.app.services.features import build_features  # noqa: E402  (#5's feature code)
from ml.pipeline.normalize import MILES_TO_KM  # noqa: E402

QUANTILES = ("p10", "p25", "p50", "p75", "p90")
AGE_BUCKETS = (("0-3", 0, 3), ("4-7", 4, 7), ("8-12", 8, 12), ("13+", 13, None))
PRIVATE_SELLER = "owner"

CLAUDE_MODEL = "claude-opus-5-5"
CLAUDE_EFFORT = "low"
CLAUDE_MAX_TOKENS = 16000  # a ceiling; thinking counts toward it, and only used tokens are billed
BASELINE_PROMPT = (
    "Estimate the typical private-sale price of this used car in the United States.\n"
    "Year: {year}\n"
    "Make: {make}\n"
    "Model: {model}\n"
    "Odometer: {miles} miles\n"
    "State: {state}\n"
    "Time of sale: {month}\n"
    "Answer with the typical private-sale price in US dollars at that time, as a single "
    "number and nothing else."
)
# The whole reply must be one amount, such as "8500", "$8,500" or "8500 USD".
PRICE_REPLY = re.compile(r"\$?\s*(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(\s*USD)?\.?", re.IGNORECASE)


def load_test_rows(path: Path) -> pd.DataFrame:
    table = pd.read_parquet(path)
    test = table[table["is_test"].astype(bool)].copy()
    if test.empty:
        raise SystemExit(f"{path} has no is_test rows.")
    test["posted_date"] = pd.to_datetime(test["posted_date"])
    return test


def load_models(folder: Path) -> tuple[dict, dict, dict]:
    """The five boosters, their file names and price_meta.json from one folder."""
    meta_path = folder / "price_meta.json"
    names = {key: f"price_{key}.txt" for key in QUANTILES}
    missing = [str(p) for p in [meta_path, *(folder / n for n in names.values())] if not p.is_file()]
    if missing:
        raise SystemExit("Missing model files (they come from #5):\n  " + "\n  ".join(missing))
    if any(b"\r\n" in (folder / name).read_bytes() for name in names.values()):
        raise SystemExit(
            f"The model files in {folder} have Windows (CRLF) line endings, which LightGBM can't "
            "read. Git's core.autocrlf setting adds them. Add \"backend/models/*.txt -text\" to "
            ".gitattributes, then check the model files out again.")
    boosters = {key: lgb.Booster(model_file=str(folder / name)) for key, name in names.items()}
    return boosters, names, json.loads(meta_path.read_text(encoding="utf-8"))


def predict(test: pd.DataFrame, boosters: dict, price_meta: dict) -> tuple[pd.DataFrame, np.ndarray]:
    """P10 to P90 in 2026 CAD, sorted within each row, and which rows had crossed."""
    features = build_features(test, categories=price_meta["categories"])
    # The boosters were trained on log(price_cad).
    prices = np.column_stack([np.exp(boosters[key].predict(features)) for key in QUANTILES])
    crossed = (np.diff(prices, axis=1) < 0).any(axis=1)
    return pd.DataFrame(np.sort(prices, axis=1), index=test.index, columns=QUANTILES), crossed


def pct_errors(estimate, actual) -> np.ndarray:
    estimate, actual = np.asarray(estimate, dtype=float), np.asarray(actual, dtype=float)
    return np.abs(estimate - actual) / actual * 100


def median_error(estimate, actual) -> float | None:
    if len(actual) == 0:
        return None
    return round(float(np.median(pct_errors(estimate, actual))), 2)


def coverage(low, high, actual) -> float | None:
    if len(actual) == 0:
        return None
    return round(float(np.mean((np.asarray(low) <= actual) & (actual <= np.asarray(high)))), 4)


def score(test: pd.DataFrame, prices: pd.DataFrame, crossed: np.ndarray) -> dict:
    """Every metric for one set of rows, including the breakdown by car age."""
    actual = test["price_cad"].to_numpy(dtype=float)
    width = (prices["p90"] - prices["p10"]).to_numpy()
    age = (test["posted_date"].dt.year - test["year"]).to_numpy()

    by_age = []
    for label, low, high in AGE_BUCKETS:
        # Ages below 0 (next year's model) count as 0, as in the model's features.
        in_bucket = np.clip(age, 0, None) >= low
        if high is not None:
            in_bucket &= np.clip(age, 0, None) <= high
        part, part_actual = prices[in_bucket], actual[in_bucket]
        by_age.append({
            "age_years": label,
            "n": int(in_bucket.sum()),
            "median_abs_pct_error": median_error(part["p50"], part_actual),
            "coverage_p10_p90": coverage(part["p10"], part["p90"], part_actual),
        })

    return {
        "n_test": int(len(test)),
        "median_abs_pct_error": median_error(prices["p50"], actual),
        "coverage_p10_p90": coverage(prices["p10"], prices["p90"], actual),
        "coverage_p25_p75": coverage(prices["p25"], prices["p75"], actual),
        "median_width_p10_p90": {
            "cad": round(float(np.median(width)), 2),
            "pct_of_p50": round(float(np.median(width / prices["p50"].to_numpy()) * 100), 2),
        },
        "crossed_predictions": int(crossed.sum()),
        "by_age": by_age,
    }


def build_prompt(row) -> str:
    return BASELINE_PROMPT.format(
        year=int(row.year),
        make=row.make,
        model=row.model_raw,
        miles=round(row.odometer_km / MILES_TO_KM),
        state=str(row.state).upper(),
        month=f"{calendar.month_name[row.posted_date.month]} {row.posted_date.year}",
    )


def parse_price(reply: str) -> float | None:
    """The price in a reply that is just one number. Anything else is None, never a guess."""
    match = PRICE_REPLY.fullmatch(reply.strip())
    if not match:
        return None
    value = float(match.group(1).replace(",", "") + (match.group(2) or ""))
    return value if value > 0 else None


def ask_claude(client, prompt: str) -> tuple[str, str]:
    """(stop_reason, reply text) for one car."""
    # No fallback model: the baseline has to measure this model alone.
    response = client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=CLAUDE_MAX_TOKENS,
        output_config={"effort": CLAUDE_EFFORT},
        messages=[{"role": "user", "content": prompt}],
    )
    text = "".join(block.text for block in response.content if block.type == "text")
    return response.stop_reason, text


def is_complete(stop_reason: str, text: str) -> bool:
    """A finished reply with something in it, as opposed to a refusal or a cut-off."""
    return stop_reason == "end_turn" and bool(text.strip())


def cached_reply(cache: dict, path: Path, client, prompt: str) -> tuple[str, str, bool]:
    """(stop_reason, reply text, whether it was saved already). New replies are saved at once."""
    key = hashlib.sha256(json.dumps([CLAUDE_MODEL, CLAUDE_EFFORT, prompt]).encode()).hexdigest()
    if key in cache and is_complete(cache[key]["stop_reason"], cache[key]["text"]):
        return cache[key]["stop_reason"], cache[key]["text"], True
    stop_reason, text = ask_claude(client(), prompt)
    if not is_complete(stop_reason, text):
        return stop_reason, text, False  # not saved, so a re-run asks again
    cache[key] = {"stop_reason": stop_reason, "text": text}
    path.parent.mkdir(parents=True, exist_ok=True)
    # Write a new file, then swap it in, so an interrupted run can't leave half a cache.
    partial = path.with_name(path.name + ".tmp")
    partial.write_text(json.dumps(cache, indent=2), encoding="utf-8")
    partial.replace(path)
    return stop_reason, text, False


def claude_baseline(test: pd.DataFrame, prices: pd.DataFrame, sample_size: int, seed: int,
                    client, cache_path: Path) -> dict:
    """client is a function returning the API client; it's only called for unsaved replies."""
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.is_file() else {}
    sample = test.sample(n=sample_size, random_state=seed)
    estimates, unparseable, refused = {}, 0, 0
    for number, row in enumerate(sample.itertuples(), start=1):
        stop_reason, reply, saved = cached_reply(cache, cache_path, client, build_prompt(row))
        # A cut-off or refused reply is never read as a price.
        value = parse_price(reply) if stop_reason == "end_turn" else None
        if value is None:
            unparseable += 1
            refused += stop_reason == "refusal"
        else:
            estimates[row.Index] = value
        print(f"  Claude {number}/{sample_size}{' (saved reply)' if saved else ''}", flush=True)

    def compare(rows: pd.DataFrame) -> dict:
        """Both are scored on the same rows: those where Claude gave a number."""
        index = rows.index
        return {
            "n_scored": int(len(index)),
            "claude_median_abs_pct_error": median_error(
                [estimates[i] for i in index], rows["price_usd"].to_numpy(dtype=float)),
            "model_median_abs_pct_error": median_error(
                prices.loc[index, "p50"], rows["price_cad"].to_numpy(dtype=float)),
        }

    answered = sample.loc[[i for i in sample.index if i in estimates]]
    result = {
        "n_sampled": int(len(sample)),
        "n_unparseable": unparseable,
        "n_refused": int(refused),  # included in n_unparseable
        **compare(answered),
        "sample_row_numbers": [int(i) for i in sample.index],
    }
    if "seller_type" in sample.columns:
        result["n_sampled_private"] = int((sample["seller_type"] == PRIVATE_SELLER).sum())
        result["private_sellers"] = compare(answered[answered["seller_type"] == PRIVATE_SELLER])
    return result


def check_claude_results_kept(path: Path, sample_size: int, seed: int) -> None:
    """Stop before a run would replace Claude results that cost money with lesser or other ones."""
    if not path.is_file():
        return
    advice = ("Use --out with another folder to keep them, or pass --replace-claude-results "
              "to replace them.")
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
        baseline = old.get("claude_baseline")
        if baseline is None:
            return
        old_size, old_seed = baseline["n_sampled"], old["config"]["seed"]
    except (ValueError, KeyError, TypeError, AttributeError):
        raise SystemExit(f"Can't tell whether {path} holds Claude results. {advice}") from None
    if sample_size < old_size or seed != old_seed:
        new = f"a {sample_size}-ad Claude sample with seed {seed}" if sample_size else "no Claude results"
        raise SystemExit(
            f"{path} has Claude results for {old_size} ads with seed {old_seed}; this run has {new}. "
            f"{advice}")


def git_commit() -> str:
    run = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True, check=True)
    return run.stdout.strip()


def shown(value, unit: str = "") -> str:
    return "n/a" if value is None else f"{value:,}{unit}"


def as_share(value) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def markdown(results: dict) -> str:
    config = results["config"]
    groups = [("All test ads", results)]
    if "private_sellers" in results:
        groups.insert(0, ("Private sellers", results["private_sellers"]))

    lines = [
        "# Price model accuracy",
        "",
        f"Run {results['run_at']} on commit `{config['git_commit']}`. Scored on the rows flagged "
        f"`is_test` (cutoff date {results['cutoff_date']}; ads posted that day can be in training "
        "or test).",
        "",
        "The model is trained on private sellers only, so the private-seller column is the one "
        "that describes its job. \"All test ads\" also includes dealers.",
        "",
        "| Metric | " + " | ".join(name for name, _ in groups) + " |",
        "|---|" + "---:|" * len(groups),
    ]
    rows = (
        ("Test ads", lambda g: shown(g["n_test"])),
        ("Median error of P50", lambda g: shown(g["median_abs_pct_error"], "%")),
        ("Real price inside P10 to P90 (aim: about 80%)", lambda g: as_share(g["coverage_p10_p90"])),
        ("Real price inside P25 to P75 (aim: about 50%)", lambda g: as_share(g["coverage_p25_p75"])),
        ("Median P10 to P90 width, CAD", lambda g: f"${g['median_width_p10_p90']['cad']:,.0f}"),
        ("Median P10 to P90 width, % of P50", lambda g: shown(g["median_width_p10_p90"]["pct_of_p50"], "%")),
        ("Rows with crossed predictions (sorted)", lambda g: shown(g["crossed_predictions"])),
    )
    lines += [f"| {label} | " + " | ".join(cell(g) for _, g in groups) + " |" for label, cell in rows]

    for name, group in groups:
        lines += ["", f"## By car age: {name.lower()}", "",
                  "| Age at posting (years) | Ads | Median error | Inside P10 to P90 |",
                  "|---|---:|---:|---:|"]
        lines += [
            f"| {b['age_years']} | {b['n']:,} | {shown(b['median_abs_pct_error'], '%')} "
            f"| {as_share(b['coverage_p10_p90'])} |"
            for b in group["by_age"]
        ]

    claude = results.get("claude_baseline")
    lines += ["", "## Model against Claude alone", ""]
    if claude is None:
        lines.append("Not run. Add `--claude-sample 200 --seed 7` to run it.")
    else:
        compared = [("All sampled ads", claude)]
        if "private_sellers" in claude:
            compared.append(("Private sellers in the sample", claude["private_sellers"]))
        lines += [
            f"`{config['claude_model']}`, {claude['n_sampled']} ads sampled from all test ads with seed "
            f"{config['seed']}. {claude['n_unparseable']} replies couldn't be read as a price "
            f"(refusals: {claude['n_refused']}) and are left out for both.",
            "",
            "| Same ads | Scored | Model median error | Claude median error |",
            "|---|---:|---:|---:|",
        ]
        lines += [
            f"| {name} | {c['n_scored']} | {shown(c['model_median_abs_pct_error'], '%')} "
            f"| {shown(c['claude_median_abs_pct_error'], '%')} |"
            for name, c in compared
        ]
        lines += [
            "",
            "Limits: the prompt asks for a private-sale price, but the sample includes dealer ads. "
            "Claude may know little about prices in the posting month. The seed always picks "
            "the same ads, and a re-run reuses completed replies that were saved. Refused, "
            "cut-off and empty replies are asked again. New replies could change the numbers.",
        ]

    lines += ["", "The test ads cover only a few days. Some may repeat training ads. This report "
              "doesn't measure how that affects the results.", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None, client=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--listings", type=Path, default=REPO / "data/clean/listings.parquet")
    parser.add_argument("--models", type=Path, default=REPO / "backend/models")
    parser.add_argument("--out", type=Path, default=REPO / "ml/eval")
    parser.add_argument("--claude-sample", type=int, default=0, metavar="N",
                        help="also ask Claude to price N test ads (off by default; costs money)")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--replace-claude-results", action="store_true",
                        help="allow replacing Claude results in --out with none, fewer or another seed")
    parser.add_argument("--claude-cache", type=Path, default=REPO / "data/eval/claude_replies.json",
                        help="where Claude's replies are saved and reused (default: under data/)")
    args = parser.parse_args(argv)

    test = load_test_rows(args.listings)
    if not 0 <= args.claude_sample <= len(test):
        raise SystemExit(f"--claude-sample must be between 0 and {len(test)}.")
    if not args.replace_claude_results:
        check_claude_results_kept(args.out / "results.json", args.claude_sample, args.seed)

    listings_meta = json.loads(
        args.listings.with_name(f"{args.listings.stem}_meta.json").read_text(encoding="utf-8"))
    boosters, model_files, price_meta = load_models(args.models)

    cutoff = listings_meta["is_test_cutoff_date"]
    first_test_date = test["posted_date"].min().date().isoformat()
    if not cutoff == first_test_date == price_meta["holdout_cutoff_date"]:
        raise SystemExit(
            f"Test cutoffs disagree: listings_meta.json {cutoff}, test rows {first_test_date}, "
            f"price_meta.json {price_meta['holdout_cutoff_date']}. The model must be trained on "
            "this same table (#13).")

    prices, crossed = predict(test, boosters, price_meta)
    results = {"run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "cutoff_date": cutoff, **score(test, prices, crossed)}
    if "seller_type" in test.columns:
        private = (test["seller_type"] == PRIVATE_SELLER).to_numpy()
        results["private_sellers"] = score(test[private], prices[private], crossed[private])

    if args.claude_sample:
        @functools.cache
        def get_client():
            if client is not None:
                return client
            if not os.environ.get("ANTHROPIC_API_KEY"):
                raise SystemExit(
                    "A Claude reply isn't saved yet, so --claude-sample needs the "
                    "ANTHROPIC_API_KEY environment variable.")
            import anthropic  # only the baseline needs it

            return anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

        # An API error stops the run here, before any results are written.
        results["claude_baseline"] = claude_baseline(
            test, prices, args.claude_sample, args.seed, get_client, args.claude_cache)

    results["config"] = {
        "listings_meta_built_at": listings_meta["built_at"],
        "cpi_month": listings_meta["cpi"]["latest_month"],
        "fx_rate": listings_meta["fx"]["rate"],
        "model_files": model_files,
        "model_trained_at": price_meta.get("trained_at"),
        "seed": args.seed,
        "claude_sample_size": args.claude_sample,
        "claude_model": CLAUDE_MODEL,
        "claude_effort": CLAUDE_EFFORT,
        "BASELINE_PROMPT": BASELINE_PROMPT,
        "git_commit": git_commit(),
    }

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "results.json").write_text(
        json.dumps(results, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    report = markdown(results)
    (args.out / "results.md").write_text(report, encoding="utf-8", newline="\n")
    print(report)
    print(f"Wrote results.json and results.md to {args.out}")


if __name__ == "__main__":
    main()
