"""Score the listing screenshot reader (POST /v1/listing/read) field by field (#26).

Run from the repo root:
    python ml/eval/listing_reader_check.py --server http://localhost:8000 \
        --screenshots data/screenshots --answers data/screenshots/answers.csv

The screenshots and answers.csv come from the team's shared Drive folder (#32). They show real
ads, so they live in data/ (git-ignored) and are never committed. Mismatches print to the screen
only; the results file holds the per-field table and nothing about any ad.

answers.csv has one row per ad. Its `file` column names the screenshot, or up to three
screenshots of the same ad separated by ";" (a Marketplace ad often needs two: the top of the
ad and its Details). They are sent together, in that order, as one read.
"""

import argparse
import csv
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import requests

# The ListingDetails fields the reader returns, in the app's order (ios/.../Models.swift).
FIELDS = ("year", "make", "model", "trim", "kilometres", "askingPrice", "seller", "location")
INT_FIELDS = {"year", "kilometres", "askingPrice"}

# answers.csv header -> ListingDetails field. If #32's header uses other names, fix this map only.
ANSWER_COLUMNS = {
    "file": "file",
    "year": "year",
    "make": "make",
    "model": "model",
    "trim": "trim",
    "kilometres": "kilometres",
    "askingPrice": "askingPrice",
    "seller": "seller",
    "location": "location",
}

# Answers that mean "not in the ad". The reader sends an empty value for those, so they count as
# blank. (#32's sheet writes "null" for a missing trim and "Undefined" for a missing location.)
BLANK_ANSWERS = {"null", "none", "undefined", "n/a", "na", "not stated", "-"}

# Kilometres count as right within 1%, to allow for miles converted to km.
KM_TOLERANCE = 0.01

MEDIA_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
TIMEOUT_SECONDS = 60
DEFAULT_RESULTS = Path(__file__).resolve().parent / "listing_reader_results.md"

RIGHT, WRONG, UNREADABLE, FAILED = "right", "wrong", "unreadable", "failed"
OUTCOMES = (RIGHT, WRONG, UNREADABLE, FAILED)


@dataclass
class Score:
    counts: dict[str, dict[str, int]] = field(
        default_factory=lambda: {f: {o: 0 for o in OUTCOMES} for f in FIELDS}
    )
    ads: int = 0

    def add(self, field_name: str, outcome: str) -> None:
        self.counts[field_name][outcome] += 1

    def accuracy(self, field_name: str) -> float:
        """Right answers as a share of every ad scored, unreadable and failed ones included."""
        return 100 * self.counts[field_name][RIGHT] / self.ads if self.ads else 0.0


