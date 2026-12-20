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

- Earliest look: about 15 paired forward days for a band and 20 real days for P4, counting weekdays with a published PM fix from 2026-12-15:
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
