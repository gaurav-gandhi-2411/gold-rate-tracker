# Can the gold forecast be made better? Research of 2026-12-29/30 (ADR 089)

## In plain words

**No new idea beat the forecast method we are already testing (P4).** Nine ideas for the forecast and two for the range were registered first, tuned on older data, and then checked once on 210 rates (July to 11 December 2026) that the tuning never saw. None passed. Nothing goes to a shadow test, and nothing on the site changes.

- **What works:** the basic method. P4 takes IBJA's last rate and adds a fitted share of the world price move since. Over these 210 rates it missed by Rs 52.5 a gram on average; "no change" missed by Rs 89.5.
- **What does not:** changing the time at which the rate is assumed to be set, pulling the rate back toward its usual gap from the world price, reacting differently to large, old or weekend moves, a different slope fit, and stacking those together. On the older data each looked Rs 0.5 to 3.4 a gram better. On the new data each was Rs 0.2 to 0.9 *worse*. That is what tuning to chance looks like.
- **The nearest miss:** taking the world gold price from a gold-backed token (PAXG), which has no monthly contract change, instead of from futures. It was Rs 0.85 a gram better (interval: Rs 0.15 worse to Rs 1.97 better; p = 0.060). It needed about 0.004 after the correction for testing many ideas. It is not a winner.
- **The range:** the two new ranges covered 79% and 80% of rates (target 80%) but were not better than today's.
- **What it is worth:** the most any idea could have won here is small. The upper ends of the intervals against P4 run from Rs 0.4 to 2.0 a gram, or up to 0.02% of the rate. A visitor would not notice it.
- **When could something go live:** nothing from this work. The live tests already running (ADR 082 for gold, ADR 088 for silver) are unaffected and keep their own dates.

**Recommendation:** stop looking for better formulas on the same inputs. Most of the miss comes with time: Rs 38 a gram when the rate is 1 to 3 hours away, Rs 95 when it is 10 to 14 hours away. A forecast that updates as the rate approaches helps more than any formula tried here. The one untested lead is a true Indian rupee rate, for which no source with usable terms was found.

## How the check was done

