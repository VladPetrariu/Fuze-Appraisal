"""Fill the safety-record cache (backend/.cache/) so the demo works on slow venue Wi-Fi.

Run from backend/, with internet, before the demo:

    python -m app.scripts.prewarm

It looks up the six cars checked in #4 and decodes the app's sample VINs. Add the demo car from
#31 the same way (its details are in the team's Drive folder and never go in the repo):

    python -m app.scripts.prewarm --car toyota rav4 2018 --vin <its VIN>

A cached answer stays fresh for a week, so running this again is quick; --refresh asks the
APIs again anyway.
"""

import argparse
import asyncio
import logging
import sys
import time

from app.errors import ApiError
from app.services import safety

# The cars in #4's table of checked values.
CARS: list[tuple[str, str, int]] = [
    ("ford", "focus", 2014),
    ("honda", "civic", 2016),
    ("tesla", "model 3", 2019),
    ("subaru", "outback", 2015),
    ("toyota", "corolla", 2014),
    ("ford", "f-150", 2015),
]
# The made-up sample VINs in ios/FuzeAppraisals/Models/MockData.swift (their check digits are valid).
VINS = ["1FADP3F26EL999999", "2HGFC2F50GH999999", "4S4BSAAC4F3999999"]


def _car(words: list[str]) -> tuple[str, str, int]:
    if len(words) < 3 or not words[-1].isdigit():
        raise argparse.ArgumentTypeError(f"--car needs a make, model and year, not {' '.join(words)!r}")
    return words[0], " ".join(words[1:-1]), int(words[-1])


async def prewarm(cars: list[tuple[str, str, int]], vins: list[str], refresh: bool) -> int:
    """Look every car and VIN up once, printing one line each. Returns how many failed."""
    failed = 0
    try:
        for make, model, year in cars:
            started = time.monotonic()
            try:
                record = await safety.safety_record(make, model, year, refresh=refresh)
            except ApiError as exc:
                failed += 1
                print(f"FAILED {year} {make} {model}: {exc.message}")
                continue
            print(f"{year} {make} {model}: {record.headline()} ({time.monotonic() - started:.1f} s)")
        for vin in vins:
            started = time.monotonic()
            decode = await safety.decode_vin(vin, refresh=refresh)
            shown = f"{vin[:3]}…{vin[-4:]}"  # a real car's VIN is personal; don't print all of it
            if decode is None:
                failed += 1
                print(f"FAILED VIN {shown}: not decoded (not a VIN, or vPIC can't be reached)")
                continue
            print(
                f"VIN {shown}: {decode.model_year} {decode.make} {decode.model} {decode.trim},"
                f" error code {decode.error_code!r} ({time.monotonic() - started:.1f} s)"
            )
    finally:
        await safety.close_client()
    return failed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.scripts.prewarm", description=__doc__.split("\n")[0])
    parser.add_argument("--car", nargs="+", action="append", default=[], metavar="WORD",
                        help='another car to cache: make, model and year (tesla "model 3" 2019); repeatable')
    parser.add_argument("--vin", action="append", default=[], help="another VIN to cache; repeatable")
    parser.add_argument("--refresh", action="store_true", help="ask the APIs again even if the cache is fresh")
    args = parser.parse_args(argv)
    try:
        extra_cars = [_car(words) for words in args.car]
    except argparse.ArgumentTypeError as exc:
        parser.error(str(exc))
    failed = asyncio.run(prewarm(CARS + extra_cars, VINS + args.vin, args.refresh))
    print(f"Cache folder: {safety.CACHE_DIR}")
    if failed:
        print(f"{failed} lookups failed; run this again once the internet is back.")
    return 1 if failed else 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    sys.exit(main())
