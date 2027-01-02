# Ranges, and three changes most likely to help visitors (2027-01-02)

Asked by GG on 2027-01-02 (items 10 and 11). Report only: no rule, record, range or threshold changed, no test was started, and no shadow record was read. GG decides.

## 1. How often the range held the official rate (item 10)

Script `scripts/analysis_range_coverage.py`, run 53286028054 on code `a7a9f947`, report `reports/range_coverage/report_53286028054.json`. Live records only. n is the number of distinct target rates; the script counts one row per target rate and stops if its days and hits differ from the page's own "How accurate is it?" section (they agree). Target: the official rate inside the 80% range on 80% of days. Intervals are 95% Wilson. Rs per gram of 22K.

| Window | Live days (n) | Inside | Share | 95% interval | 80% inside the interval? | Average width | Width as share of the rate |
|---|---|---|---|---|---|---|---|
| After the US close (evening) | 49 (10-07 to 12-31) | 40 | 81.6% | 68.6% to 90.0% | yes | Rs 367.5 | 3.06% |
| After the morning rate | 10 (12-17 to 12-31) | 9 | 90.0% | 59.6% to 98.2% | yes | Rs 141.6 | 1.24% |
| After the afternoon rate | 10 (12-16 to 12-31) | 10 | 100% | 72.3% to 100% | yes | Rs 416.3 | 3.65% |

**No window is outside its interval** (VERIFIED). Three intervals, no correction: a description, not a test. With 10 days a daytime interval is about 35 points wide, so it cannot yet tell a range that is right from one that is too wide. The afternoon range is the widest of the three and held every time (INFERRED reading: it may be wider than it needs to be; 10 days cannot show it).

## 2. Three changes most likely to improve what visitors see (item 11)

Evidence: this page, `docs/analysis/DAYTIME_FIRST_LAST_2027-01.md` (item 9, `reports/daytime_first_last/report.json`), `docs/analysis/P3_LIVE_DIAGNOSIS_2027-01.md` (runs 53144896588 and 53145548667) and ADR 082 Interpretation 6 (pull request #5513, run 53260812759). Every power figure below is INFERRED arithmetic from those numbers (normal approximation, two-sided 5%, 80% power unless stated), not a simulation.

### A. The evening forecast: use only the world move after the official rate

- **Evidence.** P3 follows the whole day's world move, including the part that is already in the last official rate. Over days 1-28 the two parts pointed the same way on 19 of 28 days and P3 was 11.4% better than "no change"; on the 12 later days that could be checked they did on 5, and over days 29-55 P3 was 13.8% worse (change Rs -31.4 a day, -58.8 to -4.0, p 0.026). P4 is built from the later part only.
- **Fair forward test.** Already registered, nothing to start: ADR 082 Interpretation 6, after the US close only, looks at 60, 100 and 150 days (earliest 2027-03-12, 2027-05-07, 2027-07-16), worst false-pass rate 4.99%. Chance of a pass by day 150: 88.5% if P4 is as good as its backtest, 35.0% if half as good (VERIFIED, run 53260812759). The backtest effect comes from the days P4 was designed on, so the first figure is optimistic.
- **Cost.** No money. Time: a decision between March and July 2027.

### B. The morning figure: describe the forecast a visitor actually saw

- **Evidence.** After the morning rate, the first forecast shown missed by Rs 35.8 on average, the last one by Rs 25.2 and "no change" by Rs 36.2 (10 days). First against no change: +0.4 (-4.5 to +5.3). Last against first: +10.5 (+2.0 to +19.1, p 0.021; Holm-corrected over the six comparisons, the smallest p is 0.13). The page's morning figure (25 against 36) is the last forecast's. A visitor who came early saw one that was, in effect, "no change".
- **The change.** Score and show the daytime figure on what was on the page when visitors came (for example, every version weighted by how long it was shown), in both languages. This changes a number on the page, not a forecast.
- **Fair forward test.** None is needed to make the figure honest. To confirm the first-to-last gap forward: the paired day-to-day spread is about Rs 12, so a gap of Rs 10.5 needs about 11 days and half of it about 41 days. The "only if shown" daytime entries that start on 2027-01-06 (ADR 091) already record what is needed.
- **Cost.** No money. One small code change with a verifier and screenshots. The morning figure would likely rise towards Rs 36 (INFERRED from the first-shown average).

### C. Evenings before a weekend or holiday: consider "no change"

- **Evidence.** In the P3 diagnosis, evenings with a weekend or holiday before the next rate lost in both halves: Rs -17.8 a day (n 7) and Rs -38.7 (n 6), about Rs -27 over 13 evenings. **Found after the fact** among eight ways of slicing 55 days, so past days cannot count, and it may be chance.
- **Fair forward test.** Registered before any forward evening is scored: on weekend and holiday evenings only, P3 against "no change", one-sided, with the rule frozen by a hash. With a day-to-day spread of about Rs 60 (from the first 28 live days), an effect of Rs 27 needs about 30 such evenings, about 6 months; half of it needs about 117, about 2 years.
- **Cost.** No money: a counts-only shadow line on the existing evening run. Time: at least six months before anything can be said.

### Not chosen

- **Narrower ranges.** All three windows are consistent with 80% (section 1). The narrowing-range card has its own registered look (ADR 082 band look, about 2027-01-06).
- **A bolder P3.** The diagnosis found P3 pointing the wrong way in the later days, not too timid: slope -1.13 (-2.35 to +0.35). A bolder P3 would have lost more.