- Rule: `ml/experiment_family_089.py`, SHA-256 `adcddad4728764c789d7a72347af0ab998769bff53594a0a2101a49a3b2a4460`, committed in `3c3e6790` before any scoring.
- Design run [52570899172](https://github.com/gaurav-gandhi-2411/gold-rate-tracker/actions/runs/52570899172) at `3c3e6790`: 840 forecasts for 240 rates up to 2026-06-26. Picks committed in `fc42c6a4` (`reports/adr089/selection.json`).
- Holdout run [52572156477](https://github.com/gaurav-gandhi-2411/gold-rate-tracker/actions/runs/52572156477) at `fc42c6a4`: 791 forecasts for 210 rates, targets 2026-07-01 to 2026-12-11. It ran once (`reports/adr089/holdout.json`); the script refuses a second run while that file exists.
- All figures below are VERIFIED: generated from those two files. "n rates" is the effective sample: one value per target rate, however many forecasts were made for it. Tests are one-sided Diebold-Mariano with the small-sample correction; intervals are 95%.
- Both runs used an `analysis.yml` menu entry that existed only on the research branch.

## What each idea was, and the design part's verdict

| Idea | Why it could work | Pick | Design gain against P4, Rs/g | Went to the holdout |
|---|---|---|---|---|
| fix_time | IBJA polls prices before it publishes, so the price inside the rate is older | middle of the polling window, both rates | +0.84 (+0.24 to +1.46, p 0.004) | yes |
| premium_pull | an unusual gap from the world price tends to close | half-life 3 rates, window 240 | +0.51 (p 0.37) | yes |
| state_beta | dealers may pass on large, falling or old moves differently | all five states, penalty 0.3 | +3.38 (-0.28 to +9.20, p 0.098) | yes |
| rupee | Yahoo's rupee rate is noisy | separate slope | worse than P4 | no |
| combination | averages often beat single forecasts | window 120 | worse than P4 | no |
| gap_days | weekends and holidays may behave differently | two parts, 29 rates | worse than P4 | no |
| robust_beta | a few outliers can bend the slope | least absolute error, window 120, per window | +1.12 (p 0.21) | yes |
| gold_input | futures jump when the contract changes | PAXG | +2.68 (p 0.096) | yes |
| together | the useful parts might add up | fix_time and robust_beta | +1.72 (p 0.10) | yes |
| adaptive_conformal | a range that corrects itself after misses | E3c scale, window 120, step 0.005 | score 218.6 against 220.6 | yes |
| quantile_regression | width can depend on hours and volatility | window 500 | score 219.9 against 220.6 | yes |

"Better rupee input": FBIL, the RBI archive, Dukascopy and HistData were dropped on their terms (ADR 089), so only reshaped versions of the Yahoo series were tried. Against the ECB's daily rate (n 693) Yahoo's rupee was on average 3.6 per 10,000 below, and the day-to-day change in that gap averaged 2.4 per 10,000: about Rs 3 a gram at Rs 12,500 a gram, which bounds what a cleaner rupee could add (INFERRED).

## Tables

### Holdout: against P4 (primary tests)

| Idea | n rates | P4 miss | Idea's miss | Gain Rs/g | 95% interval | p | BH, all 31 | BH, the 13 |
|---|---|---|---|---|---|---|---|---|
| fix_time | 210 | 52.52 | 52.70 | -0.18 | -0.76 to +0.39 | 0.732 | no | no |
| premium_pull | 210 | 52.52 | 52.68 | -0.16 | -1.73 to +1.46 | 0.579 | no | no |
| state_beta | 210 | 52.52 | 53.41 | -0.89 | -2.33 to +0.31 | 0.908 | no | no |
| rupee | dropped on the design part | | | | | 1 | no | no |
| combination | dropped on the design part | | | | | 1 | no | no |
| gap_days | dropped on the design part | | | | | 1 | no | no |
| robust_beta | 210 | 52.52 | 53.37 | -0.86 | -2.34 to +0.64 | 0.867 | no | no |
| gold_input | 210 | 52.52 | 51.66 | +0.85 | -0.15 to +1.97 | 0.060 | no | no |
| together | 210 | 52.52 | 53.30 | -0.78 | -2.26 to +0.68 | 0.847 | no | no |

### Holdout: against P3 and "no change" (secondary tests)

| Idea | vs P3: n | Gain Rs/g | 95% interval | p | BH | vs no change: n | Gain Rs/g | 95% interval | p | BH |
|---|---|---|---|---|---|---|---|---|---|---|
| fix_time | 46 | +7.57 | -9.14 to +22.87 | 0.197 | no | 210 | +36.76 | +26.20 to +47.43 | <0.0001 | pass |
| premium_pull | 46 | +9.93 | -7.28 to +25.61 | 0.137 | no | 210 | +36.78 | +25.59 to +47.80 | <0.0001 | pass |
| state_beta | 46 | +4.64 | -12.00 to +19.56 | 0.299 | no | 210 | +36.05 | +25.50 to +46.62 | <0.0001 | pass |
| robust_beta | 46 | +5.85 | -9.77 to +20.34 | 0.241 | no | 210 | +36.08 | +25.84 to +46.34 | <0.0001 | pass |
| gold_input | 46 | +11.67 | -5.77 to +27.91 | 0.101 | no | 210 | +37.79 | +27.21 to +48.54 | <0.0001 | pass |
| together | 46 | +5.90 | -8.81 to +19.50 | 0.231 | no | 210 | +36.16 | +25.86 to +46.42 | <0.0001 | pass |

### Holdout: gain against P4 by hours to the rate, window and month (Rs/g; p in brackets)

| Split | n rates | P4 miss | fix_time | premium_pull | state_beta | robust_beta | gold_input | together |
|---|---|---|---|---|---|---|---|---|
| hours [1,3] | 210 | 37.75 | -0.11 (0.632) | -0.80 (0.822) | -1.25 (0.945) | -1.38 (0.916) | +1.00 (0.111) | -1.33 (0.908) |
| hours (3,6] | 203 | 56.64 | +0.05 (0.433) | -0.15 (0.563) | -0.66 (0.880) | -0.24 (0.631) | -0.08 (0.561) | -0.14 (0.573) |
| hours (6,10] | 88 | 78.75 | -0.89 (0.903) | -0.01 (0.502) | -0.55 (0.682) | -2.66 (0.899) | +1.55 (0.120) | -2.48 (0.910) |
| hours (10,14] | 85 | 94.72 | -0.65 (0.830) | +1.24 (0.279) | -1.34 (0.784) | -0.22 (0.537) | +2.12 (0.115) | -0.36 (0.566) |
| target AM | 105 | 58.56 | -0.27 (0.740) | +0.50 (0.356) | -1.32 (0.863) | -1.53 (0.863) | +0.32 (0.306) | -1.34 (0.852) |
| window AM slot 0 | 88 | 78.75 | -0.89 (0.903) | -0.01 (0.502) | -0.55 (0.682) | -2.66 (0.899) | +1.55 (0.120) | -2.48 (0.910) |
| window AM slot 1 | 98 | 72.63 | +0.11 (0.428) | +1.40 (0.200) | -1.38 (0.880) | -0.50 (0.630) | -0.17 (0.560) | -0.28 (0.572) |
| window AM slot 2 | 103 | 51.67 | -0.25 (0.688) | +0.03 (0.493) | -2.02 (0.900) | -1.55 (0.844) | +0.15 (0.435) | -1.55 (0.842) |
| window AM slot 3 | 103 | 38.76 | -0.12 (0.600) | -0.97 (0.745) | -2.33 (0.909) | -2.21 (0.898) | -0.28 (0.646) | -2.03 (0.898) |
| target PM | 105 | 46.48 | -0.10 (0.630) | -0.83 (0.853) | -0.46 (0.883) | -0.18 (0.609) | +1.38 (0.060) | -0.23 (0.638) |
| window PM slot 0 | 85 | 94.72 | -0.65 (0.830) | +1.24 (0.279) | -1.34 (0.784) | -0.22 (0.537) | +2.12 (0.115) | -0.36 (0.566) |
| window PM slot 1 | 105 | 41.72 | same as P4 | -1.60 (0.946) | same as P4 | same as P4 | same as P4 | same as P4 |
| window PM slot 2 | 105 | 36.44 | -0.21 (0.651) | -0.75 (0.738) | -0.34 (0.779) | -0.84 (0.691) | +1.73 (0.139) | -1.08 (0.755) |
| window PM slot 3 | 104 | 25.41 | +0.12 (0.411) | -1.18 (0.806) | -0.45 (0.805) | -0.33 (0.666) | +2.33 (0.102) | -0.19 (0.584) |
| after a gap | 24 | 53.51 | -0.88 (0.864) | +1.55 (0.310) | +1.50 (0.295) | +0.26 (0.476) | -0.74 (0.629) | -1.10 (0.603) |
| no gap | 189 | 52.54 | -0.09 (0.612) | -0.50 (0.722) | -1.01 (0.940) | -1.10 (0.975) | +1.10 (0.030) | -0.91 (0.932) |
| month 2026-07 | 38 | 54.01 | -0.24 (0.605) | -3.77 (0.949) | -0.33 (0.615) | +0.37 (0.398) | +2.40 (0.123) | +0.42 (0.385) |
| month 2026-08 | 42 | 56.06 | -0.58 (0.770) | +0.46 (0.411) | -0.32 (0.662) | -1.88 (0.902) | +0.42 (0.342) | -2.34 (0.932) |
| month 2026-09 | 39 | 47.95 | -0.13 (0.568) | -0.34 (0.578) | -0.74 (0.803) | -0.26 (0.579) | +0.46 (0.318) | -0.34 (0.598) |
| month 2026-10 | 40 | 39.85 | +0.35 (0.199) | +1.07 (0.070) | +0.46 (0.308) | -0.14 (0.589) | -0.20 (0.575) | +0.34 (0.326) |
| month 2026-11 | 33 | 63.80 | +0.29 (0.318) | +0.83 (0.347) | -5.27 (0.949) | -4.08 (0.933) | +2.04 (0.060) | -3.59 (0.923) |
| month 2026-12 | 18 | 58.45 | -1.31 | +1.79 | +1.25 | +1.99 | -0.37 | +2.01 |

### Ranges, holdout (per 10,000 of the rate; lower width and score are better)

| Range | n rates | Coverage (target 80%) | Width | Winkler score |
|---|---|---|---|---|
| E3c (today's) | 210 | 79.7% | 127.4 | 194.4 |
| R4 (today's) | 210 | 78.8% | 124.7 | 195.1 |
| R4c (today's) | 210 | 79.5% | 126.7 | 192.6 |
| adaptive_conformal | 210 | 79.0% | 123.0 | 193.1 |
| quantile_regression | 210 | 80.0% | 127.5 | 193.5 |

| Range idea | Against | Gain in score | 95% interval | p | BH |
|---|---|---|---|---|---|
| adaptive_conformal | E3c | +1.30 | -0.67 to +3.32 | 0.099 | no |
| adaptive_conformal | R4c | -0.55 | -3.39 to +2.27 | 0.646 | no |
| quantile_regression | E3c | +0.97 | -2.03 to +3.93 | 0.266 | no |
| quantile_regression | R4c | -0.88 | -4.56 to +2.66 | 0.685 | no |

| Split | Range | Coverage | Width | Winkler |
|---|---|---|---|---|
| hours [1,3] | adaptive_conformal | 80.0% | 92.2 | 145.2 |
| hours [1,3] | quantile_regression | 81.0% | 94.3 | 142.1 |
| hours [1,3] | E3c | 80.5% | 95.0 | 145.6 |
| hours [1,3] | R4c | 79.8% | 94.5 | 142.9 |
| hours (3,6] | adaptive_conformal | 78.3% | 131.0 | 214.0 |
| hours (3,6] | quantile_regression | 81.8% | 143.6 | 212.9 |
| hours (3,6] | E3c | 79.8% | 131.9 | 216.4 |
| hours (3,6] | R4c | 78.8% | 132.2 | 214.7 |
| hours (6,10] | adaptive_conformal | 75.0% | 179.9 | 276.3 |
| hours (6,10] | quantile_regression | 72.7% | 178.6 | 290.7 |
| hours (6,10] | E3c | 76.1% | 189.1 | 279.0 |
| hours (6,10] | R4c | 78.4% | 197.5 | 279.9 |
| hours (10,14] | adaptive_conformal | 80.0% | 208.9 | 317.1 |
| hours (10,14] | quantile_regression | 77.6% | 210.7 | 323.9 |
| hours (10,14] | E3c | 80.0% | 225.0 | 319.0 |
| hours (10,14] | R4c | 80.0% | 211.4 | 318.6 |
| target AM | adaptive_conformal | 72.2% | 120.4 | 212.1 |
| target AM | quantile_regression | 74.0% | 126.7 | 211.8 |
| target AM | E3c | 72.7% | 123.9 | 214.1 |
| target AM | R4c | 74.9% | 135.2 | 213.9 |
| target PM | adaptive_conformal | 85.9% | 125.7 | 174.1 |
| target PM | quantile_regression | 86.0% | 128.3 | 175.2 |
| target PM | E3c | 86.7% | 130.8 | 174.8 |
| target PM | R4c | 84.1% | 118.3 | 171.3 |
| after a gap | adaptive_conformal | 72.6% | 117.3 | 190.9 |
| after a gap | quantile_regression | 76.4% | 128.9 | 184.0 |
| after a gap | E3c | 71.5% | 121.4 | 192.3 |
| after a gap | R4c | 75.0% | 129.1 | 191.9 |
| no gap | adaptive_conformal | 80.2% | 124.9 | 193.7 |
| no gap | quantile_regression | 80.7% | 128.7 | 195.2 |
| no gap | E3c | 81.0% | 129.4 | 195.1 |
| no gap | R4c | 80.4% | 127.5 | 192.9 |

### Silver, holdout period (exploratory; can win nothing)

| Silver | n rates | Baseline miss | Miss | Gain (points of %) | 95% interval | p |
|---|---|---|---|---|---|---|
| fitted share against no change | 58 | 1.87% | 0.78% | +1.09 | +0.75 to +1.44 | <0.0001 |
| fix_time mid against the fitted share | 58 | 0.78% | 0.78% | +0.01 | -0.01 to +0.02 | 0.263 |
| fix_time 1 against the fitted share | 58 | 0.78% | 0.77% | +0.01 | -0.04 to +0.07 | 0.318 |
| fix_time 2 against the fitted share | 58 | 0.78% | 0.83% | -0.04 | -0.11 to +0.02 | 0.888 |
| fix_time 3 against the fitted share | 58 | 0.78% | 0.85% | -0.07 | -0.17 to +0.02 | 0.915 |
| premium_pull 5 against the fitted share | 58 | 0.78% | 0.78% | +0.00 | -0.04 to +0.05 | 0.460 |
| premium_pull 20 against the fitted share | 58 | 0.78% | 0.77% | +0.01 | -0.03 to +0.06 | 0.277 |
| state_beta size against the fitted share | 58 | 0.78% | 0.79% | -0.01 | -0.04 to +0.03 | 0.624 |

## When is the rate really set?

Exploratory; it selects nothing. For each time before publication, the gap between the rate's move and the world price's move was measured.

| | Hourly prices: best time (95% interval) | 5-minute prices, last 60 days: best time (95% interval) |
|---|---|---|
| Morning | 30 min before (n 158, 30 after to 30 before) | 5 min before (n 30, 0 to 35 before) |
| Afternoon | 30 min before (n 221, exactly 30) | at publication (n 30, 0 to 55 before) |

P4 already uses the hourly price 30 minutes before publication, so there is nothing to correct. Even at the best 5-minute time the rate and the world price differ by 17 to 19 per 10,000, about Rs 21 to 24 a gram at Rs 12,500 a gram (INFERRED). That part is IBJA's own movement, and no world price can predict it.

## Limits

- One period of five and a half months decided. The interval against P4 is about 1 to 3 rupees wide, so a true gain below about Rs 1 a gram cannot be told from none.
- The holdout was new to these ideas but not to the project: P4 and R4c were scored on it before (ADR 080, 081, 082). That helps the baselines, not the new ideas.
- P3 forecasts only the next afternoon rate from the evening, so it could be compared on 46 rates only. All six ideas were ahead of it there by Rs 4.6 to 11.7 a gram; none of those differences is significant.
- The design part contains the import-duty change of 2026-05-13. It may explain why state_beta looked so good there (INFERRED).
- The December row has 18 rates, too few for an interval.
- In the holdout, 72% to 75% of morning rates fell inside the 80% ranges and 84% to 87% of afternoon rates, for today's ranges as well as the new ones. ADR 082 is testing R4c on new days, so nothing is changed here.
- **Silver** has 70 stored rates in all and 58 that could be scored. The fitted share alone took the miss from 1.87% to 0.78%; none of the ideas improved on that.
- No forward shadow record (ADR 082, 085, 086, 087, 088) was read.
