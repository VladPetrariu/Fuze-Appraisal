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
| `POST /v1/listing/read` | multipart field `screenshot`: one to three JPEG or PNG files of the same ad, in order, up to 5 MB each (a Marketplace ad usually takes two) | `ListingDetails`, read by Claude (needs `ANTHROPIC_API_KEY`) |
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
| `app/scripts/` | One-off commands, such as `prewarm.py` (#4) |
| `.cache/` | Cached safety records and VIN decodes (#4); git-ignored, safe to delete |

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
- `AUTH_DISABLED=1` stays on the public server until #12 lands, then comes off for good.
- `ANTHROPIC_API_KEY` goes on when #6 merges. From then on every call spends the team's Claude
  credits.
- Exactly one worker process and one instance: the appraisal jobs (#9) live in one process's
  memory, and a redeploy drops any job in flight. `--workers 1` stops uvicorn from picking up a
  `WEB_CONCURRENCY` the host might set.

The free plan sleeps after about 15 minutes without traffic and takes up to a minute to wake, so
open `/health` a minute before a demo.

The public URL is not in this repo: until #12 lands the public server runs with
`AUTH_DISABLED=1`. Ask the lead for the URL in the team chat, and put it in the app's Account
sheet under "Server address".

If Render is down, run the server locally and expose it with a Cloudflare quick tunnel:
`cloudflared tunnel --url http://localhost:8000` prints a temporary `https://...trycloudflare.com`
address that works while the laptop stays awake and online.
