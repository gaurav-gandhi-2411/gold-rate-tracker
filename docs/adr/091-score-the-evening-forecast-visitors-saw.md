# ADR 091: score the evening forecast that visitors saw

**Status:** Accepted 2027-01-01 (GG's decision 2 on the P3 diagnosis). In force for decision days from **2027-01-04** (a Monday). If this code first runs after 22:15 UTC that day, the first counted day is the next evening not yet begun. The day is written into the record once and does not move.

> From a stated date forward, the live record scores the forecast visitors actually saw (the first published forecast of the window), not a re-computation on an earlier gold price. Keep the old series alongside, labelled, for continuity. The accuracy section and the demotion monitor read the published series from that date. Document the change in an ADR note; no retroactive rewriting beyond item 1.

## Context

P3's record is built when the official rate arrives. It computes the forecast again from that day's gold price, which Yahoo has by then replaced with the 13:30 New York settlement (ADR 058). The page's forecast is made after 22:15 UTC from a later price. So the record scored a forecast nobody saw.

On the 49 evenings to 2026-12-31 with a published forecast (run 53145548667, `docs/analysis/P3_LIVE_DIAGNOSIS_2027-01.md`):

| | Average miss, Rs per gram |
|---|---|
| No change | 114.7 |
| The re-computed series | 112.2 |
| The first forecast shown | 103.4 |

## Decision

1. **What is stored.** The first P3 forecast of each evening: the official rate it starts from, the forecast, the range and the chance of a rise. Later forecasts of the same evening do not replace it. It goes in the `published` block of `data/nextfix_p3_oos.json`, encrypted like the rest of that file.
2. **It is stored only if it was shown.** The run first proposes the forecast. It becomes an entry when `data/forecast.json`, the page's file, carries the same forecast; otherwise it is dropped. Both files are in one commit, so if that commit never reaches master, neither does the entry.
3. **Not shown = not live.** An evening from the start date without an entry is not a live day. The run log names it. A day listed in `data/unpublished_decision_days.json` is not live either, even if an entry exists.
4. **Who reads it, from the start date:** the live-only check (ADR 075), the three demotion windows (ADR 068), "How accurate is it?", and the past-days chart. Evenings before that keep the re-computed figures, so for a while both kinds are in one average.
5. **The range** is judged on the one that was shown, not on one worked out later. The miss is the shown forecast against the official rate that followed. If the official rate it started from is corrected afterwards, the direction is judged from the corrected rate.
6. **The old series stays.** The re-computed forecasts are still made and stored every day, unchanged. They appear as `recomputed_series` beside the accuracy figures in `data/forecast.json` and in the scorecard's P3 row, both labelled.
7. **Who does not read it:** the forecast and its range, the promotion rule (ADR 072), W2 (ADR 074) and the looks of ADR 082. Each compares two models on the same inputs, and their rules are frozen.
8. **No rule changes.** ADR 075's rule keeps its hash, and ADR 068 its windows and limits.
9. **If the block cannot be read,** the monitor cannot check the model. The page then shows the official rate itself, as it does for any monitor failure, and the alert goes out.

## Consequences

- The monitors judge the thing they protect. On the 49 evenings the shown forecast did better, so the same rules are a little less likely to switch it off. If it does worse, they are more likely to.
- ADR 075's allowance for chance was set on the re-computed series. The shown one has not been simulated.
- The two daytime forecasts are not affected by points 1 to 9. Their record scores the **last** forecast of the window, not the first. See the addition below.
- If P4 takes over the evening (ADR 082), its own record scores it, and P3 then has no live evenings.
- If the whole file is ever lost and rebuilt, the block starts again from that day and the evenings before it fall back to the re-computed figures. The encrypted history in git is the way back.
- The stored live flag of the re-computed series still follows `data/unpublished_decision_days.json`, which a person fills in.

## Alternatives

- **The last forecast of the evening.** Rejected by GG's wording. It missed by 110.7 on the same evenings.
- **Rewrite the past** from the commits of `data/forecast.json`. Rejected by GG: no retroactive rewriting.
- **A separate file.** Rejected: one more encrypted file to register and sync, which could reach master without the other.

## Addition: the two daytime records (GG's decision of 2027-01-01, for forecasts whose official rate is dated 2027-01-06 or later)

> Apply the ADR 091 mechanism (propose, confirm once the page's file carries the same forecast, drop otherwise) to the after-morning and after-afternoon records, forward only from a stated date, old series kept and labelled.

The hourly model's record (ADR 083) also saved a forecast before the page's file was written. If a later step failed, it kept one that nobody saw.

1. **Each daytime forecast is saved as waiting.** It counts when `data/forecast.json` carries the same forecast: the same window, official rate day and value. Otherwise it is marked as not shown. That is settled right after the page's file is written, or at the next run. While the file cannot be read, the forecast stays waiting and does not count. If a run dies between writing the page and confirming, and the next run replaces the page without reaching the record, a forecast that was shown is dropped: one day lost, never one added.
2. **A forecast that was not shown does not count** for the demotion checks of its window or for "How accurate is it?". The run log names its day once.
3. **Which forecast is scored does not change:** still the last one of the window, now the last one shown. This differs from the evening, where the first one shown is scored. GG's decision names only the confirmation step, and moving to the first one would change what the demotion rules measure.
4. **The old series stays.** Every saved forecast remains in the record. When the two series differ and the window has 10 days, `data/forecast.json` carries the old one as `saved_daytime_series`, labelled, next to the accuracy figures (so only while that section is on).
5. **Forward only.** Forecasts made from an official rate dated before 2027-01-06 are not marked and count as before.
6. **No look or shadow reads this record.** Searched on all branches on 2027-01-01: only the hourly model's own monitor, the accuracy section, the daily summary's counts, and the live path of P4 (ADR 082), which is off. The looks read the shadow records. P4's live forecasts would share the file and are not marked here, because P4's protections are frozen; if P4 ever goes live, it needs the same step.
