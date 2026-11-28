# Price model accuracy

Run 2026-11-28T21:07:50+00:00 on commit `169daadeb25b0a630dc4fe39e4e49441eaffe380`. Scored on the rows flagged `is_test` (cutoff date 2026-10-31; ads posted that day can be in training or test).

The model is trained on private sellers only, so the private-seller column is the one that describes its job. "All test ads" also includes dealers.

| Metric | Private sellers | All test ads |
|---|---:|---:|
| Test ads | 6,797 | 19,251 |
| Median error of P50 | 22.72% | 20.88% |
| Real price inside P10 to P90 (aim: about 80%) | 76.3% | 73.2% |
| Real price inside P25 to P75 (aim: about 50%) | 48.0% | 44.9% |
| Median P10 to P90 width, CAD | $8,921 | $10,976 |
| Median P10 to P90 width, % of P50 | 89.69% | 81.4% |
| Rows with crossed predictions (sorted) | 186 | 700 |

## By car age: private sellers

| Age at posting (years) | Ads | Median error | Inside P10 to P90 |
|---|---:|---:|---:|
| 0-3 | 225 | 16.58% | 76.9% |
| 4-7 | 630 | 17.09% | 72.4% |
| 8-12 | 1,915 | 18.48% | 75.8% |
| 13+ | 4,027 | 26.69% | 77.1% |

## By car age: all test ads

| Age at posting (years) | Ads | Median error | Inside P10 to P90 |
|---|---:|---:|---:|
| 0-3 | 1,616 | 16.58% | 74.3% |
| 4-7 | 3,137 | 16.95% | 75.0% |
| 8-12 | 6,310 | 18.53% | 73.5% |
| 13+ | 8,188 | 26.78% | 72.0% |

## Model against Claude alone

`claude-opus-5-5`, 200 ads sampled from all test ads with seed 7. 35 replies couldn't be read as a price (refusals: 0) and are left out for both.

| Same ads | Scored | Model median error | Claude median error |
|---|---:|---:|---:|
| All sampled ads | 165 | 17.63% | 19.8% |
| Private sellers in the sample | 47 | 15.19% | 23.53% |

Limits: the prompt asks for a private-sale price, but the sample includes dealer ads. Claude may know little about prices in the posting month. The seed always picks the same ads, and a re-run reuses completed replies that were saved. Refused, cut-off and empty replies are asked again. New replies could change the numbers.

The test ads cover only a few days. Some may repeat training ads. This report doesn't measure how that affects the results.
