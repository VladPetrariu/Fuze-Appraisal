# Fuze Appraisals backend

A FastAPI server for the iPhone app (Python 3.12). Today every `/v1` route answers with fixed
sample data, the 2014 Ford Focus from `ios/FuzeAppraisals/Models/MockData.swift`. The real
screenshot reader (#6), precheck (#7) and appraisal jobs (#9) replace the sample answers.

## Run it locally

From the repo root, copy the settings file once and turn sign-in off for local testing:

```bash
cp .env.example .env
```

Then set `AUTH_DISABLED=1` in `.env`, and from `backend/`:

```bash
cd backend
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Open <http://localhost:8000/health> (should show `{"ok":true}`) or <http://localhost:8000/docs>
to try every route in the browser.

On a Mac, `lightgbm` needs OpenMP before it can be imported (the price model, #5, uses it):
`brew install libomp`. Nothing in the skeleton imports it yet.

## Settings

Read from environment variables and the repo-root `.env` (the server finds it from `backend/` or
from the root). Blank values mean "use the default". Never commit `.env`.

| Variable | Default | What it does |
|---|---|---|
| `ANTHROPIC_API_KEY` | blank | Claude API key, for reading screenshots and photos (#6 on). `/health` and the sample routes work without it. |
| `AUTH_DISABLED` | off | `1` skips sign-in on every `/v1` route. Until #12 lands, sign-in is off only when this is `1`; with it blank, every `/v1` route answers 401. |
| `MAX_CHECKS_PER_DAY` | `20` | Appraisals allowed per person per day (#12). |
| `APPLE_BUNDLE_ID` | `ca.bchacks.fuzeappraisals` | The bundle ID Apple sign-in tokens must name (#12). |
| `SESSION_SECRET` | blank | Signs the session tokens the backend hands out (#12). |

## Routes

The contract is in the pinned issue #46; the JSON matches `ios/FuzeAppraisals/Models/Models.swift`
field for field (`app/schemas.py`).

| Route | Takes | Answers with |
|---|---|---|
| `GET /health` | nothing, no sign-in | `{"ok": true}` |
| `POST /v1/listing/read` | multipart field `screenshot` (a file) | `ListingDetails` (sample) |
| `POST /v1/precheck` | JSON `ListingDetails` | `Precheck` (sample) |
| `POST /v1/appraisal` | multipart field `check` (a `CarCheck` JSON string, sent as a plain form field) and optional files `photo0` to `photo7` | `202` and `{"jobId": "<uuid>"}` |
| `GET /v1/appraisal/{jobId}` | nothing | `{"status": "done", "report": <sample Report>, "error": null}` |

Every error is `{"error": {"code": "...", "message": "..."}}`: `unreadable_screenshot` (422),
`invalid_input` (422, also bad fields and malformed JSON), `unauthorized` (401), `rate_limited`
(429), `upstream_unavailable` (503), `internal` (500). Unknown paths and wrong methods keep their
404 or 405 status and use the code `invalid_input`. Unexpected errors log the route and the
traceback, never the request body.

## Tests

```bash
cd backend && pytest
```

`tests/test_contract.py` checks that the fixtures in `tests/fixtures/` load through their schemas,
that every `PastAd`, `CheckItem` and `InspectionStep` has an `id`, that a `ListingDetails` always
has all eight keys, that each schema has exactly the stored properties of the Swift struct with
the same name (it reads `Models.swift`), and how every route answers with sign-in on and off.

After changing `app/sample_data.py`, regenerate the fixtures with `python -m app.sample_data`.

## Layout

| Path | What's in it |
|---|---|
| `app/main.py` | The app, the error handlers and the routes |
| `app/schemas.py` | The API contract: one Pydantic model per Swift type |
| `app/settings.py` | The settings above |
| `app/errors.py` | `ApiError` and the error format |
| `app/auth.py` | `current_user`, a stub until #12 |
| `app/sample_data.py` | The sample answers |
| `app/services/` | Empty; #4, #5, #6, #7 and #9 add modules here |
| `models/` | LightGBM model files from #5 |
| `tests/` | The contract test and its fixtures |

## Price model (#5)

Every price comes from five LightGBM quantile boosters in `models/`: P10, P25, P50, P75 and P90
of `log(price_cad)`, trained on private sellers' ads in the clean Craigslist table from #24
(2026 CAD). Claude never sets a price.

| File | What it does |
|---|---|
| `app/services/features.py` | Builds the model input; training, the accuracy script (#25) and the server all use it. Imports nothing from `app.*`. |
| `app/services/pricing.py` | `predict_range(listing) -> PriceRange`, rising and rounded to $100 |
| `app/services/comps.py` | `find_comps(listing) -> (comparableCount, pastAds)`; `load_comps()` is the table #28 reads |
| `models/price_p10.txt` ... `price_p90.txt` | The boosters |
| `models/price_meta.json` | Training date, row counts, the holdout cutoff date (#25 checks it), features, category lists, the CPI and FX factors and the holdout numbers |
| `models/comps.parquet` | Every private seller's clean listing (no reposts), for comparable sales |

Quick check, from `backend/`:

```bash
python -m app.services.pricing 2014 Ford Focus 128000
```

It prints the `PriceRange`, the number of comparable sales and up to five past ads.
`tests/test_pricing.py` covers the missing-field errors, the range's shape and the comps.

### Retrain

From the repo root, with `data/clean/listings.parquet` and `data/clean/listings_meta.json` from
#24 in place (the Python teammate shares them; `data/` is never committed):

```bash
pip install -r ml/requirements.txt
python -m ml.train.train_price_model
```

It takes about a minute. It keeps private sellers' ads only (`seller_type == "owner"`: dealers
ask retail), trains only on rows where `is_test` is false (#25 scores the rest), drops reposts,
uses the newest 10% of the training rows to pick the number of rounds, refits on all training
rows, prints the holdout's median % error and P10-to-P90 share, and rewrites the seven files in
`models/`. Commit them together; the server checks at startup that `price_meta.json` lists the
features `features.py` builds.

### How it prices

- **Inputs:** make, model, year and kilometres, all the app knows before the VIN step. Make and
  model go through `normalize_make` and `model_key` from `ml/pipeline/normalize.py` before any
  lookup, so `"Ford" "F-150 XLT"` and the table's `ford` `f150` match.
- **Age, not model year.** The model learns prices by age when the ad went up (posted year minus
  model year) and serves with 2026 minus model year, so a car is priced like same-model cars of
  the same age, in 2026 dollars, whenever the ads were posted. Given the model year as well, it
  could price a car at the age it had when the ads went up.
- **Rare and unseen cars:** a make or base model with fewer than 30 training rows, or one the
  table has never seen, is priced as `other`. Its comp count is small, so the app shows its
  thin-data note.
- **Comparable sales:** private sellers' ads for the same make and base model, kilometres within
  25,000, and an age when posted within 2 years of the listing's age now, the same rows the model
  prices from. For ads posted in 2026 that's the same as a model year within 2; `MATCH_ON` in
  `comps.py` switches to plain model years.

### `ml/` and `models/` on the host

`features.py` imports `ml.pipeline.normalize` from the repo root. Run from `backend/` without
`PYTHONPATH=..`, it adds the repo root to `sys.path` itself, so the host needs the whole repo
checked out, not just `backend/` (a "root directory: backend" setting is fine if the host still
clones everything). `models/comps.parquet` is committed: it's under 1 MB, far below the 50 MB limit. If
a rebuild ever goes over 50 MB, add it to `.gitignore` and copy it into `backend/models/` on the
host after each deploy.

## Deploy

Whatever the host, it needs:

- HTTPS, Python 3.12, root directory `backend`
- Build command: `pip install -r requirements.txt`
- Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1`
- Exactly one worker process and one instance: the appraisal jobs (#9) live in one process's
  memory. `--workers 1` stops uvicorn from picking up a `WEB_CONCURRENCY` the host might set.
- The variables above, set in the host's dashboard, never committed.

Free tiers can sleep when idle and take a while to wake, so open `/health` a minute before a demo.

The public URL is not in this repo: until #12 lands the public server runs with
`AUTH_DISABLED=1`, and from #6 on every call spends the team's Claude credits. Ask the lead for
the URL in the team chat, and put it in the app's Account sheet under "Server address".
