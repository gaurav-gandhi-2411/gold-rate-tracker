# ADR 090: when Tanishq's rate is old, move it by Malabar's change since then

**Status:** registered 2026-12-31 (GG's decision "SHOP PRICE: test"), before any day it counts exists. The rule is `ml/experiment_family_090.RULE`; its SHA-256 is at the foot of this page. It counts Tanishq readings from 2027-01-02T00:00Z.

Nothing a user sees changes with this ADR. #5415 (show Malabar's own rate) stays unmerged and off.

## Context

- The gold headline is Tanishq's listed rate, read from the laptop. When the laptop is off, the page shows an estimate from IBJA's rate instead (`ml/calibration.py`).
- GitHub can read Malabar's listed rate without the laptop: at least once on each of 165 days.
- On stored days Malabar's own rate was no closer to Tanishq's than our estimate (run 52827361032). One variant did better: **Tanishq's last rate plus Malabar's change since then.**

**That variant was found after the fact.** It was added when the first results had been seen, so its past figures are a lead, not evidence. No day before 2027-01-02 can count for it. For the record, average miss in Rs per gram on 133 to 135 stored days before 2026-12-21:

| Tanishq's rate is older than | Last rate + Malabar's change | Our estimate | Gain (95% interval) |
|---|---|---|---|
| 12 h | 43.4 | 59.8 | 16.4 (-1.3 to 33.6) |
| 24 h | 40.1 | 60.1 | 20.0 (5.0 to 36.2) |
| 48 h | 47.4 | 60.3 | 12.9 (-3.4 to 29.1) |
| 72 h | 45.3 | 60.8 | 15.4 (-0.3 to 31.1) |

## Decision

1. **The two forecasts.** For a Tanishq reading at time t, using only what was known just before t:
   - **Candidate:** the last Tanishq rate + (Malabar's rate now - Malabar's rate when that Tanishq rate was read). A Malabar rate may be at most 24 hours old at either moment.
   - **Comparator:** the estimate the page shows today, refitted on what was known then.
2. **Simulated staleness, registered here in advance.** Real gaps are rare, so every forward reading is also predicted as if the laptop had been off: the readings of the last 12, 24, 48 and 72 hours are hidden and the newest reading is predicted. A reading counts only if both forecasts exist at all four ages.
3. **Real stale episodes.** A reading that comes at least 12 hours after the one before it is predicted with nothing hidden. These also lie inside the simulated days, so they are a check and not a second test. Each needs only its own two forecasts and counts once in the average. Most real gaps are nights: 12 to 29 hours.
4. **The test.** The unit is one Indian calendar day. For each day: the average, over the four ages, of the estimate's miss minus the candidate's. One-sided Diebold-Mariano test with the Harvey-Leybourne-Newbold correction, h = 4 days because 72 hidden hours overlap across days, at 5%. The rule writes the formula out. Its variance gives lags 1 to 3 equal weight: in a simulation of 120 days whose errors overlap over three or four days, it passed a worthless candidate 5.4% to 5.5% of the time, against 6.9% to 8.0% for the project's usual declining weights.
5. **One look**, on the first day with **120 counted days and 20 real stale episodes**. Days are counted by the readings' dates, and later readings are left out. If that is not reached by 2027-07-31, whatever the cause, the result is "inconclusive" and is handled as a fail.
6. **A pass needs all three:**
   - the test's p is below 0.05;
   - at none of the four ages is the candidate's average miss above the estimate's;
   - over the real episodes its average miss is at most 1.10 times the estimate's.
7. **On a pass** it becomes the labelled estimate shown when Tanishq's rate is at least 12 hours old, with its measured average miss and the age of the last real rate. GG approved this in advance on 2026-12-31. A verifier checks the page change first. Without a usable Malabar rate, or below 12 hours, today's estimate stays.
8. **On a fail** nothing changes. It is final until a new registration on later days.
9. **Demotion, from the first live day.** The daily scoring goes on. When the candidate's average miss over the last 30 counted days, all four ages together, is above the estimate's, the page goes back to today's estimate and stays there.
10. **With ADR 086.** That test may replace the page's estimate first, by 2027-04-30 at the latest. If it has, the candidate is shown only if it also beats the estimate then shown, on this look's days. ADR 086's frozen code recomputes that estimate with the same readings hidden; if that cannot be done, the candidate is not shown.
11. **The record** is encrypted, stays on the `shadow-data` branch, and the log shows counts only. An entry is written at least 48 hours after its reading, once a later Malabar rate and a later IBJA rate are stored, so that nothing it should have used can still arrive; after 5 days without them it is written anyway. It uses only inputs dated before the reading and never changes. Nobody reads or scores it before the look.

## How long, and how likely is a pass?

INFERRED from past days, not promises:

- 134 of the last 150 days had a Tanishq reading. 120 counted days are then reached in about the middle of May 2027.
- 43 gaps of 12 hours or more came in those 150 days, 13 of them in the last 60. So 20 episodes are likely before the 120 days are.
- From the 24-hour interval above, a true gain of Rs 20 would pass the test about three times in four, Rs 16 about 60% of the time, and Rs 10 about one time in three. A lead found after the fact usually shrinks, so a fail is quite possible. Fewer days would have made a real gain easier to miss.

## Consequences

- **On a pass, Malabar's rate could be worked out** from the page: the estimate minus Tanishq's last public rate is Malabar's change. Malabar's terms could not be read ("Maintenance page" on 2026-12-30, "404" on 2026-12-31), and none found is not permission. The takedown switch in `config/retailers.json` covers the estimate too.
- The forward days are a replay under a frozen rule, not forecasts published in advance.
- Changing `fit_calibration` would change the comparator. Its three parameters are in the rule, and a test compares them, the publish times and the fitted line on fixed invented rates.
- The comparator is slightly better informed than the page: it is refitted for every reading, and it knows IBJA's rate from its publish time. Both favour today's estimate, not the candidate.

## Alternatives

- **Judge it on the 135 past days.** Rejected: they suggested it.
- **Real stale episodes only.** Rejected: at 13 in 60 days, 120 of them would take a year and a half.
- **A separate test for each age.** Rejected: four chances to pass need a stricter level each, and the page needs one answer.
- **Look earlier as well.** Rejected: at 60 days even a gain of Rs 16 would be found less than half the time, and each extra look needs a stricter level.

SHA-256 of `RULE` (sorted-key compact JSON): `6fe43fe6f22d464cf21f9b26b19263f6065c34058bc132a3eaf9fb4ddc4f56c0`.
