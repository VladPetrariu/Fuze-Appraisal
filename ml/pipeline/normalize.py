"""Make and model name cleanup, shared by the data pipeline, training and the backend.

Anything that looks cars up (comps, similar cars, trade-in) must use these helpers,
so that names typed in the app group the same way as names in the training table.
"""

import re

MILES_TO_KM = 1.609344

MAKE_ALIASES = {
    "chevy": "chevrolet",
    "vw": "volkswagen",
    "mercedes": "mercedes-benz",
    "rover": "land rover",  # the dataset's name for Land Rover
    # The dataset hyphenates these; people often type a space.
    "mercedes benz": "mercedes-benz",
    "alfa romeo": "alfa-romeo",
    "aston martin": "aston-martin",
    "harley davidson": "harley-davidson",
}

# Names often written with a space, which the first-word rule would cut to
# "f", "cx", "rav", "cr" or "hr". Only these exact pairs are joined.
SPACED_MODEL = re.compile(
    r"^(f (?:150|250|350|450|550)|cx (?:3|30|5|50|7|9|90)|rav 4|cr v|hr v)\b"
)

# Models whose first word alone would collide with, or lose, another model.
MODEL_OVERRIDES = (
    "grand cherokee",
    "grand caravan",
    "santa fe",
    "model 3",
    "model s",
    "model x",
    "model y",
)


def _clean(text: str) -> str:
    """Lowercase, trim and collapse runs of spaces."""
    return " ".join(str(text).lower().split())


def _squash(text: str) -> str:
    """Drop everything that isn't a letter or digit."""
    return re.sub(r"[^a-z0-9]", "", text)


def normalize_make(text: str) -> str:
    make = _clean(text)
    return MAKE_ALIASES.get(make, make)


def model_key(text: str) -> str:
    """The grouping key for "same model": "F-150 XLT" -> "f150", "CR-V EX" -> "crv"."""
    model = _clean(text)
    if not model:
        return ""
    model = SPACED_MODEL.sub(lambda match: match.group(1).replace(" ", ""), model)
    for name in MODEL_OVERRIDES:
        # Match whole words only, so "model sport" is not read as "model s".
        if model == name or model.startswith(name + " "):
            return _squash(name)
    return _squash(model.split()[0])


# Dodge's pickups became their own make, Ram, in 2010, and the clean table files every one of
# them under "ram" ("ram" "1500", never "dodge" "ram").
RAM_PICKUP = re.compile(r"^ram (\d{4})\b")


def normalize_names(make: str, model: str) -> tuple[str, str]:
    """make and model keys together, for the rules that need both names.

    An ad's "Dodge" "Ram 1500" is the table's "ram" "1500", and a model that repeats the make
    ("Mazda" "Mazda CX-5", "MINI" "Mini Cooper") is keyed without it. Otherwise this is
    (normalize_make(make), model_key(model)). The clean table's models are already keys with no
    spaces, so neither rule changes it.
    """
    make_name = normalize_make(make)
    model_name = _clean(model)
    if make_name and model_name.startswith(make_name + " "):
        model_name = model_name[len(make_name) + 1:]
    if make_name == "dodge":
        pickup = RAM_PICKUP.match(model_name)
        if pickup:
            return "ram", pickup.group(1)
    return make_name, model_key(model_name)
