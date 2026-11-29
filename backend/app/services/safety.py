"""Safety records: what a VIN really is, what owners told NHTSA, and the recalls.

Four public APIs, none of them needs a key:
- NHTSA vPIC decodes a VIN into make, model, year, trim and body.
- NHTSA's complaints API lists owner complaints for a make, model and year.
- NHTSA's recalls API lists recalls for a make, model and year.
- Transport Canada's recall database gives the Canadian recall count.

"No records found" is never "no problems". When NHTSA has no complaints for a model under any
spelling, `complaints` is None, which the app words as "no complaint records found".

Everything fetched is cached in memory and as one JSON file per key under backend/.cache/
(git-ignored), so the demo keeps working on slow venue Wi-Fi. A cached answer is used without
asking again for a week, and an older one is still used whenever the APIs can't be reached.
`python -m app.scripts.prewarm` fills the cache for the demo cars.

Command-line check, from backend/:
    python -m app.services.safety ford focus 2014
    python -m app.services.safety --vin 1FADP3F26EL999999
"""

import argparse
import asyncio
import json
import logging
import os
import re
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from app.errors import ApiError
from app.schemas import ComplaintSummary

log = logging.getLogger(__name__)

VPIC_URL = "https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVinValues/{vin}?format=json"
COMPLAINTS_URL = (
    "https://api.nhtsa.gov/complaints/complaintsByVehicle?make={make}&model={model}&modelYear={year}"
)
RECALLS_URL = (
    "https://api.nhtsa.gov/recalls/recallsByVehicle?make={make}&model={model}&modelYear={year}"
)
MODELS_URL = (
    "https://api.nhtsa.gov/products/vehicle/models?modelYear={year}&make={make}&issueType={issue}"
)
# At most this many of NHTSA's listed model names are tried after the spellings, so a
# lookup that finds nothing stays a handful of calls.
MAX_LISTED_TRIES = 3
TC_RECALLS_URL = (
    "https://data.tc.gc.ca/v1.3/api/eng/vehicle-recall-database/recall"
    "/make-name/{make}/model-name/{model}/year-range/{year}-{year}?format=json"
)

TIMEOUT = httpx.Timeout(10.0)
RETRY_PAUSE_SECONDS = 0.5

CACHE_DIR = Path(__file__).resolve().parents[2] / ".cache"
# A week is plenty for a weekend: NHTSA adds a few complaints a month for a given model.
FRESH_FOR = timedelta(days=7)
# A record that's missing the Transport Canada count is asked for again after an hour.
FRESH_FOR_WITHOUT_TC = timedelta(hours=1)

MAX_TOP_AREAS = 3
MAX_SAMPLES = 5
SAMPLE_CHARS = 400
UNKNOWN_AREA = "unknown or other"

# NHTSA's component names in the words the app uses. The first eight appear in the demo cars'
# data; the last three are names the general rule in friendly_area() would word awkwardly.
FRIENDLY_AREAS = {
    "POWER TRAIN": "powertrain",
    "STEERING": "steering",
    "VISIBILITY/WIPER": "visibility and wipers",
    "AIR BAGS": "air bags",
    "FORWARD COLLISION AVOIDANCE": "forward collision avoidance",
    "ENGINE": "engine",
    "ELECTRICAL SYSTEM": "electrical system",
    "FUEL/PROPULSION SYSTEM": "fuel and propulsion system",
    "LATCHES/LOCKS/LINKAGES": "latches, locks and linkages",
    "ELECTRONIC STABILITY CONTROL (ESC)": "electronic stability control",
    "EQUIPMENT ADAPTIVE/MOBILITY": "adaptive and mobility equipment",
}

# 17 letters and digits; a VIN never uses I, O or Q.
VIN_PATTERN = re.compile(r"[A-HJ-NPR-Z0-9]{17}")


class VinDecode(BaseModel):
    """What NHTSA vPIC says a VIN is. Text fields are "" when vPIC doesn't know them."""

    model_config = ConfigDict(protected_namespaces=())

    make: str
    model: str
    model_year: int | None
    trim: str
    body_class: str
    # "0" means it decoded clean. Otherwise one or more codes, e.g. "1" for a bad check digit.
    error_code: str
    error_text: str

    @property
    def decoded_clean(self) -> bool:
        return self.error_code == "0"


