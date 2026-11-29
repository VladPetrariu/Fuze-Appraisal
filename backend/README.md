# Fuze Appraisals backend

A FastAPI server for the iPhone app (Python 3.12): Sign in with Apple, the screenshot reader,
the precheck (price range, past ads, complaints, recalls, what to check) and the appraisal jobs
(VIN, photo grading, red flags, the report). `app/sample_data.py` keeps the 2014 Ford Focus sample
from `ios/FuzeAppraisals/Models/MockData.swift` for the tests' fixtures. Issue numbers below
(#4, #9, ...) point to the GitHub issues each piece was built for.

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

Always run one server process (uvicorn's default; never `--workers 2` or more): the appraisal
jobs live in that process's memory, so a second process wouldn't know the first one's jobs.

On a Mac, `lightgbm` needs OpenMP before it can be imported (the price model uses it):
`brew install libomp`.

## Settings

Read from environment variables and the repo-root `.env` (the server finds it from `backend/` or
from the root). Blank values mean "use the default". Never commit `.env`.

| Variable | Default | What it does |
|---|---|---|
| `ANTHROPIC_API_KEY` | blank | Claude API key, for reading screenshots, grading photos and the precheck's advice. Without it, `/health` and the precheck still work (fixed advice lines); listing reads and photo grading answer `503`. |
| `AUTH_DISABLED` | off | `1` skips the session-token check on every `/v1` route, and every caller is `"dev"`. For local testing; never on the public server once the app signs in. |
| `MAX_CHECKS_PER_DAY` | `20` | Appraisals allowed per person per day. Listing reads and prechecks share a cap of 5 times as many. |
| `APPLE_BUNDLE_ID` | `ca.bchacks.fuzeappraisals` | The bundle ID Apple identity tokens must name as their audience. |
| `SESSION_SECRET` | blank | Signs the session tokens; at least 32 characters. Needed for sign-in, even while `AUTH_DISABLED=1`. Make one with `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`. |

## Routes

The JSON matches `ios/FuzeAppraisals/Models/Models.swift` field for field (`app/schemas.py`), and
`tests/test_contract.py` fails if the two drift apart.

| Route | Takes | Answers with |
|---|---|---|
| `GET /health` | nothing, no sign-in | `{"ok": true}` |
| `POST /v1/auth/apple` | JSON `{"identityToken": "<Apple's JWT>"}`, no session token | `{"token": "<session token>"}` (#12) |
| `POST /v1/listing/read` | multipart field `screenshot`: one to three JPEG or PNG files of the same ad, in order, up to 5 MB each (a Marketplace ad usually takes two) | `ListingDetails`, read by Claude (needs `ANTHROPIC_API_KEY`) |
| `POST /v1/precheck` | JSON `ListingDetails` (year, make, model and kilometres required) | `Precheck` (#7) |
| `POST /v1/appraisal` | multipart field `check` (a `CarCheck` JSON string, sent as a plain form field; the listing needs year, make, model, kilometres and asking price) and optional JPEG files `photo0` to `photo7`, up to 5 MB each | `202` and `{"jobId": "<uuid>"}` (#9) |
| `GET /v1/appraisal/{jobId}` | nothing | `{"status": "queued" \| "running" \| "done" \| "failed", "report": <Report or null>, "error": <error or null>}`; `404` `invalid_input` for an unknown or expired job |

Every error is `{"error": {"code": "...", "message": "..."}}`: `unreadable_screenshot` (422),
`invalid_input` (422, also bad fields and malformed JSON), `unauthorized` (401), `rate_limited`
(429), `upstream_unavailable` (503), `internal` (500). Unknown paths and wrong methods keep their
404 or 405 status and use the code `invalid_input`. Unexpected errors log the route and the
traceback, never the request body.

## Sign-in and daily caps (#12)

The app signs in with Apple once and sends Apple's identity token to `POST /v1/auth/apple`. The
server checks its RS256 signature against Apple's keys at <https://appleid.apple.com/auth/keys>
(fetched with PyJWT's `PyJWKClient` and kept for a day), the issuer `https://appleid.apple.com`,
the audience `APPLE_BUNDLE_ID` and the expiry, with 60 s of leeway for a phone's clock. A
token that fails any check is `401` `unauthorized`; if Apple's keys can't be fetched, it's `503`
`upstream_unavailable`. The answer is a session token: an HS256 JWT signed with
`SESSION_SECRET`, with `sub` (Apple's user ID), `iat` and `exp` 30 days later. The server logs
why it refused a token, never the token itself.

Every other `/v1` route depends on `current_user` (`app/auth.py`): it reads
`Authorization: Bearer <session token>` and answers `401` `unauthorized` when the token is
missing, made up, edited, expired or signed with another secret. Changing `SESSION_SECRET` signs
everyone out. With `SESSION_SECRET` missing or shorter than 32 characters, `POST /v1/auth/apple`
answers `500` `internal` ("Sign-in isn't set up on the server yet."), and so does every other
`/v1` route unless `AUTH_DISABLED=1`.

Daily caps, counted per user in this process's memory (restarting the server, as every deploy
does, starts them over). Nothing about anyone is written to disk; the only other things kept are
in memory until a restart: jobs for 30 minutes, and VIN decodes made during appraisals:

- `POST /v1/appraisal`: `MAX_CHECKS_PER_DAY` (20) per person. The next one is `429`
  `rate_limited`. Every call that gets past sign-in counts, even one that turns out to be
  invalid. Polling `GET /v1/appraisal/{jobId}` doesn't count.
- `POST /v1/listing/read` and `POST /v1/precheck` call Claude too, so they share a second cap of
  5 × `MAX_CHECKS_PER_DAY` (100) per person.
- A day starts at midnight in Kelowna (`America/Vancouver`).
- With `AUTH_DISABLED=1` every caller is `"dev"`, so everyone shares one allowance.

Try it locally with a cap of one (`MAX_CHECKS_PER_DAY=1`, `AUTH_DISABLED=1`): the second
`POST /v1/appraisal` answers `429`. With `AUTH_DISABLED` blank, `POST /v1/precheck` without a
token answers `401`. To test with a real token, a DEBUG build of the app prints Apple's identity
token in the Xcode console after signing in (it lasts about 10 minutes):

```bash
curl -s -X POST localhost:8000/v1/auth/apple -H 'Content-Type: application/json' -d '{"identityToken":"<token>"}'
curl -s -X POST localhost:8000/v1/precheck -H 'Content-Type: application/json' \
  -H 'Authorization: Bearer <session token>' -d '{"year":2014,"make":"Ford","model":"Focus","kilometres":128000}'
```

## Tests

```bash
cd backend && pytest
```

`tests/test_contract.py` checks that the fixtures in `tests/fixtures/` load through their schemas,
that every `PastAd`, `CheckItem` and `InspectionStep` has an `id`, that a `ListingDetails` always
has all eight keys, that each schema has exactly the stored properties of the Swift struct with
the same name (it reads `Models.swift`), and how every route answers with sign-in on and off.

`tests/test_auth.py` covers sign-in and the daily caps (#12). It fakes Apple's key list with a
key pair it makes, so it never calls Apple.

After changing `app/sample_data.py`, regenerate the fixtures with `python -m app.sample_data`.

Plain `pytest` never touches the internet. `pytest -m network` runs the tests marked `network`,
which call the live APIs (today: the safety-records check against the numbers in #4).

## Safety records (#4)

`app/services/safety.py` decodes VINs with NHTSA vPIC and looks up owner complaints and recalls
(NHTSA, plus Transport Canada's recall count). It caches every answer in memory and in
`backend/.cache/` (git-ignored) for a week, and falls back to an older cached answer when the
APIs can't be reached. A first lookup of a popular car takes several seconds (the 2014 Focus
takes about 6 s), so fill the cache before a demo, on the machine the server runs on:

```bash
python -m app.scripts.prewarm
python -m app.scripts.prewarm --car <make> <model> <year> --vin <VIN>   # the demo car from #31
```

Check one car or VIN from the command line:

```bash
python -m app.services.safety ford focus 2014
python -m app.services.safety --vin 1FADP3F26EL999999
```

## Precheck (#7)

`POST /v1/precheck` fills the app's Price and What to check steps. The price model (#5) gives the
range and the past ads, and #4 gives the complaints and recalls. These lookups run at the same
time. The test-drive checks and the questions for the seller come from one `claude-opus-5-5`
call in `app/services/advice.py`, aimed at the areas owners complain about most. Any line from
Claude that contains a digit is dropped. If Claude times out (15 s), fails, refuses or leaves
fewer than two test-drive lines, the fixed lines from `MockData.swift` for the top complaint
area are used, so the precheck never fails because of Claude. Claude's answers are kept in
memory per make, base model and year. Each precheck logs how long pricing, comps, safety and
Claude took. This one is a first lookup of the Focus; with the safety record cached (see
above), the same precheck takes about 2 s:

```text
INFO:     fuze.precheck: Precheck 2014 Ford Focus in 10.93 s: pricing 0.11 s, comps 0.11 s, safety 8.54 s, claude 2.39 s
```

```bash
curl -s -X POST localhost:8000/v1/precheck -H 'Content-Type: application/json' \
  -d '{"year":2014,"make":"Ford","model":"Focus","trim":"SE","kilometres":128000,"askingPrice":8400,"seller":"Private","location":"Kelowna, BC"}'
```

## Appraisal (#9)

`POST /v1/appraisal` checks the request, starts a job in memory and answers `202` at once. The
app polls `GET /v1/appraisal/{jobId}` every 1.5 s. The job (`app/services/appraisal.py`):

1. Uses the check's precheck, or makes one with #7's code when the app sent none.
2. Checks the VIN and grades the photos, at the same time. The VIN check digit is ported from
   `VINValidator.swift` (`app/services/vin.py`), then #4's vPIC decode is compared with the ad's
   year and make. This decode stays in memory only, so a buyer's VIN never goes to disk. One
   `claude-opus-5-5` call (`app/services/condition.py`, 60 s limit) sees every photo with its
   shot name and returns the condition, the odometer reading from the Dashboard photo, up to
   three findings and a test for the model's top complaint area. Miles become km in code.
3. Looks for red flags, and the first one holds the offer (`offer: null`): the VIN's check digit
   is wrong; the VIN's year or make differs from the ad; the odometer photo is off from the ad
   by more than 5% and more than 3,000 km. The odometer flag's range is the price model rerun at
   the photo's kilometres. A VIN flag has no photo reading, so its `photoKilometres`,
   `repricedLow` and `repricedHigh` are `null`. An asking price below P10 adds a warning check
   only. Title status isn't checked, because the ad reader doesn't read it yet.
4. Builds the report: offer `min(P25, asking)`, private sale P25 to P75, the checks, and an
   inspection guide of at most five steps. In order: the odometer flag, the photo findings, the
   model's top complaint area, recall proof, then two standard checks. Numbers come from the
   data. Any Claude text with a digit in it is dropped or replaced with MockData's wording.

The trade-in range comes from #27 (`services/tradein.py`) at the ad's kilometres, with body type and
transmission unknown. "Not graded" is priced as a typical ("Good") car. When the model has too few
similar sales, its range isn't below the private one, or anything fails, it's MockData's P25 × 0.78
to P75 × 0.77.
`similarCars` comes from #28 (`services/similar.py`): up to three other models of the same
body type whose typical asking price is within 10% of this car's P50 (the repriced P50 after
an odometer red flag), each as "2013 Honda Fit · about $11,900". A mainstream car never gets
premium makes. It's `[]` when no car qualifies or the lookup fails; it never fails the report.
With no photos the report still completes, with condition
`"Not graded"`. If Claude fails or times out, the job fails with `upstream_unavailable`
("Couldn't grade the photos. Try again."). Photos stay on the job only while it runs. They're
never written to disk or logged. Jobs are dropped 30 minutes after they start.

```bash
curl -s -X POST localhost:8000/v1/appraisal -F 'check=<check.json' -F photo0=@front.jpg -F photo5=@dashboard.jpg
curl -s localhost:8000/v1/appraisal/<jobId> | python -m json.tool
```

## Layout

| Path | What's in it |
|---|---|
| `app/main.py` | The app, the error handlers and the routes |
| `app/schemas.py` | The API contract: one Pydantic model per Swift type |
| `app/settings.py` | The settings above |
| `app/errors.py` | `ApiError` and the error format |
| `app/auth.py` | Apple token checks, session tokens, `current_user` and the daily caps (#12) |
| `app/routers/auth.py` | `POST /v1/auth/apple` (#12) |
| `app/sample_data.py` | The sample answers |
| `app/services/` | `safety.py` (#4), `pricing.py`, `comps.py`, `features.py` (#5), `listing.py` (#6), `precheck.py`, `advice.py` (#7), `appraisal.py`, `vin.py`, `condition.py` (#9), `tradein.py` (#27), `similar.py` (#28) |
| `models/` | LightGBM model files from #5 |
| `tests/` | pytest suite: the contract, every route, sign-in and caps, pricing, safety records, the appraisal and red flags, with recorded NHTSA answers in `tests/fixtures/` |
| `app/scripts/` | One-off commands, such as `prewarm.py` (#4) |
| `.cache/` | Cached safety records and VIN decodes (#4); git-ignored, safe to delete |

## Price model (#5)

The private-sale range comes from five LightGBM quantile boosters in `models/`: P10, P25, P50, P75
and P90 of `log(price_cad)`, trained on private sellers' ads in the clean Craigslist table from
#24 (2026 CAD). Past ads and similar cars show prices straight from that table. Claude never sets
a price.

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
`models/`. Commit them together; when the server first loads the model it checks that
`price_meta.json` lists the features `features.py` builds.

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

The backend runs on [Render](https://render.com) as a free web service built from `main`. With
Render's auto-deploy on (its default), every merge into `main` redeploys it. The settings live in
the lead's Render dashboard, not in this repo:

| Setting | Value |
|---|---|
| Branch | `main` |
| Root Directory | `backend` |
| Language | Python 3 |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1` |
| Health Check Path | `/health` |
| Instance Type | Free, one instance |
| Environment | `PYTHON_VERSION=3.12.12` and the settings above as each is needed (see below) |

- `PYTHON_VERSION` must be a full version such as `3.12.12` (`3.12` alone isn't accepted), and
  without it a new service gets Python 3.14.
- `SESSION_SECRET` (a new random one, never the one in your local `.env`) and `APPLE_BUNDLE_ID`
  go on before the app signs in with this server. `MAX_CHECKS_PER_DAY` is optional.
- `AUTH_DISABLED=1` comes off for good once the app on the lead's phone has signed in with this
  server (#12). Until then everyone shares the `"dev"` allowance.
- `ANTHROPIC_API_KEY` is needed for listing reads and photo grading. Every such call spends the
  team's Claude credits.
- Exactly one worker process and one instance: the appraisal jobs (#9) live in one process's
  memory, and a redeploy drops any job in flight. `--workers 1` stops uvicorn from picking up a
  `WEB_CONCURRENCY` the host might set.

The free plan sleeps after about 15 minutes without traffic and takes up to a minute to wake, so
open `/health` a minute before a demo.

The public URL is not in this repo. Ask the lead for it in the team chat, and put it in the
app's Account sheet under "Server address".

If Render is down, run the server locally and expose it with a Cloudflare quick tunnel:
`cloudflared tunnel --url http://localhost:8000` prints a temporary `https://...trycloudflare.com`
address that works while the laptop stays awake and online.
