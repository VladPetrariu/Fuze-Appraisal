# BCHacks 2026 — Team Project

Our entry for BCHacks 2026 at UBC Okanagan (Nov 27–29, 2026).
Submissions are due **Sunday, Nov 29 at 12:00 pm**.

## Fuze Appraisals

An iPhone app for someone buying a used car from a stranger: is the price fair, what breaks on
this model, and what should they offer? One check walks through six steps (listing, details,
price, what to check, VIN, walk-around) and ends in a report with a PDF.

**Status:** the iOS app is a working prototype on sample data. Prices come from
`ios/FuzeAppraisals/Models/MockData.swift`; the complaint and recall counts in it are real NHTSA
figures. The VIN check digit and the VIN-to-ad match are real checks. The backend and price
model are not built yet.

## How accurate is it?

The price model was scored on 6,797 private-sale ads from the newest 10% of listings, which it
never saw in training (run 28 Nov 2026 on `main`, #13). The model is trained on private sellers, so
these are its numbers:

| Metric (private-sale test ads) | Result | Target |
|---|---:|---:|
| Median error of the middle estimate (P50) | 22.72% | |
| Asking price inside the P10 to P90 range | 76.3% | about 80% |
| Asking price inside the P25 to P75 range | 48.0% | about 50% |
| Median width of the P10 to P90 range | $8,921 | |

**Against Claude alone:** on the same 47 private-sale test ads, the model's median error was
15.19% and Claude's (`claude-opus-5-5`, one fixed prompt, no data) was 23.53%. Across all 165
sampled ads, dealers included, it was 17.63% against 19.8%. Claude was asked about 200 ads; 35
replies couldn't be read as a price and are left out for both.

Limits: the listings are US Craigslist asking prices, converted to 2026 Canadian dollars, not
final sale prices. The Claude comparison is a small sample. Full results, including error by car
age: [`ml/eval/results.md`](ml/eval/results.md).

## Getting started

```bash
git clone https://github.com/VladPetrariu/Hackathon-Nov.27-2026.git
cd Hackathon-Nov.27-2026
cp .env.example .env   # then fill in your keys
```

### iOS app

Needs Xcode 16 or later; the app targets iOS 17 and later.

1. Open `ios/FuzeAppraisals.xcodeproj`.
2. Pick an iPhone simulator and press Run.
3. To run on a phone, choose your team under Signing & Capabilities and change the bundle
   identifier (`ca.bchacks.fuzeappraisals`) to one of yours. Sign in with Apple needs a paid Apple
   Developer Program membership.

From the command line:

```bash
xcodebuild -project ios/FuzeAppraisals.xcodeproj -scheme FuzeAppraisals -destination 'generic/platform=iOS Simulator' CODE_SIGNING_ALLOWED=NO build
```

The Account button on Home has prototype switches: load the sample checks, remove all checks,
or make the next report show an odometer red flag.

| Folder | What's in it |
|---|---|
| `ios/FuzeAppraisals/Theme` | Colours, fonts and sizes. Restyling the app happens here. |
| `ios/FuzeAppraisals/Components` | Shared pieces: price bar, verdict chip, ghost card, check rows, buttons |
| `ios/FuzeAppraisals/Screens` | Sign in, Home, the six steps, checking, report |
| `ios/FuzeAppraisals/Models` | The data types and the prototype's sample data |
| `ios/FuzeAppraisals/Services` | Saved checks, VIN validation, the PDF, and `AppraisalService`, which the backend will implement |

## Team workflow

- Branch off `main` for each feature: `git switch -c feature/<name>`
- Open a pull request to merge back into `main`
- Never commit `.env` or API keys. Add new variable names to `.env.example`