class SafetyRecord(BaseModel):
    """Owner complaints and recalls for one make, model and year."""

    # None means NHTSA has no complaint records for this model, never "no problems".
    complaints: ComplaintSummary | None
    # Up to 3 (area, complaint count) pairs, highest first, never "unknown or other".
    top_areas: list[tuple[str, int]]
    # Up to 5 complaint texts from the top area, newest first, each 400 characters at most.
    sample_complaints: list[str]
    nhtsa_recalls: int
    # Each NHTSA recall's component, e.g. "FUEL SYSTEM, GASOLINE:STORAGE".
    recall_components: list[str]
    # Distinct Transport Canada recall numbers. None when Transport Canada couldn't be reached.
    tc_recalls: int | None

    def headline(self) -> str:
        """One line for people, printed by the command-line check and the prewarm script."""
        if self.complaints is None:
            complaints = "no complaint records found"
        else:
            c = self.complaints
            complaints = f"{c.total:,} complaints, top area {c.topArea} ({c.topAreaCount:,})"
        if self.tc_recalls is None:
            canada = "Transport Canada unreachable"
        else:
            canada = f"{self.tc_recalls} Transport Canada recalls"
        return f"{complaints}; {self.nhtsa_recalls} NHTSA recalls; {canada}"


# --- Reading NHTSA's and Transport Canada's answers -----------------------------------------


def model_variants(model: str) -> list[str]:
    """Spellings to try, in order, until one has records: the model as given, lowercase,
    without spaces, without hyphens ("f150"), with a hyphen between letters and digits
    ("f-150"), and with a space there ("model 3")."""
    given = " ".join(model.split())
    lower = given.lower()
    no_spaces = lower.replace(" ", "")
    no_hyphens = no_spaces.replace("-", "")
    hyphenated = re.sub(r"(?<=[a-z])(?=\d)", "-", no_hyphens)
    spaced = re.sub(r"(?<=[a-z])(?=\d)", " ", no_hyphens)
    variants: list[str] = []
    for variant in (given, lower, no_spaces, no_hyphens, hyphenated, spaced):
        if variant and variant not in variants:
            variants.append(variant)
    return variants


def _words(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).split()


def listed_matches(model: str, listed: list[str]) -> list[str]:
    """NHTSA's model names that contain the given model as whole words, fewest extra words
    first: "Countryman" matches "COOPER COUNTRYMAN", then "COOPER S COUNTRYMAN". NHTSA files
    some cars under a longer name than the badge (MINI's "Cooper" prefix), and the spellings
    from `model_variants` never reach those."""
    wanted = _words(model)
    if not wanted:
        return []
    found: list[str] = []
    for name in listed:
        words = _words(name)
        if words == wanted or name in found:
            continue
        # Every word of the ad's model, in any order: an ad's "Countryman S ALL4" is NHTSA's
        # "COOPER S COUNTRYMAN ALL4".
        if set(wanted) <= set(words):
            found.append(name)
    if not found and len(wanted) > 1:
        # The ad put the trim into the model; try its first word ("Countryman") on its own.
        return listed_matches(wanted[0], listed)
    return sorted(found, key=lambda name: len(_words(name)))[:MAX_LISTED_TRIES]


def split_components(components: str | None) -> list[str]:
    """A complaint's components. NHTSA separates them with a bare comma ("POWER TRAIN,ENGINE"),
    but some names have a comma and a space inside ("FUEL SYSTEM, GASOLINE"), so only a comma
    that isn't followed by a space separates two components."""
    return [part.strip() for part in re.split(r",(?!\s)", components or "") if part.strip()]


def friendly_area(component: str) -> str:
    """The app's words for an NHTSA component: "POWER TRAIN" -> "powertrain".

    A name with a comma inside counts as its system ("SERVICE BRAKES, HYDRAULIC" -> "service
    brakes"). Anything not in FRIENDLY_AREAS is lowercased, with "/" read as "and".
    """
    name = " ".join(component.split()).upper()
    if name not in FRIENDLY_AREAS:
        name = name.split(",", 1)[0].strip()
    if name in FRIENDLY_AREAS:
        return FRIENDLY_AREAS[name]
    return " ".join(name.lower().replace("/", " and ").split())


