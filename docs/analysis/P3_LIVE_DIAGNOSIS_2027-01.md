# Where P3's live edge went (2027-01-01)

Asked by GG on 2027-01-01: P3, the evening forecast, was 13% better than "no change" after 28 live days and is level with it after 55. Why? Report only. No live model, rule or threshold changed, and no reserved shadow record was opened.

| Source | What |
|---|---|
| Run 53144896588, code `8d539ab1` | the plan, written and committed before the script first ran; `reports/p3_live_diagnosis/report_53144896588.json` |
| Run 53145548667, code `c8e1b3b5` | the same, plus follow-up checks added after reading the first run; `reports/p3_live_diagnosis/report_53145548667.json` |
| `reports/p3_live_diagnosis/issue_times.json` | when each evening forecast went public, from the history of `data/forecast.json` |
| `reports/p3_live_diagnosis/settlement_gap.json` | the stored daily gold price against hourly prices (public market data) |

Every figure is VERIFIED from these files unless marked INFERRED. Misses are Rs/g of 22K against the official PM rate. "Gain" is the no-change miss minus P3's miss: above 0, P3 is better. Intervals are 95%.

## Answer

1. **The edge did not fade. It reversed.** Days 1-28: P3 11.4% better. Days 29-55: 13.8% worse.
2. **The change is Rs -31 a day, interval -59 to -4** (p = 0.026). A test that allows for having picked the split afterwards gives p = 0.027. A swing this large appears in 1-2% of simulated records of a model that never changed, so luck alone is possible but unlikely.
3. **It went in the days with a large forecast, because the forecast pointed the wrong way.** That is not under-reaction. Direction was right on 21 of 28 days, then on 12 of 27.
4. **Late issue and the premium did not cause it.**
5. **The likely mechanism (INFERRED):** P3 follows the whole day's world move, including the part that is already in the last official rate. In the first 28 days both parts of the day mostly pointed the same way, which flattered P3. Afterwards they did not.

## The two halves

| | Days 1-28 (10-07 to 11-20) | Days 29-55 (11-23 to 12-31) | All 55 |
|---|---|---|---|
| P3's miss | 128.7 | 122.4 | 125.6 |
| No-change miss | 145.2 | 107.5 | 126.7 |
| Difference | -11.4% | +13.8% | -0.9% |
| Gain a day | +16.5 [-6.6, +39.6] | -14.9 [-30.7, +0.9] | +1.1 [-13.6, +15.7] |
| P3 better on | 19 of 28 days | 8 of 27 | 27 of 55 |
| Direction right | 21 of 28 | 12 of 27 | 33 of 55 |

Neither half is clearly different from 0 by itself. The difference between them is: -31.4 [-58.8, -4.0]; a block bootstrap gives [-51.9, -10.3].

**About the "13% at 28 days".** The scorecard of 2026-11-29 said 121.7 against 140.5 (-13.4%). The record has changed since: missing official rates were filled in around 11-29, and evenings were added as live days. My best reconstruction of that day's 28 gives -13.1%, but at a different level (131.8 against 151.7), so the exact set of days is not recovered.

## Where it went

These slices are exploratory: eight ways of cutting 55 days, no correction for that, and small groups. Read them as directions, not as findings.

| Slice | Gain, days 1-28 | Gain, days 29-55 | Reading |
|---|---|---|---|
| **Large forecasts** (top third) | +37.0 (n 9) | -35.7 (n 9) | about three quarters of the change (INFERRED arithmetic) |
| Middle forecasts | +4.5 (n 10) | -2.0 (n 8) | little |
| Small forecasts | +9.3 (n 9) | -6.5 (n 10) | little |
| Calmer half of days | +15.2 (n 22) | +7.6 (n 6) | still a gain |
| **Wilder half of days** | +21.2 (n 6) | -21.3 (n 21) | where the loss sits; 21 of the 27 later days were wild |
| Large moves afterwards | +36.6 (n 10) | -17.3 (n 8) | reversed too |
| Small moves afterwards | -3.6 (n 8) | -12.9 (n 11) | P3 loses when little happens |
| Monday | -7.1 (n 5) | -17.8 (n 6) | |
| Tuesday | +13.7 (n 4) | -4.3 (n 5) | |
| Wednesday | +44.3 (n 6) | -9.2 (n 6) | |
| Thursday | +43.1 (n 7) | -16.9 (n 6) | |
| Friday | -20.9 (n 6) | -29.3 (n 4) | bad in both halves |
| Next rate the next day | +27.9 (n 21) | -8.1 (n 21) | |
| Weekend or holiday between | -17.8 (n 7) | -38.7 (n 6) | bad in both halves |

