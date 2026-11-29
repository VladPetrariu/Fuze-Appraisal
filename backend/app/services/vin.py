"""The VIN checks in the appraisal (#9): the check digit, then NHTSA's decode against the ad.

The check digit is ported from ios/FuzeAppraisals/Services/VINValidator.swift: the same weights,
letter values and position-9 rule, so the app and the server always agree on whether a VIN adds
up. The decode is #4's vPIC call. Only the model year and the make are compared with the ad:
vPIC's model names ("Focus", "F-150 SuperCrew") don't line up with ads reliably enough to call
a difference a red flag.
"""

from dataclasses import dataclass
from typing import Literal

from ..schemas import ListingDetails
from . import safety
from .features import normalize_make

WEIGHTS = (8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2)
LETTER_VALUES = {
    "A": 1, "B": 2, "C": 3, "D": 4, "E": 5, "F": 6, "G": 7, "H": 8,
    "J": 1, "K": 2, "L": 3, "M": 4, "N": 5, "P": 7, "R": 9,
    "S": 2, "T": 3, "U": 4, "V": 5, "W": 6, "X": 7, "Y": 8, "Z": 9,
}


def normalized(raw: str) -> str:
    """Upper case, with spaces and dashes taken out, as VINValidator.normalized does."""
    return "".join(ch for ch in raw.upper() if not ch.isspace() and ch != "-")


def check_digit(vin: str) -> str | None:
    """The check digit this VIN should have in position 9, or None if it can't be computed."""
    characters = normalized(vin)
    if len(characters) != 17:
        return None
    total = 0
    for character, weight in zip(characters, WEIGHTS):
        if character.isascii() and character.isdigit():
            value = int(character)
        elif character in LETTER_VALUES:
            value = LETTER_VALUES[character]
        else:
            return None
        total += value * weight
    remainder = total % 11
    return "X" if remainder == 10 else str(remainder)


def is_valid(vin: str) -> bool:
    """17 characters, no I, O or Q, and the right check digit in position 9."""
    characters = normalized(vin)
    if len(characters) != 17 or any(ch in "IOQ" for ch in characters):
        return False
    return check_digit(characters) == characters[8]


Outcome = Literal["bad_check_digit", "mismatch", "matches", "unverified"]


@dataclass(frozen=True)
class VinResult:
    outcome: Outcome
    # What NHTSA says the VIN is, when it decoded a year and a make: (2014, "Ford").
    decoded_year: int | None = None
    decoded_make: str = ""


# Makes people write in capitals, which title case would get wrong ("Bmw").
CAPITAL_MAKES = {"BMW", "GMC", "MINI", "MG", "AMC", "SRT"}

# One maker under two names: Ram trucks were Dodge until 2010, and vPIC says DODGE for older
# ones and RAM for newer ones, while ads say either. "dodge" and "ram" match each other.
SAME_MAKER = {"ram": "dodge"}


def maker(make: str) -> str:
    """The make key to compare a VIN's decode with the ad: normalize_make, plus SAME_MAKER."""
    name = normalize_make(make)
    return SAME_MAKER.get(name, name)


def display_make(make: str) -> str:
    """vPIC's "FORD" or "MERCEDES-BENZ" as people write it: "Ford", "Mercedes-Benz", "BMW", "MINI"."""
    if make.upper() in CAPITAL_MAKES:
        return make.upper()
    return make.title() if make.isupper() else make


async def check_vin(vin: str, listing: ListingDetails) -> VinResult:
    """Whether the VIN adds up, and whether NHTSA's decode matches the ad's year and make.

    "unverified" means the check digit is right but there's nothing to compare: vPIC couldn't be
    reached, or it didn't decode a year or a make. The decode stays in memory only (save=False),
    so a buyer's VIN is never written to the server's disk.
    """
    if not is_valid(vin):
        return VinResult("bad_check_digit")
    decode = await safety.decode_vin(normalized(vin), save=False)
    if decode is None or decode.model_year is None or not decode.make:
        return VinResult("unverified")
    result_make = display_make(decode.make)
    same_year = decode.model_year == listing.year
    same_make = maker(decode.make) == maker(listing.make)
    outcome: Outcome = "matches" if same_year and same_make else "mismatch"
    return VinResult(outcome, decode.model_year, result_make)