def summarize_complaints(
    body: dict[str, Any],
) -> tuple[ComplaintSummary | None, list[tuple[str, int]], list[str]]:
    """The complaint summary, top areas and sample texts from NHTSA's complaints answer.

    Each complaint counts once for every area it lists. "unknown or other" is never a top area.
    """
    results = [r for r in body.get("results") or [] if isinstance(r, dict)]
    total = body.get("count")
    if not isinstance(total, int):
        total = len(results)
    if total <= 0:
        return None, [], []

    # dict.fromkeys drops repeats in one complaint and keeps the order, so ties rank the same
    # way on every run.
    areas_per_complaint = [
        list(dict.fromkeys(friendly_area(c) for c in split_components(r.get("components"))))
        for r in results
    ]
    counts = Counter(area for areas in areas_per_complaint for area in areas)
    ranked = [(area, n) for area, n in counts.most_common() if area != UNKNOWN_AREA]
    top_areas = ranked[:MAX_TOP_AREAS]
    if top_areas:
        top_area, top_count = top_areas[0]
    else:  # every complaint is filed under "unknown or other", or lists no component
        top_area, top_count = UNKNOWN_AREA, counts.get(UNKNOWN_AREA, 0)
    summary = ComplaintSummary(total=total, topArea=top_area, topAreaCount=top_count)

    in_top_area = [r for r, areas in zip(results, areas_per_complaint) if top_area in areas]
    samples: list[str] = []
    for result in sorted(in_top_area or results, key=_filed_on, reverse=True):
        text = " ".join(str(result.get("summary") or "").split())
        if text:
            samples.append(_clip(text, SAMPLE_CHARS))
        if len(samples) == MAX_SAMPLES:
            break
    return summary, top_areas, samples


def count_tc_recalls(body: Any) -> int:
    """Distinct recall numbers in a Transport Canada answer, which looks like
    {"ResultSet": [[{"Name": "Recall number", "Value": {"Literal": "2013371"}}, ...], ...]}
    with one inner list per recall."""
    if not isinstance(body, dict) or not isinstance(body.get("ResultSet"), list):
        raise _Unreachable("Transport Canada: unexpected answer")
    numbers: set[str] = set()
    for row in body["ResultSet"]:
        for field in row if isinstance(row, list) else []:
            if not isinstance(field, dict) or field.get("Name") != "Recall number":
                continue
            value = field.get("Value")
            literal = value.get("Literal") if isinstance(value, dict) else None
            if literal:
                numbers.add(str(literal).strip())
    return len(numbers)


def parse_vin_decode(row: dict[str, Any]) -> VinDecode:
    """A VinDecode from vPIC's Results[0]."""

    def text(key: str) -> str:
        return str(row.get(key) or "").strip()

    year = text("ModelYear")
    return VinDecode(
        make=text("Make"),
        model=text("Model"),
        model_year=int(year) if year.isdigit() else None,
        trim=text("Trim"),
        body_class=text("BodyClass"),
        error_code=text("ErrorCode"),
        error_text=text("ErrorText"),
    )


def _filed_on(result: dict[str, Any]) -> datetime:
    """When a complaint was filed. NHTSA writes "10/23/2026"; anything unreadable sorts last."""
    text = str(result.get("dateComplaintFiled") or "").strip()
    day = re.split(r"[ T]", text, maxsplit=1)[0]
    for pattern in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(day, pattern)
        except ValueError:
            pass
    return datetime.min


def _clip(text: str, limit: int) -> str:
    """Text cut to at most `limit` characters, at a word break, with "…" when cut."""
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    space = cut.rfind(" ")
    if space > limit // 2:
        cut = cut[:space]
    return cut.rstrip(" ,.;:") + "…"


# --- HTTP ---------------------------------------------------------------------------------


class _Unreachable(Exception):
    """An API couldn't be reached, or answered with something we can't read."""


_client: httpx.AsyncClient | None = None
_client_loop: asyncio.AbstractEventLoop | None = None
# Tests put an httpx.MockTransport here.
_transport: httpx.AsyncBaseTransport | None = None


def _http() -> httpx.AsyncClient:
    """The one shared client. It's made again when the event loop changes, because each
    asyncio.run (the command line, the prewarm script, a test) has its own loop."""
    global _client, _client_loop
    loop = asyncio.get_running_loop()
    if _client is None or _client.is_closed or _client_loop is not loop:
        _client = httpx.AsyncClient(timeout=TIMEOUT, transport=_transport, follow_redirects=True)
        _client_loop = loop
    return _client


async def close_client() -> None:
    """Close the shared client, e.g. when the server shuts down."""
    global _client
    if _client is not None and not _client.is_closed:
        await _client.aclose()
    _client = None