Every weekday got worse, so it is not a weekday effect. A changed mix of days explains little: -6.5 of the -31.4 for volatility, about 0 for the size of the forecast and about +1 for weekdays. The rest is the same kinds of day turning out worse.

The five best days are all in the first half and four of the five worst in the second. The middle day of all 55 is a loss of Rs 1.5.

## The four suspects

### Under-reaction in large moves: no

The slope of the real move on P3's forecast is 1 when the forecast is the right size and above 1 when it is too timid.

| | Slope |
|---|---|
| Days 1-28 | 1.01 [0.36, 1.81] |
| Days 29-55 | **-1.13 [-2.35, +0.35]** |
| Large forecasts, days 29-55 (n 9) | **-1.26 [-2.05, -0.13]** |
| Past days, before P3 went live (n 155) | 1.60 [0.95, 2.21] |

On past days P3 was too timid. In the first live days it was the right size. In the later ones it pointed the wrong way, and a bolder P3 would have lost more.

### Late issue before the Worker: no

- **It cannot move this score.** The record recomputes each forecast from the day's closing prices, so the time of publication does not enter it.
- **The timing is the opposite of what that would need.** Before the Worker the forecast went out 0.2 to 8 hours after 22:15Z. From 12-07 on it is always out within 0.9 hours. P3 was ahead while it was late, and has been behind since it became punctual (-7.7 [-25.9, +10.6], n 18).
- **The fall came first.** The nine later days before the Worker lost Rs 29 a day (interval -66 to +7).

### A changed premium: no

The official rate's move was split into the world move between the two rates and the premium (49 days with both world prices).

| Part of the change between the halves | Rs a day |
|---|---|
| Premium | +1.3 [-6.2, +8.8] |
| World price | **-32.6 [-61.2, -4.1]** |

The premium did move more in the second half (31 against 18 basis points a day), without hurting P3 more than it hurt "no change".

### Chance: part of it

55-day records drawn from P3's 155 past days, where it was 6.6% better:

| Question | If the past edge is real | If P3 has no edge |
|---|---|---|
| Level or worse after 55 days | 13% | 58% |
| As good as the first 28 days | 22% | 4% |
| A swing between the halves as large as this | 1% | 1% |

- Being level after 55 days is **not** proof that the edge is gone: 1 in 8 such records look like this. Live and past gain do not differ clearly (-6.3 [-22.5, +9.9]).
- The swing is what is rare. The past days may hold calmer stretches than this winter, which would make it look rarer than it is (INFERRED).

## What P3 follows (follow-up)

P3's input is the world move from one day's close to the next. Part of that comes before the official PM rate and is already in it. Only the part after the rate is still to come through. This was checked only on evenings before P4's test began, because P4 is built from the second part.

| | Past days (n 141) | Days 1-28 (n 28) | Days 29 on, to 12-11 (n 12) |
|---|---|---|---|
| The two parts point the same way | 69 (49%) | **19 (68%)** | 5 (42%) |
| P3 points with the part still to come | 98 (70%) | **23 (82%)** | 5 (42%) |

The first 28 days were a friendly stretch for this design. Twelve days is a small sample, so this is the best explanation, not a proven one. On most days of the first half the main part of the miss was the world price moving after the forecast (18 of 28), which no evening forecast can know.

## Two faults in the record (nothing was changed)

