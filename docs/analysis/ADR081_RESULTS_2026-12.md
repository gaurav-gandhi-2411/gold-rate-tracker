# ADR 081 results: premium decomposition, anchored point forecast (P4), premium-aware range (R4)

Backtest only. Nothing here is live and nothing here changes the live model or the live range.
Interpreted only against the rule frozen in ADR 081 (hash `6222db2974beb1bc84ae81aa29fae3d81d46d836da5e1a7b85c16f2a873d8d90`, merged in #4450 before any of this was scored).

Provenance (every number below is VERIFIED from these artifacts, except where marked INFERRED):

| Run | What | Code SHA | Artifact |
|---|---|---|---|
| CI run 49161541870 | premium decomposition (exploratory, not in the family) | `ebd23493` (master, #4452) | `reports/adr081/premium_decomposition_run_49161541870.json` |
| CI run 49162493861 | Q1-Q4 (confirmatory) | `467791cb` (branch `feat/adr081-p4-r4-scoring`, PR #4663, draft) | `reports/adr081/anchored_p4_r4_run_49162493861.json` |

Data: hourly world-price bars 2024-07-23 to 2026-12-11 (world-price parity only, no Indian premium in the bars), 319 IBJA days, 197 live folds. The ADR 080 data and this data overlap, so Q1-Q4 are not independent of ADR 080's sample.

**Correction (2027-01-01).** Wherever this document says "live folds" or gives P3's calibration slope (1.21, 1.26, 2.17) and the "current range" of Q3, the scripts read the shadow ensemble's record (`load_oos()` without a path), not P3's. Q1 and Q2 do not use that record. On P3's own past days the slope is 1.60 [0.95, 2.21] (n = 155, run 53145548667). See `P3_LIVE_DIAGNOSIS_2027-01.md`.

## In plain words

1. **Most misses of the live range are world moves after the forecast was made, not the Indian premium.** Of the 37 live folds (out of 160) whose real price fell outside the stated range, 21 were explained by the world price moving after the forecast, 1 by the premium alone, 1 by both, and 14 by neither of the two pieces (the report's own classification; its threshold is in `scripts/analysis_premium_decomposition.py`, not re-derived here). (Run 49161541870, `live_folds`.)
2. **Anchoring on the last published rate and adding the part of the premium already visible (P4) beats both repeating the last rate and the earlier point model P3.** After the Benjamini-Hochberg correction over the 4 tests, all four reject at q = 0.05.
3. **The premium-aware range (R4) is much narrower than today's range and covers about 83% instead of about 77%, but it fails the frozen coverage gate by a hair**, so under the frozen rule it does not enter the shadow. Details and the reason are below.

## Premium vs world move (exploratory, 1,814 backtest origins)

Mean absolute pieces of the miss, in Rs per 10,000 Rs/g (run 49161541870):

| Slice | n | RMS miss | mean abs world move after origin | mean abs premium residual |
|---|---|---|---|---|
| all | 1,814 | 62.8 | 39.5 | 27.6 |
| hours to fix [1,3] | 966 | 51.5 | 25.2 | 26.7 |
| (3,6] | 465 | 59.8 | 46.1 | 26.1 |
| (6,10] | 194 | 80.7 | 60.6 | 29.5 |
| (10,14] | 189 | 94.2 | 74.3 | 33.5 |

The world-move piece grows with the hours left to the fix (25 to 74); the premium piece is nearly flat (27 to 33). Close to the fix, the two are about equal (25.2 vs 26.7); far from it, the world move dominates. The shares in the report add to more than 100% because the two pieces are negatively correlated (cross term about -0.38 overall); do not read them as a partition.

## P4 (point forecast), 1,645 scored origins (run 49162493861)

Mean absolute error in Rs/g, all scored origins (not comparable to the daily MAE figures of ADR 080, which use one slot per day):

| Hours to fix | n | hold | P4 | P4 with beta fixed at 1.0 | P4 with beta fixed at 0.5 |
|---|---|---|---|---|---|
| all | 1,645 | 84.8 | **50.3** | 52.8 | 56.4 |
| [1,3] | 895 | 78.7 | 38.3 | 41.5 | 46.9 |
| (3,6] | 422 | 74.0 | 51.1 | 52.3 | 55.0 |
| (6,10] | 166 | 112.8 | 73.4 | 76.4 | 78.3 |
| (10,14] | 162 | 117.4 | 91.3 | 91.7 | 90.5 |

Mean fitted beta 0.79. P4 beats hold in every bucket, by 41% overall (84.8 to 50.3, VERIFIED arithmetic on the table). The fixed-beta variants are exploratory (not in the family): the fitted beta is better than 1.0 in all but the last bucket, where 0.5 is marginally better (90.5 vs 91.3).

## The four confirmatory tests (BH, q = 0.05, m = 4)

| Test | n (fixes or pairs) | mean difference | one-sided p | BH-adjusted p (INFERRED, hand arithmetic) | Rejected |
|---|---|---|---|---|---|
| Q1 P4 vs P3 (MAE, PM after-close slot) | 110 pairs | 14.9 Rs/g in P4's favour | 0.0159 | 0.0159 | yes |
| Q2 P4 vs hold (MAE per target fix) | 454 fixes | 37.0 Rs/g | 7.3e-12 | 2.9e-11 | yes |
| Q3 R4 vs current range (Winkler per fix) | 165 fixes | 0.0251 (log units) | 4.6e-10 | 9.3e-10 | yes |
| Q4 R4 vs E3 centred on P4 (Winkler per fix) | 165 fixes | 0.000244 (log units) | 0.0084 | 0.0112 | yes |

Q1 has the smallest sample (110 pairs) and the weakest evidence; it is the one to watch in the forward shadow. All use one-sided Diebold-Mariano with Newey-West variance and the small-sample correction, as frozen.

## R4 (range), 625 PM-target origins from 165 fixes (run 49162493861)

Width is in Rs per 10,000 Rs/g (half-width times two), coverage is the share of real prices inside the range (target 0.80):

| Hours to fix | n | current range: coverage, width | E3 centred on P4: coverage, width | R4: coverage [Wilson 95%], width |
|---|---|---|---|---|
| all | 625 | 0.768, 259 | 0.864, 129 | 0.834 [0.802, 0.861], **121** |
| [1,3] | 329 | 0.769, 259 | 0.891, 97 | 0.845 [0.802, 0.880], **86** |
| (3,6] | 165 | 0.770, 259 | 0.885, 126 | 0.861 [0.800, 0.905], **117** |
| (10,14] | 131 | 0.763, 259 | 0.771, 212 | 0.771 [0.692, 0.835], **211** |

No scored origins fell in the (6,10] bucket for PM targets (the report has no such row). The cause was not diagnosed (INFERRED: the slot geometry has no PM-target origins with a live fold in that bucket); it is a hole in the table, not a result.

What it means in rupees: for a 10,000 Rs/g price, the current range is always about Rs 259 wide; R4 is Rs 86 wide in the last 1-3 hours before the fix, Rs 117 at 3-6 hours and Rs 211 at 10-14 hours (VERIFIED, table above). That is 67%, 55% and 18% narrower than today's range respectively (INFERRED arithmetic on the table).

**Frozen gates (ADR 081 shadow entry):** coverage within 0.72-0.88: R4 yes (0.834); width no more than 1.10 times current: yes; **Wilson 95% interval contains 0.80: R4 no, its lower bound is 0.802** (above 0.80 by 0.002, meaning it covers slightly more than the target). The same gate fails for E3 centred on P4 (lower bound 0.835). The frozen rule is not relaxed: **R4 does not enter the shadow.** Nothing in this report is a reason to loosen the gate; a result that misses a pre-registered gate by 0.002 is still a miss.

Two cautions on reading Q3: (a) the "current" range is the live fold's own band held fixed for every slot, so it does not narrow toward the fix at all; most of R4's 57% lower Winkler loss (0.0188 vs 0.0438 log units, VERIFIED) comes from being hours-aware, which E3 centred on P4 is as well. (b) The fairer comparison is Q4: R4 beats E3 centred on P4 by 1.05% in Winkler loss (0.01878 vs 0.01898), significant but small, and so the premium term is worth keeping only if a range of this family is ever promoted.

## The 14 live misses that were neither world move nor premium (added 2026-12-14; exploratory, run 49220336974, sha a3382a43, `reports/adr081_followup/unexplained_misses.json`)

Of the 160 live folds with a band, 37 missed and 14 were classed "neither". The decomposition tested only `W_post` and `R` against the half-width. The forecast error is `e = y - ret = U + W_post + R`, where `U = W_pre - ret` is the part of the move **before** the decision that P3 did not forecast (its reaction error). The decomposition never tested `U`. For the 14 (VERIFIED, n = 14, no multiplicity correction, post-hoc):

- `U` has the same sign as the error in **14 of 14**; it is the largest component in **12 of 14** and exceeds the half-width alone in **9 of 14** (median largest single component 1.16 half-widths). `U + W_post` exceeds the half-width in **13 of 14**; `W_post + R` (the old test, combined) in only 2.
- P3's calibration slope (OLS of the realised log move on P3's forecast, through the origin) is **1.21 over all 160 live folds** (1.26 with an intercept) and **2.17 over the 14**. The brief quoted 1.64; I did not reproduce that figure here and do not know which sample it came from. Either way P3 under-reacts to the pre-decision world move.
- `|U|/half` averages 0.44 on hit folds, 0.58 on explained misses and 0.53 over all folds, so U is large on hits too: it explains the 14, it does not separate misses from hits by itself.
- Input timing: the last bar known at the 22:15Z decision ended 0.25 h (4 folds) or 1.25 h (10 folds) before it, never close to the 3 h stale limit. This is the hourly-bar grid (the 21:00Z bar ends at 22:00Z; the late-open days end 21:00Z), not stale or late inputs.
- Thresholds: the 14 have `max single component / half` from 0.74 to 2.94; 5 of them have no single component above 1.0, and for 4 of those `U + W_post` exceeds the half-width (the 5th, 2026-08-10, does not: its largest piece is `U` at 0.97), so the "neither" label mostly reflects testing components one at a time, not a wrongly set threshold.

Reading: the 14 are mostly P3 under-reacting to a world move that had already happened. That is the term P4 (a walk-forward beta on the pre-decision move) is built to correct, which is consistent with Q1, but it is the same data as Q1, not new evidence; only the forward shadow can test it.

**Why the (6,10] hours bucket has no PM-target origins:** it is the issue-time schedule, not a bug. Hours from each slot to its fix are AM [8.25, 5.5, 3.0, 1.0] and PM [13.25, 5.0, 3.0, 1.0] (computed from `ISSUES`, `scripts/analysis_unexplained_misses.py::hours_to_fix_by_slot`). Only the AM target's 22:15 slot (8.25 h) falls in (6,10]; no PM slot does. R4's gate sample was PM-target origins with a live fold, so that bucket was empty by construction. The ADR 082 forward shadow keeps the same schedule, so the PM judged sample again has no (6,10] entries.

## What the frozen rule says happens next

| Item | Frozen consequence | Status |
|---|---|---|
| P4 | Q1 rejected, so P4 enters the forward shadow | Not built yet. Needs its own registration instant and at least 15 paired forward days before any promotion check (ADR 079 as amended). |
| R4 | Q3 rejected but the Wilson gate fails | Does not enter the shadow. |
| E3 (ADR 080) | Passed all its gates on ADR 080's data | Shadow not built yet (same requirement). ^GVZ becomes a live input only if E3 passes its pre-registered promotion rule. |
| Live model | no change | no change |

## Limits

- Backtest on about 2 years of hourly world bars and 319 IBJA days; the live folds number 197. Overlapping data with ADR 080, so the evidence is not fully independent.
- World-price parity only: the bars carry no Indian premium, so P4's premium term is estimated from official rates, not hourly shop quotes.
- Q1 rests on 110 pairs.
- A backtest of a frozen rule is not a live result. The live P3/range record is unchanged.