def _redacted(url: str) -> str:
    """The URL for a log line, with a VIN's serial number (its last six characters) masked."""
    return VIN_PATTERN.sub(lambda found: found.group(0)[:11] + "******", url)


async def _get(url: str) -> httpx.Response:
    """GET, retried once after a network error, a timeout, a 429 or a 5xx."""
    problem = ""
    for attempt in (1, 2):
        try:
            response = await _http().get(url)
        except httpx.RequestError as exc:  # includes timeouts and connection errors
            problem = f"{type(exc).__name__} {exc}".strip()
        else:
            if response.status_code != 429 and response.status_code < 500:
                return response
            problem = f"HTTP {response.status_code}"
        if attempt == 1:
            log.info("Retrying %s after %s", _redacted(url), problem)
            await asyncio.sleep(RETRY_PAUSE_SECONDS)
    raise _Unreachable(f"{_redacted(url)}: {problem}")


async def _get_json(url: str, *, allow_400: bool = False) -> Any:
    """The JSON body of a GET. NHTSA answers HTTP 400 with a normal body (count 0) for a model
    it doesn't know, so `allow_400` reads that body too."""
    response = await _get(url)
    if response.status_code != 200 and not (allow_400 and response.status_code == 400):
        raise _Unreachable(f"{_redacted(url)}: HTTP {response.status_code}")
    try:
        return response.json()
    except ValueError as exc:
        raise _Unreachable(f"{_redacted(url)}: answer isn't JSON") from exc


def _vehicle_url(template: str, make: str, model: str, year: int) -> str:
    return template.format(make=quote(make, safe=""), model=quote(model, safe=""), year=year)


def _record_count(body: Any, key: str, url: str) -> int:
    """NHTSA's record count: "count" for complaints, "Count" for recalls."""
    count = body.get(key) if isinstance(body, dict) else None
    if not isinstance(count, int):
        raise _Unreachable(f"{url}: answer has no {key}")
    return count


# NHTSA's model names per (issue type, make, year), kept for the life of the process.
_model_lists: dict[tuple[str, str, int], list[str]] = {}


async def _listed_models(make: str, year: int, issue: str) -> list[str]:
    """NHTSA's model names for a make and year ("c" complaints, "r" recalls). An empty list
    when NHTSA can't be reached: the spellings already tried still stand."""
    key = (issue, make.lower(), year)
    if key in _model_lists:
        return _model_lists[key]
    url = MODELS_URL.format(year=year, make=quote(make, safe=""), issue=issue)
    try:
        body = await _get_json(url, allow_400=True)
    except _Unreachable as exc:
        log.warning("NHTSA model list can't be read, trying only the spellings: %s", exc)
        return []
    results = body.get("results") if isinstance(body, dict) else None
    names = [str(r.get("model") or "").strip() for r in results or [] if isinstance(r, dict)]
    _model_lists[key] = [name for name in names if name]
    return _model_lists[key]


async def _models_to_try(make: str, model: str, year: int, issue: str):
    """The spellings of the model, then NHTSA's listed names that contain it. The list is only
    fetched when no spelling had records."""
    for variant in model_variants(model):
        yield variant
    for name in listed_matches(model, await _listed_models(make, year, issue)):
        yield name


async def _complaints(make: str, model: str, year: int) -> dict[str, Any] | None:
    """NHTSA's complaints answer for the first spelling of the model that has records, or
    None when no spelling has any."""
    async for variant in _models_to_try(make, model, year, "c"):
        url = _vehicle_url(COMPLAINTS_URL, make, variant, year)
        body = await _get_json(url, allow_400=True)
        count = _record_count(body, "count", url)
        if count > 0:
            log.info("NHTSA complaints for %s %s %s: model %r matched, %d records",
                     year, make, model, variant, count)
            return body
    log.info("NHTSA complaints for %s %s %s: no records under its spellings or NHTSA's listed names",
             year, make, model)
    return None


async def _nhtsa_recalls(make: str, model: str, year: int) -> tuple[int, list[str]]:
    """NHTSA's recall count and each recall's component, for the first spelling with records."""
    async for variant in _models_to_try(make, model, year, "r"):
        url = _vehicle_url(RECALLS_URL, make, variant, year)
        body = await _get_json(url, allow_400=True)
        count = _record_count(body, "Count", url)
        if count > 0:
            log.info("NHTSA recalls for %s %s %s: model %r matched, %d recalls",
                     year, make, model, variant, count)
            results = [r for r in body.get("results") or [] if isinstance(r, dict)]
            return count, [str(r.get("Component") or "").strip() for r in results]
    log.info("NHTSA recalls for %s %s %s: no records under its spellings or NHTSA's listed names",
             year, make, model)
    return 0, []