**1. The record does not score what visitors saw.** P3 reads Yahoo's daily gold price. By 22:15Z that is still the latest price; later it becomes the 13:30 New York settlement (ADR 058), almost four hours older. The record uses the settlement.

| 49 published evenings | Miss | Against no change (114.7) |
|---|---|---|
| The record | 112.2 | -2.1% |
| The last forecast shown that night | 110.7 | -3.5% |
| **The first forecast shown** | **103.4** | **-9.8%**, gain +11.3 [-3.5, +26.1] |

- The first forecast beats the recorded one by Rs 8.9 a day [3.4, 14.3]. Five times it pointed the other way.
- The gap between the first and the last forecast follows gold's move after the settlement (correlation 0.76, 45 evenings).
- The reversal is there too: the first forecast was 19.8% better in the first half and 4.6% worse in the second.
- So the accuracy section is somewhat harsh on the evening forecast, and the night's later runs replace a better forecast with a worse one.

**2. Six evenings count as live although no evening forecast was published:** 10-29, 11-11, 11-12, 11-20, 11-23 and 12-02. `data/unpublished_decision_days.json` lists 11-11 and 11-12, but their stored flags still say live; #3813 was meant to prevent that. The other four are not in the file. Without the six, P3 is 2.1% better instead of 0.9%, and the change between the halves is -33.7 [-58.9, -8.4]. The conclusion does not move.

## What this means for P4

No P4 record was read, and nothing here scores P4's input on P4's evenings.

- **Encouraging (INFERRED):** P4 uses only the move after the last official rate, up to the moment of issue. It carries neither the part already priced nor the old settlement price, which are the two weaknesses found here.
- **It cannot fix the largest part of the miss,** the world price moving after the forecast.
- **A pass after the US close is unlikely even if P4 is as good as in its backtest: about 23%.** That test found an advantage of Rs 14.9 on 110 days (p = 0.016). The look has 20 days. If the other window fails, the bar is stricter and the chance is 14%. This assumes independent days and the backtest's size of effect.
- **A fail would therefore say little about P4,** and by the frozen rule it is final.
- **A pass needs care too.** P4 is compared with P3's record, which is weaker than what visitors see.
- Nothing here bears on P4 after the morning rate, where it meets the hourly model.

## Is the demotion monitor behaving as designed? Yes

Replayed after every live day with its own frozen code (hash unchanged), on the record as it stands: no rule ever tripped.

| Check | Now | Acts when |
|---|---|---|
| Live-only error (ADR 075) | P3 better by 1.1; bound -32.1 | the bound is above 0 |
| Last 40 days' error (ADR 068) | P3 143.4, no change 140.2, p = 0.38 | p below 0.05 on three days in a row |
| Last 40 days' direction | 21 of 40, p = 0.43 | p below 0.05 |
| Last 60 days' range | 47 of 60 | p below 0.05 |
| Live range alert | 42 of 55, e-value 0.4; highest ever 11.3 | 150 |

- **A model that is level should not be demoted,** so its silence is right.
- **The live-only check is slow here by design.** It averages from the first live day, so the good start hides a later loss. If days like 29-55 went on, it would not act within 120 more days.
- **The 40-day check covers that.** In the same case it would demote P3 within 20 more live days in 73% of simulated paths, and within 60 in 96%. P3 may therefore switch itself off in January or February. That would be the rule working, not a fault.

## Correction to December

`ADR081_RESULTS_2026-12.md` reports a slope of 1.21 "for P3". The script read the shadow ensemble's record (`load_oos()` without a path), not P3's. So did the premium split's live folds and the "current range" in that document. On P3's own past days the slope is 1.60 [0.95, 2.21], so "too timid on past days" stands. The figures of Q1 and Q2 do not use that record. The frozen looks (ADR 082, W2) read P3's own record and are not affected.

## Limits

- 55 days and one winter. The question was asked because of the result, so the p-values are on the kind side even with the split-point test.
- P3's record was refilled after the fact, as described above.
- The world price is a US future in rupees. It is not what Indian refiners paid.
