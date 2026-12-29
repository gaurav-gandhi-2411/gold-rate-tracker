# ADR 088: a silver forecast that has to earn its place

**Status:** registered 2026-12-29 (GG's brief of 2026-12-28, item 4), before anything was scored. The rule is `ml/experiment_family_088.RULE`; its SHA-256 is at the foot of this page and is checked on every run. It counts issue times from 2026-12-31T00:00Z.

Nothing a user sees changes with this ADR. Until the look below passes, the silver page says only that a forecast is being tested: no number, no direction.

## Context

- The silver page shows IBJA's latest silver rate and its history (ADR 059). GG asked for a forecast that earns its place the way gold's did: a rule fixed in advance, a test on days that had not happened yet, and "no change" as the thing to beat.
- **IBJA's silver history is thin.** The page IBJA offers starts on 2026-08-28: 80 afternoon rates by 2026-12-28. Morning rates are kept only since late December. A backtest on that is weak evidence, whatever it shows. This is why only the forward test decides.
- World silver (COMEX futures in rupees) has about two years of free hourly prices. That can test the world part and the width of the range, not how closely IBJA follows it.

## Decision

1. **What is forecast.** IBJA's next silver 999 rate, morning or afternoon, whichever comes next after the issue time. Ten issue times each weekday (UTC): 01:00, 03:30, 05:30, 07:30, 09:00, 10:30, 13:00, 16:00, 19:00, 22:15.
2. **The forecast.** Last rate x (world silver in rupees now / at the last rate)^beta. Three versions compete: beta fitted on past afternoon rates known at that time (at most 120 pairs, at least 40), beta 1.0 and beta 0.5. The opponent is "no change": the last rate.
3. **The range.** Forecast x exp(±q x scale), where scale = sqrt(variance per hour x open hours to the rate + noise²). The variance is a weighted average of recent hourly moves (half-life 72 bars). The noise is how far IBJA's rate usually lands from the fitted line. q comes from the last 60 published rates, so that the range would have held 80% of them. "No change" gets its own range, built the same way from the hours since the last rate.
4. **The record.** `shadow-088.yml` runs once each weekday and logs every issue time whose target date has passed. No parameter is chosen by hand, and every input is dated at or before the issue time, so computing it a day later gives the same number, except where Yahoo has revised a bar. The record is encrypted, stays on the `shadow-data` branch, and the log shows counts only. `tests/test_adr088_effect_guard.py` fails if any other file reads it.
   *Added 2026-12-29, before the first issue time counted; no number of the rule changes.* A logged entry never changes, so an entry must not be logged while a rate before it could still be filled in. If a weekday rate is missing, everything that aims past it waits until the record has rates of three later days. IBJA's page repeats its last four days, so by then the missing rate would have been read, and it counts as a holiday. This delays an entry; it does not change its numbers.
5. **One look**, on the first 20 target dates with a full set of forecasts and ranges. The unit is one date, so n = 20. A version passes only if all of these hold:
   - **Point:** its absolute error is lower than "no change", by the one-sided Diebold-Mariano test with the Harvey-Leybourne-Newbold correction, p at most 0.05 / 3 (three versions).
   - **Coverage:** 72% to 88% of rates inside the range, and the Wilson 95% interval contains 80%.
   - **Width:** at most 1.10 times that of "no change".
   - **Interval score (Winkler):** lower than that of "no change", by the same test at the same level.

   If more than one passes, the one with the lowest error is taken. A failed look is final until a new registration on later dates.
6. **If it passes,** the forecast and its range go on the silver page with their measured record. GG approved this in advance on 2026-12-28. A verifier checks the page change first.
7. **If it fails,** the page keeps one plain line and nothing else changes.
8. **Demotion, from the first live day, on live days only.** The forecast leaves the page, and does not return by itself, when:
   - from 10 live days, the range check of `ml/band_monitor.py` trips (its thresholds are unchanged);
   - from 20 live days, the mean error over all live days is not below that of "no change".

**When.** 20 dates from Thursday 2026-12-31 end on 2027-01-27 if IBJA publishes on every weekday, and one day later for each holiday; 1 January and 26 January are candidates, which gives 2027-01-29 (INFERRED from the weekday calendar). The look can be taken on the next weekday's run, or up to two publishing days later when a holiday falls in its last days (point 4).

## Can a 20-date look find a good forecast?

Checked on invented prices only, before registration: 138 looks of 20 dates for each row, hourly moves of 0.4%, both daily rates present. "Follows" is the share of the world move that the rate takes; "noise" is the rate's own daily scatter.

| The rate follows | Noise | The look passes |
|---|---|---|
| 100% | 0.2% | 88% |
| 90% | 0.5% | 72% |
| 90% | 1.0% | 43% |
| 60% | 1.0% | 14% |
| 0% | 1.0% | 0% |

So a pass is hard to get by luck, and a good forecast can still fail if IBJA's rate scatters by 1% or more around the world price.

## Backtest

Added after registration; it changed no number above. CI run 52381317450 at commit `9ea65356`, `reports/adr088/backtest.json`.

**IBJA's own rates: very thin.** 80 afternoon rates from 2026-08-28 to 2026-12-28. The fit needs 40 pairs and the range 20 more rates, which leaves **14 scored dates** (2026-12-07 to 2026-12-24). No morning rate is in it.

| | Mean error | Against no change | p | Inside the range (Wilson 95%) | Range width |
|---|---|---|---|---|---|
| fitted beta | 0.95% | 0.56 | under 0.001 | 99% (77% to 100%) | 5.5% |
| beta 1.0 | 1.04% | 0.61 | under 0.001 | 96% (72% to 99%) | 5.9% |
| beta 0.5 | 1.08% | 0.63 | under 0.001 | 98% (75% to 100%) | 6.9% |
| no change | 1.70% | 1 |  | 100% (78% to 100%) | 9.8% |

- Every version had a clearly smaller error than "no change".
- **None would have passed.** Their ranges held 96% to 99% of the rates, above the gate's 88%: they were too wide. A likely cause, not tested: the range learns from November, when the rate moved 2.7% a day on average, against 1.9% in December. If that continues, the look fails on coverage even if the forecast is good. That is the rule doing its job, and it is not loosened.

**World silver alone: about two years.** World silver in rupees at 11:30 UTC stands in for the rate, 527 scored dates from 2024-11-04 to 2026-12-28. It shows that the range holds what it says over calm and wild months. It cannot show how closely IBJA follows, because here the "rate" is the world price itself, so its errors are too kind.

| | Mean error | Against no change | p | Inside the range (Wilson 95%) | Range width |
|---|---|---|---|---|---|
| fitted beta | 1.14% | 0.55 | under 0.001 | 79% (76% to 83%) | 3.4% |
| beta 1.0 | 1.14% | 0.55 | under 0.001 | 79% (76% to 83%) | 3.4% |
| beta 0.5 | 1.48% | 0.71 | under 0.001 | 79% (76% to 82%) | 5.3% |
| no change | 2.08% | 1 |  | 79% (75% to 82%) | 6.7% |

Of 26 separate 20-date looks on this series, 22 would have passed.

## Consequences

- 20 dates can show a large gain only. If the gain is small, this test will miss it.
- The coverage gate is strict at n = 20: a range that truly holds 80% can still fall outside 72% to 88% by luck.
- Yahoo's bars can be revised after the issue time (ADR 083 measured up to 0.0007 for gold). The logged bar times make this checkable.

## Alternatives

- **Show it now with a warning.** Rejected by GG: no number until it passes.
- **Judge it on the backtest.** Rejected: about four months, with half used to fit and calibrate.
- **A separate test for morning and afternoon rates.** Rejected: it halves the data for each. Their errors are averaged within the date.

## Addendum 1 (2026-12-29): a second, tighter range

**Why.** In the backtest above the registered range held 96% to 99% of the rates. The rule allows at most 88%, so it could fail for being too wide although the forecast is good. GG asked on 2026-12-29 for a second candidate, registered before counting starts. **Nothing in the frozen rule changes**; its hash is the same. The second range is `ml/experiment_family_088b.RULE_B`, with its own hash.

**No forward data existed at registration** (checked 2026-12-29, 03:03 to 03:08 UTC; the rule was pushed at 03:08 as commit `3b258e11`): the `shadow-data` branch held no ADR 088 file, `shadow-088.yml` had never been on GitHub's list of workflows, and nothing of ADR 088 was on master. The first issue time that counts is 2026-12-31T00:00Z.

**The second range.** Around the same three forecasts: forecast x exp(±half), half = sqrt((1.006 x sigma)² x open hours to the rate + premium²).

- **1.006** is the world part: over 548 dates of world silver in rupees (2024-10-07 to 2026-12-28), a move of up to 1.006 x sigma x sqrt(hours) held 80% of the time.
- **premium** is IBJA's own part, how far its afternoon rate lands from the forecast's line in 80% of cases: 0.55% for the fitted version, 0.85% for beta 1.0, 1.25% for beta 0.5.
- Nothing in it is learned after the registration. ADR 088's range learns its width from the last 60 rates, so a wild month keeps it wide for long after.

**How thin the IBJA part is.** The premium comes from **72 pairs of afternoon rates in four months**, with no morning rate among them. The long history says nothing about IBJA.

**What it did on past days** (an exploration on 2026-12-29, IBJA part learned only from earlier days, fitted version):

| Dates | Range | Held (Wilson 95%) | Width |
|---|---|---|---|
| 34, 2026-11-02 to 12-24 | second | 77% (61% to 88%) | 3.9% |
| 14, 2026-12-07 to 12-24 | second | 94% (70% to 99%) | 4.2% |
| the same 14 | ADR 088's | 99% (77% to 100%) | 5.5% |

**So on ADR 088's 14 backtest dates the second range would have failed the coverage gate too.** It held too little in November (70%) and more than asked in December (84%). It was chosen because it is built from two measured parts, not because it fits those 14 dates.

**Its registered backtest.** Added after registration; it changed no number. CI run 52438588435 at commit `3b258e11`, `reports/adr088/backtest_second.json`. The premium was fitted on these same dates, so the IBJA rows are too kind.

| Rates | Dates | Version | Second range held (Wilson 95%) | Width | ADR 088's range held | Width |
|---|---|---|---|---|---|---|
| IBJA, all | 34 | fitted | 77% (60% to 88%) | 3.9% | not defined on 20 of them |  |
| IBJA, 12-07 to 12-24 | 14 | fitted | 93% (69% to 99%) | 4.2% | 99% (77% to 100%) | 5.5% |
| the same | 14 | beta 1.0 | 90% (65% to 98%) | 4.4% | 96% (72% to 99%) | 5.9% |
| the same | 14 | beta 0.5 | 95% (72% to 99%) | 4.8% | 98% (75% to 100%) | 6.9% |
| World silver | 527 | fitted | 83% (80% to 86%) | 3.6% | 79% (76% to 83%) | 3.4% |

- **On the 14 dates where both exist, neither range would have passed**: both held more than 88%. There is not yet one full 20-date look of IBJA's own rates to try.
- On world silver the second range is a little too wide, as it must be: it allows for IBJA's scatter, and that series has none.
- Of 26 separate 20-date looks on world silver, 22 would have promoted something: 18 ADR 088's range and 4 the second. ADR 088's rule alone also gave 22, so on that series the second range changes little.

**Corrections to this page** (2026-12-29, from an independent check, before counting starts; no rule changes):

- The silver text on the site is still "We make no forecast for silver." The line saying that one is being tested comes with the silver page's own later change, not with this one.
- **"They were too wide" is too strong for 14 dates.** Every one of those intervals still contains 80%. What fails is the gate's fixed limit of 88%.
- **The very small p values in the backtests mean little.** On 14 dates the test sees width differences that barely vary. Read the errors and the widths, not the p values.
- These figures come from explorations that left no report file, so nobody can recheck them from the repo: the table of 138 invented looks, the daily moves of 2.7% and 1.9%, the "What it did on past days" table, and 70% and 84% for November and December.
- 1.006 and 1.196 were measured on 548 dates. The registered backtest measured 1.0105 and 1.197 on 547. The registered values stay.
- The world-silver rows are too kind as well: 1.006 was fitted on nearly the same dates. In the 26 looks there, the second range stayed inside the coverage gate in 16 and ADR 088's in 26.
- The two hashes cover the rules, not the code that applies them. The code is held by its tests, among them a second, separately written calculation.
- Entries are worked out after the target date, from inputs dated at or before the issue time. It is a replay under a frozen rule, not a forecast published in advance. The first date has 6 of its 10 issue times.
- If the rate reader were down for longer than IBJA's page looks back, real rates it missed would count as holidays. The counts in the log would show it.

**What may go live.** One version with one range at most, at ADR 088's one look, on the same 20 dates:

- The interval-score test of either range must reach p at most 0.05 / 6 (three versions x two ranges). For ADR 088's own range this is stricter than its registered 0.05 / 3: the addendum can hold it back, never let it through. ADR 088's result is computed and published as registered either way.
- The second range must hold 72% to 88% with 80% inside the Wilson interval, be at most 1.10 times as wide as "no change", and beat its interval score. "No change" has two ranges here, ADR 088's and a narrower one built from world silver (1.196 x sigma x sqrt(hours since the last rate)); it must beat both.
- The version still needs ADR 088's point gate. Of several, the lowest error is taken; of its two ranges, the lower interval score.

SHA-256 of `RULE_B`: `b0fa06c9d007c668f8ecd788b1c8fd66e2d77cf0cf7f5469f994f7a908fc071e`.

SHA-256 of `RULE` (sorted-key compact JSON): `c4ad90c9d9e5b29765caede084711dd37fc018292c078c30f2cda5777f4861fc`.