async def _tc_recalls(make: str, model: str, year: int) -> int | None:
    """Transport Canada's distinct recall count for the first spelling with records, or None
    when Transport Canada can't be reached. NHTSA is the main source, so this never raises."""
    try:
        for variant in model_variants(model):
            count = count_tc_recalls(await _get_json(_vehicle_url(TC_RECALLS_URL, make, variant, year)))
            if count > 0:
                log.info("Transport Canada recalls for %s %s %s: model %r matched, %d recalls",
                         year, make, model, variant, count)
                return count
        return 0
    except _Unreachable as exc:
        log.warning("Transport Canada can't be reached, carrying on without it: %s", exc)
        return None


async def _fetch_record(make: str, model: str, year: int) -> SafetyRecord:
    """Ask all three sources at once. Raises _Unreachable if either NHTSA source fails."""
    complaints, recalls, tc_recalls = await asyncio.gather(
        _complaints(make, model, year),
        _nhtsa_recalls(make, model, year),
        _tc_recalls(make, model, year),
        return_exceptions=True,
    )
    for outcome in (complaints, recalls, tc_recalls):
        if isinstance(outcome, BaseException):
            raise outcome
    summary, top_areas, samples = summarize_complaints(complaints) if complaints else (None, [], [])
    recall_count, recall_components = recalls
    return SafetyRecord(
        complaints=summary,
        top_areas=top_areas,
        sample_complaints=samples,
        nhtsa_recalls=recall_count,
        recall_components=recall_components,
        tc_recalls=tc_recalls,
    )


# --- Cache ----------------------------------------------------------------------------------


@dataclass
class _Cached:
    fetched_at: datetime
    data: dict[str, Any]

    @property
    def age(self) -> timedelta:
        return datetime.now(UTC) - self.fetched_at


_memory: dict[str, _Cached] = {}


def _record_key(make: str, model: str, year: int) -> str:
    """The cache key: "Tesla", "Model 3", 2019 -> "tesla_model_3_2019". Lowercase, spaces as
    "_", and nothing that could point outside the cache folder."""

    def slug(text: str) -> str:
        return re.sub(r"[^a-z0-9-]+", "_", text.lower()).strip("_") or "_"

    return f"{slug(make)}_{slug(model)}_{year}"


def _cache_path(kind: str, key: str) -> Path:
    return CACHE_DIR / kind / f"{key}.json"


def _read_cache(kind: str, key: str) -> _Cached | None:
    """The cached answer from memory, or else from its JSON file."""
    hit = _memory.get(f"{kind}/{key}")
    if hit is not None:
        return hit
    path = _cache_path(kind, key)
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        fetched_at = datetime.fromisoformat(saved["fetched_at"])
        if fetched_at.tzinfo is None:
            fetched_at = fetched_at.replace(tzinfo=UTC)
        hit = _Cached(fetched_at, dict(saved["data"]))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError) as exc:
        log.warning("Ignoring unreadable cache file %s: %s", path, exc)
        return None
    _memory[f"{kind}/{key}"] = hit
    return hit


def _write_cache(kind: str, key: str, data: dict[str, Any]) -> None:
    """Keep an answer in memory and in its JSON file. A file that can't be written is logged
    and skipped: the answer is still good for this run."""
    hit = _Cached(datetime.now(UTC), data)
    _memory[f"{kind}/{key}"] = hit
    path = _cache_path(kind, key)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{key}.", suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                json.dump({"fetched_at": hit.fetched_at.isoformat(), "data": data}, file,
                          ensure_ascii=False, indent=1)
            os.replace(temporary, path)  # whole files only, even if the process stops mid-write
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise
    except OSError as exc:
        log.warning("Couldn't write cache file %s: %s", path, exc)


def _cached_model[M: BaseModel](cached: _Cached | None, model: type[M]) -> M | None:
    if cached is None:
        return None
    try:
        return model.model_validate(cached.data)
    except ValidationError as exc:
        log.warning("Ignoring a cached answer in an old format: %s", exc)
        return None


# --- The two functions the rest of the backend calls ---------------------------------------


