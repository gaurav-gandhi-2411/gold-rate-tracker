# ADR 082: forward shadow of the anchored forecast P4 and the premium-aware bands E3c and R4c

Status: registered 2026-12-14 (GG's brief of 2026-12-14, items 1 and 2). Binding when the PR that carries it merges, with the hash below.
Forward days count from `registered_from` (2026-12-14T18:00:00Z); entries for issue slots before it are never created. ADR 080 (hash `6c0f70fa...`)
and ADR 081 (hash `6222db29...`) stay frozen and are not amended. Nothing here changes the live forecast, the live range or the page.

## Context

ADR 081's results (`docs/analysis/ADR081_RESULTS_2026-12.md`, CI runs 49161541870 and 49162493861): P4 beat P3 (Q1 p 0.016, n 110) and hold
(Q2 p 7e-12); R4 beat the live range (Q3 p 5e-10) and E3 centred on P4 (Q4 p 0.0084); all four rejected by Benjamini-Hochberg at q 0.05. Those are
backtests on about two years of hourly bars and overlap ADR 080's data; they are not live evidence. R4 failed its frozen Wilson gate
(coverage 83.4%, Wilson [0.802, 0.861]) and so did not enter the shadow under ADR 081. E3 centred on P4 also over-covered in that sample
(86.4%, Wilson lower bound 0.835).

R4c calibration (analysis run 49213971194, `scripts/analysis_r4c_scale.py`, data before 2026-12-14 only). The over-coverage is not uniform: over all
1,667 scored origins R4 hits 79.5%, but **PM-target origins hit 82.8% and AM-target origins 75.7%**. The sample the promotion rule judges is
PM targets (the live P3 fold is a PM-fix forecast), so a pooled constant would leave PM over-covering. R4c therefore uses one constant per
target-fix kind, each the 80% conformal rank quantile of `|e| / w_R4` for that kind:

| Kind | origins | fixes | k | bootstrap 95% by fix |
|---|---|---|---|---|
| PM | 851 | 231 | **0.9359342026364773** | 0.875 to 1.019 |
| AM | 816 | 229 | **1.0982650407204064** | 1.012 to 1.205 |

The PM interval contains 1.0: the PM over-coverage is within sampling noise, so k_PM may be doing nothing. It is registered anyway because it is the
value the stated rule gives, and it was fixed before any forward day exists. For transparency the alternatives were: no recalibration (R4 as is) and a
pooled k of 1.0209 (bootstrap 0.943 to 1.078); neither is shadowed. Coverage of R4c on those origins is in-sample by construction and is not evidence.

## Decision

1. **Challengers.** P4 (the ADR 081 anchored forecast `ln pF_hat = ln pL + beta x W_pre`) as the centre; two bands centred on it:
   **E3c** (ADR 081 `E3_centered_P4`: half-width `q_E x sigma x sqrt(hours to fix)`, sigma = max of the slow and fast hourly EWMA volatility and
   GVZ-hourly, q the 80% rank quantile over the last 60 resolved origins of the same hours-to-fix bucket) and **R4c** (ADR 081 R4 half-width
   multiplied by the per-kind constant k above). All parameters are in `ml/experiment_family_082.RULE["params"]`; the writer reads them from there.
2. **Entries.** For each issue slot S of ADR 081 (AM target: 22:15 previous day, 01:00, 03:30, 05:30; PM target: 22:15 previous day, 06:30,
   08:30, 10:30 UTC) the first `check-price` run within 90 minutes after S creates one entry, if the target fix is still unpublished, from inputs known at S.
   An input known exactly at S counts as known (ADR 081). Missed slots are counted, not backfilled. History is rebuilt from the IBJA record and the
   hourly bars on every run; the log is never an input to a later entry. An entry whose target fix is not published within 5 days is void and excluded.
3. **Pairing.** The unit is a target PM fix with at least one entry and a live P3 fold; entries of one fix are averaged within the fix (ADR 081 Q1/Q3 pairing).
4. **Promotion.** P4: rule v7 (ADR 072) against P3 on MAE at the after-close issue, forward days only, at least 20 real days. Bands, E3c and R4c separately:
   ADR 079 as amended: coverage in [0.72, 0.88]; the Wilson 95% interval contains 0.80; mean width at most 1.10x the live band's on the same days; mean
   Winkler (alpha 0.2 on ln pF) strictly lower; at least 15 paired forward days. Because two bands are looked at, a band must also beat the live band's
   Winkler with one-sided Diebold-Mariano p below 0.025 (Bonferroni over 2); if both pass, the lower Winkler wins, never both. ^GVZ becomes a live input
   only if a band built on it is promoted.
5. **Demotion from day one** after any promotion: rolling 30-day coverage outside [0.60, 0.95] or mean width above 1.25x the replaced band's restores the
   replaced band or point automatically. Nothing goes live without a verifier and GG's decision on the wording.
6. **One look per challenger, no earlier look.** Nobody reads or scores the record before its look: `tests/test_adr082_effect_guard.py` pins that only the
   writer, its tests, the registry, the workflow step and docs name it, that no module imports the writer, and that the writer defines no scoring function.

SHA-256 of `ml/experiment_family_082.RULE` (sorted-key compact JSON): `ebe26ed3c7f272f09c8b4f7a963a65ee7ab818fa848e68ccb7fe53a127efa682`.
No number changes after the first forward entry exists.

## Interpretation 1 (2026-12-20, GG's decision, made before any look)

ADR 079's band criteria were written for one band per day. This ADR has up to four entries per paired PM fix. GG fixed the two points that leaves open on 2026-12-20, before anyone had scored an entry. Nothing read the record: the effect guard pins that only the writer, its tests and the registry name it. The only figures seen are the counts the writer prints to the public run log: paired days, entries per kind, and skips.

The paired entries are the logged, non-void entries whose target is a paired PM fix (point 3 above). AM-target entries have no live band, so they are not in the band test.

1. **Coverage:** the mean of the entry hits over all paired entries. A hit means the fix is inside the entry's band, ends included. Its Wilson 95% interval uses **n = the number of distinct target fixes**, because entries for the same fix are not independent, and k = coverage x n.
2. **Width:** compared on **all** paired entries at the same issue slots, which is what the narrowing card shows. The test is the mean band width over the paired entries against the mean width of the live band in effect at each entry's issue slot. That live band is the live P3 fold's band for the target: one per target, the same at every slot. Both are measured in ln-price units, as ADR 081 measured them. The test passes at a ratio of 1.10 or less. The after-close-only comparison (PM slot 0 only) is reported alongside, **informational only**.

Everything else is unchanged: 15 paired days, coverage in [0.72, 0.88], the Wilson interval containing 0.80, the Winkler and Diebold-Mariano rules, P4's rule v7 test, and demotion.

The frozen `RULE`, and its hash `ebe26ed3...` above, are **not** changed. That hash is stored in the encrypted record and checked on every load, so a new `RULE` hash would stop the shadow. The interpretation is a separate frozen dict, `ml/experiment_family_082.INTERPRETATION_1`:

SHA-256 of `INTERPRETATION_1` (sorted-key compact JSON): `ffb9bb89b1dcddc0c0580c606535b8b289817b4c1adc01bc69d0818c4b835a20`.

## Interpretation 2 (2026-12-20, GG's decision "A2b", made before any look)

GG answered the two points in `docs/FOR_GG.md` on 2026-12-20, after Interpretation 1 and before anyone had scored an entry. As before, nothing read the record. No plaintext record exists in either checkout, and the effect guard pins which files may name it.

GG's words:

> 1. Significance at the 15-day band look: use the Harvey-Leybourne-Newbold small-sample corrected Diebold-Mariano test, one-sided, compared against Student-t with n-1 degrees of freedom, n = distinct target fixes; the existing Bonferroni over 2 bands stays.
> 2. P4 promotion: P4 replaces only the point forecast. Per window, compare its absolute error with the model live in that window (P3 after the US close; hourly beta 0.5 in the two daytime windows) using the same HLN-corrected DM, one-sided, Benjamini-Hochberg across the windows, minimum 20 forward days per window. The range comes from whichever band passes its own test (or the current band); direction is P4's forecast vs the latest official rate. Same demotion protections from day one.

How it is applied. Each point marked **CC's reading** is a detail the words leave open. GG can correct any of them with a later interpretation, provided it comes before the look it affects.

1. **The DM test (both looks), CC's reading of option 1a.**
   - It is ADR 081's test spec with no minimum n, applied to the per-target-fix mean of loss(live) − loss(challenger). So n = distinct target fixes.
   - The long-run variance is Newey-West (Bartlett) with lag floor(4 (n/100)^(2/9)), which is 2 at n = 15.
   - Then the HLN factor with h = 1, and p from Student t with n − 1 df.
   - The test is one-sided. A statistic that can't be computed (n < 3, or zero variance) fails.
   - Bands pass at p < 0.025: 0.05 one-sided, Bonferroni over E3c and R4c.
2. **P4's windows, CC's reading.**
   - An entry belongs to the `ml.nextfix` window that holds at its issue slot, given the latest fix published by then:
     - `after_morning_rate` after an AM fix;
     - `after_us_close` after a PM fix, from 22:15Z of that fix's day;
     - `after_afternoon_rate` between the PM fix and 22:15Z.
   - The fix's kind is read from the entry's `last_fix_at`. Every fix event sits at its publish clock (06:30Z AM, 11:30Z PM).
   - An `after_morning_rate` entry counts only when that AM fix is the target day's own. If an earlier day's PM fix is missing, its AM fix can still be the latest at 22:15Z. The live hourly model then forecasts that missing PM, not this target, so there is nothing comparable. The verifier of PR #4950 found this case.
3. **Comparators.**
   - In `after_us_close`: P3's live (not retro) fold for the same target PM fix, point ln pm0 + ret.
   - In `after_morning_rate`: the hourly model, ln last_fix + 0.5 × w_pre. This equals `ml.nextfix_intraday.forecast_at`'s beta-0.5 forecast at the slot. The two use the same bar series, the same base fix, and the same last-bar-at-or-before rule, and the shadow's 3 h staleness cap sits inside the hourly model's 6 h. `tests/test_shadow_082.py` pins this equality and the window assignment against the live function.
   - Loss: absolute ln-price error, averaged within each target fix.
4. **What P4 cannot be tested on, CC's reading.**
   - **AM-target entries.** Every AM issue slot is at or after 22:15Z, inside `after_us_close`. There the live model, P3, forecasts the next PM fix, not the AM fix.
   - **`after_afternoon_rate`.** No ADR 082 issue slot falls in it.
   - So P4 is tested in two windows, `after_us_close` and `after_morning_rate`, and this registration cannot promote it in `after_afternoon_rate`.
5. **Decision.**
   - At least 20 distinct paired target fixes in each tested window.
   - BH at q = 0.05 (ADR 081's level) over the tested windows' one-sided p-values.
   - P4 is promoted, as the point forecast only, in each window BH rejects.
   - One look, on the first day every tested window has 20 paired fixes. The days are counted before any price is read. A failing look is final.
6. **Live, if it passes.** Nothing goes live without a verifier and GG's decision.
   - The range is whichever band passes its own test, else the current band, re-centred on P4.
   - Direction = sign(P4 − the latest official fix).
   - The window's current demotion protections apply to P4 from its first live day, on its own live record: ADR 068's rules, ADR 075's live-only error check, and sticky state.

This replaces the rule v7 wording of `RULE['promotion']['P4']`. `RULE` (`ebe26ed3...`) and Interpretation 1 are unchanged. The tool is `scripts/look_adr082.py --look bands|p4`.

SHA-256 of `INTERPRETATION_2` (sorted-key compact JSON): `1aa9c560ad475251c6641b9de9485aec80b0e355b79b35af37a260c3de4e1c5a`.

## Interpretation 3 (2026-12-26, GG's decision "A2c", made before any look)

GG answered the four points of PR #5144 on 2026-12-26. Nobody had read or scored a shadow entry, and no band had been live for a day.

> a. OK - a band that passes before P4 is decided feeds only the narrowing card; the headline range stays. Condition: the card shows the range only, never P4's point value, until P4 passes its own rule.
> b. OK - P4's number holds between its four daily issue times.
> c. CHANGE - the band's demotion protection must not wait 30 live days. Use the same anytime-valid live monitor as P3 (ADR 075 style), first look at 10 live days, thresholds set by simulation before any live band data exists (report wrongful-demotion and detection rates). The 30-day fixed check may stay as an additional check.
> d. OK - P4's up/down direction stays hidden until GG chooses wording.

**How a and c are applied.** Points marked **CC's reading** are details the words leave open.

1. **The card (a).** `narrowing_source` leaves out `centre` until P4 is promoted in both windows, because one card spans both (**CC's reading**). The published range is still built around P4, so the middle of the range is close to P4 even though its value is never written or drawn.
2. **The monitor (c)**, `ml/band_monitor.py`. One value per live day: the last band shown before that day's fix. From the 10th live day, either check demotes the band, and the state is sticky:
   - **Coverage:** ADR 075's e-process against the 80% target. For P3 it only alerts. Here it demotes (**CC's reading**), because a band is only its coverage and its width.
   - **Width:** mean width over all live days above 1.25x the replaced band's, which is the limit in Decision 5.
3. **Where it runs.** On each window P4 is live in, and separately on the narrowing card, which had no demotion check of its own before this. A demoted or unreadable state removes the card.
4. **The 30-day check of Decision 5 stays** as an additional check. (Changed on 2026-12-27: it only alerts, see Interpretation 4.)

**How the threshold was set.** `scripts/analysis_band_monitor.py`, seed 42, 10,000 paths of 180 live days. The threshold comes from synthetic hits with a true coverage of exactly 80%; the rates below resample backtest origins whose fix came before 2026-12-14, when the shadow was registered. The allowance is ADR 075's 5%.

- Threshold 150: worst wrongful-demotion rate 4.7% (hits correlated at 0.30). On fresh seeds: 0.3% independent, 3.5% at correlation 0.25.
- **Amendment, disclosed.** The first run (51975178860) also tried a check on the interval score against the replaced band's. It could not be calibrated: its worst boundary rate was 3.6% against a target of 2.5% even at the largest setting tried. It was dropped, and the procedure was changed and committed before the second run (51976580531).

**Rates over 180 live days** (range over E3c and R4c, each scored on the first and the last issue of the day):

| True state of the band | Live monitor | 30-day check alone | Both | Both, by live day 30 |
|---|---|---|---|---|
| Covers 80% (wrongful demotion) | 0.2-2.1% | 25.5-51.4% | 25.5-51.5% | 1.1-3.5% |
| As in the backtest, coverage 79-85% (wrongful) | 0.0-1.9% | 37.4-57.4% | 37.4-57.4% | 2.3-4.2% |
| Covers 70% | 55.5-56.9% | 83.8-85.6% | 84.7-86.4% | 13.7-15.0% |
| Covers 60% | 98.9-99.6% | 99.4-99.7% | 99.6-99.9% | 41.5-42.2% |
| Covers 50% | 100% | 100% | 100% | 76.6-88.3% |
| 1.5x the replaced width | 100% | 100% | 100% | 97.5-100% |

**What this shows.**
- Before day 30 the monitor catches only a badly wrong band: at 50% true coverage it has demoted 30-36% by day 20, at 60% 10-17%, at 70% 3-5%.
- **The 30-day check is the larger risk to a good band.** It looks again every day at a fixed limit, so over 180 days it demotes a band that is working in a quarter to more than half of the simulated paths. It was registered in Decision 5 and GG allowed it to stay, so it stays. Removing it, or making it an alert only, would be GG's decision.

SHA-256 of `ml.band_monitor.BAND_LIVE_RULE` (sorted-key compact JSON): `52f15ffd9a1c2069c72c1ffd77e30debeafcd13acc96f487c8825131602a564b`.

## Interpretation 4 (2026-12-27, GG's decision on the 30-day check, made before any look)

Interpretation 3 reported that the fixed 30-day check would demote a working band in 25.5-51.4% of simulated paths over 180 live days. GG decided:

> 30-day check: option (a) - it ALERTS only (one plain line in the daily summary); only the anytime-valid monitor (first look at 10 live days) can demote a band.

1. The demotion half of Decision 5's 30-day rule no longer applies. Its window and limits are unchanged; crossing them is now an alert.
2. The monitor of Interpretation 3 is unchanged (same hash) and is the only check that can demote a band. The "Live monitor" column of the table above is therefore the band's whole demotion rate.
3. The alert is written to the band's own state files (`alert_30d`) and becomes one line in the daily summary (`scripts/gg_digest.band_alert_lines`). It clears by itself when the last 30 days are back within the limits, and it is not shown for a band that has already been demoted (**CC's reading**).
4. **What this gives up**, from the same run: a band whose true coverage is 70% is demoted within 180 days in 55.5-56.9% of paths instead of 84.7-86.4%. The alert is what covers the rest.

No shadow entry had been read or scored, no band had been live for a day, and `PROMOTED_BAND` was None when this was recorded.

SHA-256 of `ml.adr082_live.BAND_30D_RULE` (sorted-key compact JSON): `a6efa4f25eafb0b2c45b4fc31518c1bd8f7c25541d2bfdd5f1d9a77e86b128f9`.

## Interpretation 5 (2026-12-31, GG's decision "1a 2b", made before any look)

Two registered tests covered P4 after the morning rate: Interpretation 2 above, and ADR 087. If both stood, P4 could fail the first and be promoted later by the second, and the total error rate would be above the 5% GG chose. GG decided:

> After-morning window: GG's later rule (ADR 082 Interpretation 2) alone decides - record it as a dated interpretation with its own hash before any P4 data is read; the other registered test for that window is reported for information only and cannot promote. After-afternoon window: no new test now; revisit after the January looks.

1. **After the morning rate, Interpretation 2 decides alone.** A pass promotes P4 there. A failing look is final, and nothing ADR 087 shows later reopens it.
2. **ADR 087's test is reported for information only.** Its rule and hash do not change. It is computed at the earliest together with P4's look here, from the same record, so it cannot show that look's result early (**CC's reading**).
3. **After the afternoon rate, P4 stays untested** and cannot be promoted. No test is registered now; the question comes back after the January looks.

