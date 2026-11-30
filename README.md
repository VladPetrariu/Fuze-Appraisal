# Fuze Appraisals

**Other owners' hindsight, before you buy.**

> **Winner of the Vaultdrive Track at BC Hacks '26**, awarded to the top project of the weekend
> by the final-round judging panel (UBC Okanagan, November 29, 2026).

An iPhone app for someone buying a used car from a private seller. It answers three questions:
is the asking price fair, what goes wrong with this model, and what should I offer?

Screenshot the ad and the app reads it, prices the car with a model trained on past private-sale
ads, and lists what owners of that model complain about. At the car, it scans the VIN and grades
eight walk-around photos. The report says what to offer, flags anything that doesn't add up, and
exports as a PDF.

Built at BCHacks 2026 (UBC Okanagan, November 27 to 29, 2026), theme AFTERLIFE: car ads that
have expired, and complaints owners filed with a safety regulator, get a second life helping the
next buyer.

## How a check works

| Step | What happens |
|---|---|
| 1. Listing | Pick a screenshot of the ad. Claude reads the year, make, model, trim, kilometres, asking price, seller type and location. Or type them. |
| 2. Details | Confirm or fix what was read. |
| 3. Price | Where the asking price sits in the predicted private-sale range (Great deal, Fair price, High, Overpriced, or Suspiciously low), with similar past ads. |
| 4. What to check | NHTSA owner complaints for that model and year, the area most of them are about, recalls, test-drive checks and questions for the seller. The check is saved for the viewing. |
| 5. VIN | At the car: scan the VIN through the windshield (VisionKit), or type it. The phone checks the check digit and whether the VIN's year and maker match the ad. |
| 6. Walk-around | Eight guided photos: front, back, front left tire, both sides, dashboard, engine bay, interior. |
| Report | The offer, private-sale and trade-in ranges, the condition from the photos, the checks, up to five things to inspect in person, other cars for the same money, and a PDF. |

Checks are saved on the phone, so step 4 can be done at home and steps 5 and 6 at the car.

## Where every number comes from

Claude never sets a price. The range, the offer, the trade-in range and the comparisons come from
the price models and past ads. Claude reads the screenshot and the photos and writes the advice,
and any line it writes that contains a digit is dropped or replaced with fixed wording, so the
numbers in the report's text come from the data too.