async def decode_vin(vin: str, *, refresh: bool = False, save: bool = True) -> VinDecode | None:
    """What NHTSA vPIC says this VIN is, from the cache when it's there.

    None when the VIN isn't 17 valid characters, or when vPIC can't be reached and the VIN
    isn't cached. A VIN that vPIC can't fully decode still comes back, with its error_code and
    error_text (e.g. "1" when the check digit doesn't add up). `refresh` skips a fresh cache.
    `save=False` keeps a new decode in memory only: the appraisal (#9) uses it so a buyer's VIN
    is never written to disk. A VIN cached on disk beforehand (the prewarm script) is still read.
    """
    vin = "".join(vin.split()).upper()
    if not VIN_PATTERN.fullmatch(vin):
        log.info("Not a VIN: %d characters, or a character a VIN never uses", len(vin))
        return None
    cached = _read_cache("vin", vin)
    known = _cached_model(cached, VinDecode)
    if known is not None and cached is not None and cached.age < FRESH_FOR and not refresh:
        return known
    try:
        body = await _get_json(VPIC_URL.format(vin=vin))
        results = body.get("Results") if isinstance(body, dict) else None
        if not isinstance(results, list) or not results or not isinstance(results[0], dict):
            raise _Unreachable("vPIC: answer has no Results")
        decode = parse_vin_decode(results[0])
    except _Unreachable as exc:
        log.warning("vPIC can't be reached (%s)%s", exc, "; using the cached decode" if known else "")
        return known
    if save:
        _write_cache("vin", vin, decode.model_dump(mode="json"))
    else:
        _memory[f"vin/{vin}"] = _Cached(datetime.now(UTC), decode.model_dump(mode="json"))
    return decode


async def safety_record(make: str, model: str, year: int, *, refresh: bool = False) -> SafetyRecord:
    """Owner complaints and recalls for a make, model and year, from the cache when it's fresh.

    Raises ApiError("upstream_unavailable") when NHTSA can't be reached and nothing is cached,
    rather than answering with zeros. `refresh` skips a fresh cache (an old one is still used
    if the APIs are down).
    """
    make, model = " ".join(make.split()), " ".join(model.split())
    if not make or not model or not 1900 < year < 2100:
        raise ApiError("invalid_input", "A make, model and year are needed to look up safety records.")
    key = _record_key(make, model, year)
    cached = _read_cache("safety", key)
    known = _cached_model(cached, SafetyRecord)
    if known is not None and cached is not None and not refresh:
        fresh_for = FRESH_FOR if known.tc_recalls is not None else FRESH_FOR_WITHOUT_TC
        if cached.age < fresh_for:
            return known
    try:
        record = await _fetch_record(make, model, year)
    except _Unreachable as exc:
        if known is not None:
            log.warning("NHTSA can't be reached (%s); using the record cached %s", exc,
                        cached.fetched_at.isoformat() if cached else "earlier")
            return known
        raise ApiError(
            "upstream_unavailable",
            "NHTSA's safety records can't be reached right now. Try again in a minute.",
        ) from exc
    _write_cache("safety", key, record.model_dump(mode="json"))
    return record


# --- Command-line check ---------------------------------------------------------------------


async def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.services.safety",
        description="Look up a car's NHTSA and Transport Canada safety records, or decode a VIN.",
    )
    parser.add_argument("car", nargs="*", help='make, model and year: ford focus 2014, tesla "model 3" 2019')
    parser.add_argument("--vin", help="decode this VIN with NHTSA vPIC instead")
    parser.add_argument("--refresh", action="store_true", help="ask the APIs even if the cache is fresh")
    args = parser.parse_args(argv)
    try:
        if args.vin:
            decode = await decode_vin(args.vin, refresh=args.refresh)
            if decode is None:
                print("No decode: not 17 valid VIN characters, or vPIC can't be reached.", file=sys.stderr)
                return 1
            print(decode.model_dump_json(indent=2))
            return 0
        if len(args.car) < 3 or not args.car[-1].isdigit():
            parser.error("give a make, model and year, e.g. ford focus 2014")
        make, model, year = args.car[0], " ".join(args.car[1:-1]), int(args.car[-1])
        record = await safety_record(make, model, year, refresh=args.refresh)
    except ApiError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return 1
    finally:
        await close_client()
    print(f"{year} {make} {model}: {record.headline()}")
    print(record.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    sys.exit(asyncio.run(_main()))