def parse_int(value) -> int | None:
    """'$12,500' -> 12500; blank -> None. Raises ValueError on anything else."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = re.sub(r"[\s$,]", "", str(value))
    if not text:
        return None
    return int(float(text))


def normalize_text(value) -> str:
    """Lowercase with runs of spaces collapsed: ' Ford  Focus ' -> 'ford focus'."""
    return " ".join(str(value or "").split()).lower()


def is_right(field_name: str, expected, got) -> bool:
    if field_name in INT_FIELDS:
        try:
            exp, ans = parse_int(expected), parse_int(got)
        except ValueError:
            return False
        if exp is None or ans is None:
            return exp is None and ans is None
        if field_name == "kilometres":
            return abs(ans - exp) <= KM_TOLERANCE * exp
        return ans == exp
    return normalize_text(expected) == normalize_text(got)


def read_answers(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        header = [h.strip() for h in (reader.fieldnames or [])]
        missing = [col for col in ANSWER_COLUMNS if col not in header]
        if missing:
            sys.exit(
                f"{path} is missing the column(s) {', '.join(missing)}. "
                "Fix ANSWER_COLUMNS at the top of this script to match its header."
            )
        rows, unanswered = [], []
        for raw in reader:
            row = {(k or "").strip(): (v or "").strip() for k, v in raw.items()}
            if not row.get("file"):
                continue
            # Extra columns, such as #32's `notes`, are ignored.
            answer = {ours: row.get(theirs, "") for theirs, ours in ANSWER_COLUMNS.items()}
            for f in FIELDS:
                if answer[f].lower() in BLANK_ANSWERS:
                    answer[f] = ""
            # A row with a file name but no answers yet (#32 still being filled in) isn't scored.
            if not any(answer[f] for f in FIELDS):
                unanswered.append(answer["file"])
                continue
            rows.append(answer)
        if unanswered:
            print(f"Skipping {len(unanswered)} row(s) with no answers yet: {', '.join(unanswered)}")
        return rows


def read_listing(server: str, token: str | None, images: list[Path]) -> tuple[str, dict | str]:
    """Returns ("ok", fields), (UNREADABLE, reason) or (FAILED, reason). Never raises."""
    url = server.rstrip("/") + "/v1/listing/read"
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        files = []
        for image in images:
            media_type = MEDIA_TYPES.get(image.suffix.lower())
            if media_type is None:
                return FAILED, f"{image.name} isn't a PNG or JPEG"
            files.append(("screenshot", (image.name, image.read_bytes(), media_type)))
        response = requests.post(url, files=files, headers=headers, timeout=TIMEOUT_SECONDS)
    except OSError as error:  # a missing file, or a connection problem
        return FAILED, str(error)
    except requests.RequestException as error:
        return FAILED, str(error)

    if response.ok:
        try:
            return "ok", response.json()
        except ValueError:
            return FAILED, "the server's answer wasn't JSON"
    try:
        code = response.json()["error"]["code"]
    except (ValueError, KeyError, TypeError):
        code = ""
    if response.status_code == 422 and code == "unreadable_screenshot":
        return UNREADABLE, "unreadable_screenshot"
    return FAILED, f"HTTP {response.status_code} {code}".strip()


def format_table(score: Score) -> str:
    lines = [
        "| Field | Right | Wrong | Unreadable | Failed | Accuracy |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for f in FIELDS:
        c = score.counts[f]
        lines.append(
            f"| {f} | {c[RIGHT]} | {c[WRONG]} | {c[UNREADABLE]} | {c[FAILED]} | {score.accuracy(f):.0f}% |"
        )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--server", required=True, help="backend base URL, e.g. http://localhost:8000")
    parser.add_argument("--screenshots", required=True, type=Path, help="folder holding the screenshots")
    parser.add_argument("--answers", required=True, type=Path, help="answers CSV (#32)")
    parser.add_argument("--token", help="session token, only when the server has sign-in on")
    parser.add_argument("--out", type=Path, default=DEFAULT_RESULTS, help="where to write the per-field table")
    args = parser.parse_args()

    rows = read_answers(args.answers)
    if not rows:
        sys.exit(f"{args.answers} has no rows to score.")

    score = Score()
    mismatches: list[str] = []
    for row in rows:
        name = row["file"]
        images = [args.screenshots / part.strip() for part in name.split(";") if part.strip()]
        print(f"Reading {name} ...", flush=True)
        status, result = read_listing(args.server, args.token, images)
        score.ads += 1
        if status != "ok":
            for f in FIELDS:
                score.add(f, status)
            mismatches.append(f"{name}: {status} ({result})")
            continue
        for f in FIELDS:
            got = result.get(f) if isinstance(result, dict) else None
            if is_right(f, row[f], got):
                score.add(f, RIGHT)
            else:
                score.add(f, WRONG)
                mismatches.append(f"{name}: {f} expected {row[f]!r} got {got!r}")

    table = format_table(score)
    print()
    print(f"Scored {score.ads} ads.")
    print(table)
    if mismatches:
        print("\nMismatches (screen only, never saved):")
        for line in mismatches:
            print("  " + line)

    when = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    args.out.write_text(
        "# Listing reader check (#26)\n\n"
        f"{score.ads} test ads, run {when}. Accuracy = right answers out of every ad, "
        "with unreadable and failed reads counted against it. Kilometres count as right "
        f"within {KM_TOLERANCE:.0%}.\n\n{table}\n",
        encoding="utf-8",
    )
    print(f"\nWrote the per-field table to {args.out}")


if __name__ == "__main__":
    main()