| In the app | Where it comes from | Code |
|---|---|---|
| Price range (P10 to P90) and typical range (P25 to P75) | Five LightGBM quantile models trained on 50,458 private sellers' ads from the Craigslist dataset, in 2026 Canadian dollars. Inputs: make, model, age and kilometres. | `backend/app/services/pricing.py`, `ml/train/train_price_model.py` |
| Verdict | Where the asking price falls: under P10 suspiciously low, under P25 great deal, up to P75 fair, up to P90 high, above that overpriced. | `ios/FuzeAppraisals/Models/Models.swift` |
| Similar past ads | Private sellers' ads for the same make and model, within 25,000 km and two years of age. Fewer than 20 and the app says the range is wide. | `backend/app/services/comps.py` |
| Complaints, top problem area, recalls | NHTSA's complaints and recalls APIs, cached for a week. Zero complaints is shown as "no records found", never as "no problems". | `backend/app/services/safety.py` |
| Test-drive checks and questions for the seller | One Claude call aimed at the area owners complain about most. Fixed lines are used if Claude fails, times out or refuses. | `backend/app/services/advice.py` |
| Listing fields | Claude reads the ad's screenshot. Anything it can't read is left blank for the buyer to fill in. | `backend/app/services/listing.py` |
| VIN checks | The check digit on the phone and again on the server, then NHTSA's vPIC decode compared with the ad's year and make. | `ios/FuzeAppraisals/Services/VINValidator.swift`, `backend/app/services/vin.py` |
| Condition, odometer reading, photo findings | One Claude vision call sees every photo with its shot name. Miles are converted to kilometres in code. | `backend/app/services/condition.py` |
| Offer | The lower of P25 and the asking price. No offer when there's a red flag. | `backend/app/services/appraisal.py` |
| Red flags | The VIN's check digit is wrong; the VIN's year or maker differs from the ad; the odometer photo differs from the ad by more than 5% and 3,000 km (the range is then repriced at the photo's kilometres). | `backend/app/services/appraisal.py` |
| Trade-in range | A trade-in model: LightGBM P25 and P75 models trained on 530,731 US wholesale auction sales (2014 to 2015, in 2026 Canadian dollars) using make, model, age, kilometres and the photo condition. When it has too few similar sales, or its range doesn't come out below the private-sale range, the report uses 78% of P25 to 77% of P75 instead. | `backend/app/services/tradein.py`, `backend/app/services/appraisal.py` |
| Same money, other cars | Up to three other models of the same body type, within two model years, with at least 20 private ads and a typical asking price within 10% of this car's middle price. A mainstream car never gets premium makes. | `backend/app/services/similar.py` |

## How accurate is it?

We scored the price model on 6,797 private-sale ads held out from training: the newest 10% of our
data by posting date (run on November 28, 2026). For half of them, the middle estimate (P50) was
within 22.72% of the listed price. The listed price fell inside the P10 to P90 range 76.3% of the
time; a well-calibrated range holds about 8 in 10.

| Metric, private-sale test ads | Result | Aim |
|---|---:|---:|
| Median error of the middle estimate (P50) | 22.72% | |
| Listed price inside P10 to P90 | 76.3% | about 80% |
| Listed price inside P25 to P75 | 48.0% | about 50% |
| Median width of P10 to P90 | $8,921 | |

**Against Claude alone:** on the same 47 private-sale test ads, the model's median error was
15.19% and Claude's (`claude-opus-5-5`, one fixed prompt, no data) was 23.53%. Across all 165
scored ads, dealers included, it was 17.63% against 19.8%. Claude was asked about 200 ads; 35
replies couldn't be read as a price and are left out for both.

**Reading the ad:** on 10 test screenshots, Claude read the year, make, model and asking price
right every time, the trim, seller type and location 8 times out of 10, and the kilometres 7 out
of 10 ([`ml/eval/listing_reader_results.md`](ml/eval/listing_reader_results.md)). The Details
step shows every field so the buyer can fix it before pricing.

**Limits:** the past ads are US Craigslist asking prices, converted to 2026 Canadian dollars with
the US used-car price index (FRED) and the Bank of Canada exchange rate. They're asking prices,
not sale prices. Reposts were removed only within the training rows, so a few test ads may repeat
ads the model trained on. The Claude comparison is a small sample. Full results, including error by car
age: [`ml/eval/results.md`](ml/eval/results.md). The script that produced them:
[`ml/eval/accuracy.py`](ml/eval/accuracy.py).

## How it's built

```mermaid
flowchart LR
    app["iPhone app<br/>SwiftUI, iOS 17+"] -- "HTTPS + session token" --> api["FastAPI backend<br/>Python 3.12"]
    api --> model["LightGBM price models<br/>and past-ads table"]
    api --> nhtsa["NHTSA vPIC, complaints, recalls<br/>Transport Canada recalls"]
    api --> claude["Claude claude-opus-5-5<br/>screenshot, photos, advice"]
```

- **iPhone app** (`ios/`): SwiftUI, no third-party packages. VisionKit reads the VIN, AVFoundation
  takes the photos, and `ImageRenderer` draws the PDF. Checks are saved as JSON and photos as
  JPEGs in the app's own folder. Only the backend calls below send anything off the phone.
- **Three answer sources**, picked in the Account sheet: Live server (the backend), Sample data
  (canned answers that work offline, the default) and Offline demo (bundled recorded answers, for
  a demo without Wi-Fi). The screens only see the `AppraisalService` protocol.
- **Backend** (`backend/`): FastAPI. `POST /v1/listing/read` reads the screenshot,
  `POST /v1/precheck` prices the car and finds the complaints (these run at the same time), and
  `POST /v1/appraisal` starts a job the app polls every 1.5 seconds. Routes, errors and settings
  are documented in [`backend/README.md`](backend/README.md).
- **Sign-in:** Sign in with Apple. The backend checks Apple's identity token against Apple's
  public keys and answers with its own session token. Each person gets 20 appraisals a day.
- **Privacy:** screenshots and photos are only held in memory while a request or job runs, and
  are never written to disk or logged. A buyer's VIN decode stays in memory. Jobs are dropped 30
  minutes after they start.
- **Model training** (`ml/`): cleans the Craigslist dataset, converts prices to 2026 Canadian
  dollars, trains the quantile models and scores them on held-out ads.

## Run it

```bash
git clone https://github.com/VladPetrariu/Fuze-Appraisal.git
cd Fuze-Appraisal
cp .env.example .env   # then fill in the values you need
```

### iPhone app

Needs Xcode 16 or later; the app runs on iOS 17 and later.

1. Open `ios/FuzeAppraisals.xcodeproj`, pick an iPhone simulator and press Run.
2. The app starts on Sample data, so every screen works without a server. The Simulator has no
   camera: the VIN step fills in a sample VIN and each walk-around shot saves a placeholder.
3. To use the backend, open Account (top of Home), choose Live server and enter the server's
   address. On a phone, pick your team under Signing & Capabilities and change the bundle
   identifier (`ca.bchacks.fuzeappraisals`). Sign in with Apple needs a paid Apple Developer
   Program membership.

From the command line:

```bash
xcodebuild -project ios/FuzeAppraisals.xcodeproj -scheme FuzeAppraisals -destination 'generic/platform=iOS Simulator' CODE_SIGNING_ALLOWED=NO build
```

### Backend

Set `AUTH_DISABLED=1` in `.env` to skip sign-in locally, and `ANTHROPIC_API_KEY` to read
screenshots and photos. Then:

```bash
cd backend
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

<http://localhost:8000/health> answers `{"ok":true}`, and <http://localhost:8000/docs> lets you
try every route. On a Mac, LightGBM needs OpenMP first: `brew install libomp`. Run one server
process only: appraisal jobs live in its memory.

### Retrain the price model

Download the Craigslist dataset from Kaggle into `data/raw/` with your own Kaggle account
(`data/` is git-ignored and never committed). From the repo root:

```bash
pip install -r ml/requirements.txt
python ml/pipeline/build_listings.py --raw data/raw/vehicles.csv --out data/clean/listings.parquet
python -m ml.train.train_price_model   # rewrites backend/models/
python ml/eval/accuracy.py             # rewrites ml/eval/results.md; model only, no API key
```

`python ml/eval/accuracy.py --claude-sample 200 --seed 7` also prices a sample with Claude alone
(needs `ANTHROPIC_API_KEY` and costs money). The trade-in model trains with
`python ml/train/train_tradein.py --raw data/raw/car_prices.csv --out backend/models`.

### Tests

```bash
cd backend && pytest                   # never touches the internet; pytest -m network calls the live APIs
xcodebuild test -project ios/FuzeAppraisals.xcodeproj -scheme FuzeAppraisals -destination 'platform=iOS Simulator,name=iPhone 15 Pro' CODE_SIGNING_ALLOWED=NO
```

GitHub Actions runs the backend tests and the iOS build on every pull request, for the folders it
changes.

## What's in the repo

| Folder | What's in it |
|---|---|
| `ios/FuzeAppraisals/Screens` | Sign in, Home, the six steps, the checking screen and the report |
| `ios/FuzeAppraisals/Components` | Shared pieces: price bar, chips, rows, buttons, the VIN scanner and camera |
| `ios/FuzeAppraisals/Services` | The backend client, sample and offline answers, saved checks and photos, VIN checks, the PDF |
| `ios/FuzeAppraisals/Models` | The data types (the API contract) and the sample data |
| `ios/FuzeAppraisals/Theme` | Colours, fonts, sizes and number formats |
| `ios/FuzeAppraisalsTests` | Swift tests: verdicts, the offer rule, VIN checks, saved checks, JSON |
| `backend/app` | The FastAPI app: routes, schemas, sign-in, and one file per service in `services/` |
| `backend/models` | The trained model files and the past-ads table the server loads |
| `backend/tests` | pytest suite, with recorded NHTSA answers so it runs offline |
| `ml/pipeline` | Cleans the Craigslist dataset and converts prices to 2026 CAD |
| `ml/train` | Trains the price model and the trade-in model |
| `ml/eval` | The accuracy script and its results, and the listing reader check |
| `docs` | Competitor research |

## Data sources

| Source | Used for |
|---|---|
| [Craigslist Cars and Trucks](https://www.kaggle.com/datasets/austinreese/craigslist-carstrucks-data) (Kaggle, CC0) | Training the price model, similar past ads, other cars for the same money |
| [NHTSA vPIC, complaints and recalls APIs](https://www.nhtsa.gov/nhtsa-datasets-and-apis) | VIN decode, owner complaints, recalls |
| [Transport Canada recalls API](https://tc.canada.ca/en/road-transportation/motor-vehicle-safety/motor-vehicle-safety-recalls-database) | Canadian recall count, fetched and cached alongside NHTSA's (the app shows NHTSA's count) |
| [FRED used cars and trucks price index](https://fred.stlouisfed.org/series/CUSR0000SETA02) and the [Bank of Canada USD/CAD rate](https://www.bankofcanada.ca/valet/docs) | Converting past US prices to 2026 Canadian dollars |
| [Vehicle Sales Data](https://www.kaggle.com/datasets/syedanwarafridi/vehicle-sales-data) (Kaggle) | Training the trade-in model |

## Known limits

- Prices come from asking prices in past US ads, not final sale prices, converted to Canadian
  dollars. The range is wide for rare cars, and the app says so.
- The trade-in model learns from 2014 to 2015 US auction prices. Where it has too few similar
  sales, the trade-in range is a fixed share of the private-sale range, and the report doesn't
  say which of the two it used.
- Title status (salvage, rebuilt) isn't checked.
- Photo grading needs Claude: if that call fails or times out, the appraisal fails with "Couldn't
  grade the photos. Try again." The price check falls back to fixed advice and never fails
  because of Claude.
- Appraisal jobs and daily limits live in one server process's memory, so a restart drops a job
  in progress.
- Offline demo currently replays the sample Ford Focus answers.

## Team

| GitHub | Built |
|---|---|
| [@VladPetrariu](https://github.com/VladPetrariu) | The iPhone app, the backend and its services, the price model, sign-in, VIN scanning and photos |
| [@cyoon5](https://github.com/cyoon5) | The clean listings pipeline, the accuracy script, the trade-in model, similar cars |
| [@reyeszaki](https://github.com/reyeszaki) | Error states, offline demo mode, deleting checks, photos on Home and in reports, Swift tests |
| [@eshaanvin](https://github.com/eshaanvin) | CI, the accuracy results, the listing reader check |
| [@sgoh01](https://github.com/sgoh01) | More backend tests, competitor research |
| [@tqq404](https://github.com/tqq404) | Test listings and a local price spot check |