Nobody had read or scored a shadow entry when this was recorded; only the day counts were known (P4: 8 of 20 days on 2026-12-31). `RULE` and Interpretations 1 to 4 are unchanged.

SHA-256 of `INTERPRETATION_5` (sorted-key compact JSON): `f1d6b0f41679c1f9930b6e4ee7a519fd7d73aef0ceed76e6dedc68c4c3037ce2`.

## Interpretation 6 (2027-01-02, GG's decisions on P4's looks, made before any P4 entry was read)

P4's one look was due at 20 paired days per window, where a P4 as good as its backtest would pass about one time in five, and a fail was final. GG decided on 2027-01-01:

> P4 LOOK: replace the single look with a group-sequential design, recorded as a dated interpretation in ADR 082 with its own hash BEFORE any P4 data is read (this supersedes the 60-day interpretation in #5513 - amend it there if it has not merged, otherwise a follow-up PR). Looks at 60, 100 and 150 forward days per window. Overall one-sided alpha unchanged, spent with an O'Brien-Fleming-type spending function (state the exact function and the three boundaries). A pass at any look is final. A fail is final only at the 150-day look. No futility stop. Test (HLN-corrected DM, one-sided), BH across windows and the demotion protections do not change. State exactly how BH combines with the sequential boundaries, and be conservative where there is a choice. Simulate on pre-14-December data only: overall false-pass rate (must not exceed the nominal level), power at the backtest effect size, and the chance of passing at each look. If the false-pass rate exceeds nominal, stop and report instead of merging.

The boundaries first written for two windows broke that limit: 6.0% to 8.0% false passes in the stress cases (run 53182251306), so nothing was merged. GG decided on 2027-01-02:

> P4 LOOKS - STRICT, SINGLE WINDOW IF IT HOLDS. Before any P4 data is read: a. Compute the strict boundaries (same spending function, same lag-1 treatment) for a family of ONE window: after the US close only. Run the same resampled and stress cases, 40,000 paths. b. If the worst false-pass rate is at or under 5% in every case: adopt it. The after-morning P4 shadow continues as a descriptive record only and can never be promoted by this test; say so in the ADR. c. If it exceeds 5% in any case: adopt the two-window strict set you recommended, unchanged. d. Record as Interpretation 6 with a new hash, rewrite #5513's description (it still shows the old boundaries), and merge when green. The 20-day look must be impossible from the moment this merges; confirm with the look job's own output.

The one-window set held in every case (below), so point b applies:

1. **P4 is tested in one window: after the US close, against P3.**
2. **After the morning rate P4 is a descriptive record only.** Its entries go on, no look tests them, and this test can never promote P4 there. This replaces that window's part of Interpretations 2 and 5. ADR 087's result stays for information only, so nothing registered can promote P4 after the morning rate.
3. **Three looks**, on the first day with 60, 100 and 150 paired target fixes. A pass at any look is final and ends the looks. Without a pass by the 150-day look P4 has failed, finally. There is no stop for futility, and a look that does not pass changes nothing.
4. **The spending function** (one-sided, Lan-DeMets, O'Brien-Fleming type): `alpha(t) = 2 (1 - Phi(z(1 - alpha/2) / sqrt(t)))`, with `t` = paired days / 150 and alpha = 0.05.
5. **The boundaries:** the p-value must be at or below **0.00022** at 60 days, **0.00673** at 100 and **0.02901** at 150. They are solved for normal days that each depend on the day before by 0.302, the upper end of the 95% interval measured after the US close (run 53181666109), and rounded down. An undefined p-value does not pass.
6. **Benjamini-Hochberg over one window** has a single level, 0.05, which the three boundaries spend.
7. **Nothing else changes:** the one-sided HLN-corrected Diebold-Mariano test, the overall 0.05, the comparator, the band look at 15 days, and every demotion protection.

### What the simulation found

[Run 53260812759](https://github.com/gaurav-gandhi-2411/gold-rate-tracker/actions/runs/53260812759) at `f4421e27`, `reports/adr082_p4_power/run_53260812759.json`. The condition for adopting (at most 5% in every case, no tolerance) was committed before it ran. Rates published before 2026-12-14 only; 40,000 paths, seed 42.

| No edge: P4 and P3 equally good | Passed by 60 | by 100 | by 150 |
|---|---|---|---|
| Resampled days, blocks of 1 | 0.02% | 0.62% | 2.77% |
| Resampled days, blocks of 2 | 0.01% | 0.57% | 2.67% |
| Resampled days, blocks of 4 | 0.01% | 0.52% | 2.51% |
| Resampled days, blocks of 8 | 0.02% | 0.62% | 2.95% |
| Real days, random signs | 0.07% | 0.94% | 3.65% |
| Normal days | 0.06% | 0.94% | 3.74% |
| Normal days, dependence as measured (0.14) | 0.09% | 1.13% | 4.21% |
| Normal days, dependence at its upper end (0.302) | 0.17% | 1.55% | 4.99% |

The last case is the one the boundaries were solved for, so it lies at the limit by design; with 1,000,000 paths it is 4.96%.

| Look (days) | Has passed by then, P4 as good as its backtest | Has passed by then, P4 half as good | Earliest date | At the pace so far |
|---|---|---|---|---|
| 60 | 4.9% | 0.4% | 2027-03-12 | 2027-04-14 |
| 100 | 50.4% | 10.0% | 2027-05-07 | 2027-07-05 |
| 150 | 88.5% | 35.0% | 2027-07-16 | 2027-10-13 |

- **Other block lengths** give 87.3% to 90.5% by day 150, and 34.5% to 36.8% at half the effect.
- **The price of the strict boundaries is in the weak case.** A P4 half as good as its backtest fails about two times in three.
- **The power figures are optimistic.** The effect (14.0 basis points, 147 days) comes from the days P4 was designed on, and P3's side uses its stored record, re-run days included.
- **After the morning rate there was nothing to detect in the backtest:** P4 and the hourly model miss by the same amount there (0.0 basis points, 228 days). Dropping that window costs little and lets the evening keep the whole 5%.
- **The dates are projections (INFERRED).** After the US close 9 days were paired on 2026-12-31. The earliest date assumes every later weekday adds one, with no holidays; the last column uses the 9 of 13 weekdays that did so far.

**No P4 entry had been read or scored.** Checked again on 2027-01-02:

| What could have read it | What it did |
|---|---|
| The look tool, all 10 runs of `adr082-look.yml`: 52149084774, 52378781368, 52421929831, 52629621929, 52824382543, 52855800121, 53033349496, 53049741503, 53194790691, 53211004929 | Each log was opened. Each says "counts only" for both looks, and none has an `ADR082-RESULT` line. The tool counts days before it reads a price |
| The writer, `ml/shadow_082.py` in `check-price.yml` | Logs counts and dates, by its code |
| Other code: a search of every branch for the record's name | Only `check-price.yml`, `adr082-look.yml`, the writer, the look tool, the encryption script and tests. The effect guard fails on any other file |
| All 38 `analysis.yml` runs from 2026-12-14 on, 49213612329 to 53260812759, searched at each run's own commit | No analysis script names the record. The ones that compute P4 stop at 2026-12-14 (ADR 089, the band monitor, this simulation), or ran before the first entry (the R4c scale, the unexplained misses) |
| Anyone outside GitHub | The record is encrypted; the key exists only as a repository secret |

**Known when this was decided:** the day counts, and P3's own errors on these same evenings, which the public accuracy table and the diagnosis of 2027-01-01 show. P3 is P4's comparator, and it has done worse since late November. So one side of the comparison had been seen. That gives no one the result, and it does not favour P4: a longer test passes a P4 with no edge no more often.

SHA-256 of `INTERPRETATION_6` (sorted-key compact JSON): `a2dcef2d37dd37d39809845a7af19291812432e48d825dc89dd99803b42945ec`.

## Notes of 2026-12-27 (made before any look; no rule changes)

**1. The middle of the card's range (GG's decision).** The range is symmetric in ln price around P4, so anyone can work out P4's value from its two ends to within about a rupee. GG accepts this: the band is what is tested and shown, and the site never presents the midpoint as its forecast. Nothing changes in the card.

**2. How the looks are taken.** The dry run of the promotion path found that nobody could have taken the look: the record is readable only on the runner, and a test forbade any workflow from running the look tool. So:

- `adr082-look.yml` runs `scripts/adr082_look_run.py` daily at 17:10 UTC, and `check-price.yml` starts it when GitHub skipped it. Before a look's day it prints counts only. A taken look writes one ops-log line, then prints aggregates, and appears once, with its numbers, in the next daily summary. If the ops log cannot be read or written the run fails and prints no result.
- **One look, whatever day the run happens (CC's reading of "one look, on the first day", Interpretation 2, point 5).** The look day is the first target day by which every tested group has its registered number of distinct paired fixes: 15 for the bands, 20 in both windows for P4 (since Interpretation 6: 60, 100 and 150, after the US close only). Entries for later targets are left out. On the day itself this changes nothing. If a run is missed, a later run gives the same answer as one on time, provided every earlier target was already resolved when the first run would have looked. A target resolved late can move the look day. The first run that finds enough days is the look, and it is not repeated.
- `scripts/apply_adr082_look.py` turns the result into the change: the switches for a winner, or only the result file under `reports/` when nothing passed. It works out the winner again from the numbers and refuses a result that disagrees.
- The effect guard used to require the switches to be off. It now lets a switch be on only when the committed result of its look promotes exactly that band or window.

`tests/test_adr082_promotion.py` runs the whole path on synthetic records, pass and fail. No shadow entry had been read or scored when this was written.

## Implementation (what is merged with this ADR)

- `ml/shadow_082.py`: the writer, run by one new `check-price.yml` step that is `continue-on-error` (a new check starts non-blocking, `.claude/CLAUDE.md`).
  It reads the IBJA record and `data/macro_intraday.parquet`, fetches ^GVZ daily closes (public; cached in the record), writes only
  `data/adr082_shadow.json` (encrypted, ADR 060 registry, gitignored). Runtime leak guard: every input's `known_at` is checked with `ml.leak_guard`
  against S; a violation skips the entry and counts it.
- `tests/test_shadow_082.py`: for sampled origins of a synthetic world the writer reproduces the ADR 081 backtest's beta, E3c half-width and R4 half-width
  to 1e-12, an entry does not change when later data changes, slots are logged once, late and post-publication slots are refused, void and idempotence.
- Proof that the live forecast is unchanged: the writer has no import path to, and no mention of, `forecast.json`, `ml.inference` or the calibration;
  the guard test asserts it; the first real run's before/after `forecast.json` comparison is in `docs/analysis/ADR082_REGISTRATION_2026-12.md`.

## Consequences

- Earliest look as first registered (P4's 20-day look no longer exists: its looks are at 60, 100 and 150 days, earliest 2027-03-12, Interpretation 6): about 15 paired forward days for a band and 20 real days for P4, counting weekdays with a published PM fix from 2026-12-15:
  15 days is 2027-01-04 and 20 days is 2027-01-11 with no IBJA holidays; each holiday (Dec 25, Jan 1 are candidates) moves them one day later.
- The backtest wins are not live evidence; E3c is expected to need no change but may over-cover again (it did in the backtest) and then fail the Wilson
  gate; that result would be final for this registration.
- Entries only exist for slots a run reaches within 90 minutes: the 3-hourly cron (01:37, 04:37, 07:37, 10:37, 13:37, 16:37, 19:37, 22:37 UTC) and the
  Worker's 22:45Z window reach slots 22:15, 01:00, 03:30, 06:30 (PM) and 10:30; slots 05:30 (AM, after the 06:30 fix publishes) and 08:30 are mostly missed. The
  hours-to-fix mix of forward entries therefore differs from the backtest's; per-bucket results are reported, and the pooled test is per fix.
- The runtime history is the last 60 days of hourly bars (`macro_intraday.parquet`), not the 730 days of the backtest; the writer skips an entry until
  beta (40 origins of the fix kind) and the bucket window (20 origins) exist, and counts it.

## Alternatives

- Pooled k (1.0209): rejected, it leaves PM, the judged sample, over-covering by the same evidence.
- Calibrate k on the PM sample with a live fold only (the 625-origin sample that failed the gate): rejected, it is the sample the gate was read on, so it would
  tune to the failure; the per-kind constants use every scored origin before the registration.
- Wait for the backtest to be repeated with more data: rejected, every day of delay moves the first forward look.
- Log at exact issue instants with a dedicated scheduler: rejected for now; it needs infrastructure, and per-fix pairing tolerates missed slots.
