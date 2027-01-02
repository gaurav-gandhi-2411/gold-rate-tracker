# ADR 074: pre-registration of three shadow-only fixes for P3's known weaknesses

**Status:** Proposed 2026-10-09 (GG brief 4e). Pre-registration only: no model code is added by this
file. Each model below is implemented in its own PR; **forward days count from the merge of that PR**,
and nothing here is a result. Research and shadow only; a model reaches the live forecast only through
ADR 072 (a new amendment adds it to the challenger pool, with its own family size), never from this
document.

## Context (what is known, disclosed, from ADR 071 and ADR 072 and `docs/MODEL_AUDIT_2026-10.md`)

Retrospective, descriptive, not a test, and read before these definitions were written, so any
retrospective comparison of the three models is biased in their favour and never counts:
- P3's realised return is 1.64 times its forecast return (calibration slope; 95% block-bootstrap
  interval [0.98, 2.28]): the point forecast is too small. The conformal range is built from realised
  errors scaled by volatility, so it already widens; coverage of the stated 80% range has to be read on
  forward days before the range is called wrong.
- Monday is the only weekday where P3 is worse than repeating the last rate (+7.8%, n 29). ADR 071's
  `p3_monday` (already frozen and being scored) fits Monday's own slope.

## The three models (frozen)

All three forecast the next IBJA fix on decision day D with the same inputs, clocks and leak guard as
P3 (ADR 069, ADR 073); `y` is the next fix's log return, `ret` P3's forecast, `vol` the volatility
used for the conformal scale.

| Id | Definition |
|---|---|
| **W1 `p3_scaled`** | `ret_W1 = m x ret`, with `m = clip(beta, 1.0, 2.0)` and `beta` the least-squares slope through the origin of `y` on `ret` over the most recent 60 resolved out-of-sample folds with `d1 <= d0` (fewer than 30 such folds: `m = 1`). Its range comes from its own folds with the live conformal code. |
| **W2 `p3_bandbucket`** | The point forecast is P3's. The conformal 80% quantile of `abs(error) / (vol x pm0)` is computed separately for folds whose forecast size `abs(ret) / vol` is above, and at or below, its median over the most recent 60 folds; a bucket with fewer than 15 folds in the conformal window uses the pooled quantile. The range widens only where the model forecasts large moves. |
| **W3 `p3_monday_split`** | Monday decisions only; every other weekday is P3. Monday's world move is split at the Sunday open into the part before it and the part after, each with its own slope fitted on resolved Mondays (at least 15, else P3). **Step 0 (feasibility, by 2026-10-23):** it needs world prices with trustworthy known-at times across the weekend boundary. If the hourly record cannot supply them, W3 is not built and that is reported here. |

## Scoring and what counts (frozen)

- **Data:** forward folds only (`retro` not true), logged every check-price run in a new file per
  model, encrypted like the other raw-IBJA-derived records (ADR 060 registry) before any file is
  committed.
- **W1:** compared with P3 under the ADR 072 rule (sequential bound on the 5%-better error difference,
  decision-day horizon, coverage and direction gates). Reported only until an amendment of ADR 072
  adds it to the challenger pool.
- **W2:** judged on the range, not the point: coverage of the nominal 80% with an exact 95% Wilson
  interval (adequate if the interval contains 0.80), and mean range width no more than 10% wider than
  P3's on the same days; at least 40 forward decision days before any statement, and the same days
  split by the two buckets are reported separately.
- **W3:** its Monday stratum (n from 2026-10-12) against P3 and against `p3_monday` on the same days,
  at least 15 forward Mondays (about 4 months) before any statement.
- **Multiplicity:** three further models are not free looks. Any promotion path goes through an
  ADR 072 amendment that raises the family size; the 0.05 error rate and the 5% minimum gain do not
  move.

## Frozen specification hash

SHA-256 of the canonical JSON of the specification below (checked by `tests/test_adr074.py`):

```json
{"w1":{"m_clip":[1.0,2.0],"min_folds":30,"window":60},"w2":{"bucket_split":"median_abs_ret_over_vol_60","min_bucket_folds":15},"w3":{"feasibility_by":"2026-10-23","min_mondays":15,"split":"sunday_open"},"coverage_nominal":0.8,"width_cap":1.1,"min_forward_days_w2":40}
```

`sha256 = f6a3fe6c50cc17997e2844441e49737bd3be0f32cd990ddde44b2daf77801cb0`

## Consequences

- None of this changes a number users see today.
- The rule that keeps these honest is the one that applies to every challenger: forward days, a
  recorded hash, a status line in `docs/MODEL_STATUS.md`, and a verdict only after the stated days.
- Honest limits: W1 may only re-scale a slope that ADR 071's `p3_roll60` already tests from another
  angle; W2 cannot improve the point forecast; W3 may be impossible with the data on hand.

## Results

None yet. Forward n at registration: 0 for all three.

**W3 Step 0 (feasibility), checked 2026-10-28, five days after its 2026-10-23 date: W3 is not built.**
The step was late because no session ran between 2026-10-23 and 2026-10-28 (`docs/HANDOVER_2026-10-27.md`).
The hourly record cannot supply world prices with trustworthy known-at times across the weekend boundary:

- The only hourly world prices are `data/macro_intraday.parquet` (1-hour GC=F and INR=X closes, `ml/macro.py`
  `update_intraday_cache`).
  - Every check-price run re-downloads the last 60 days from Yahoo and **overwrites** the file. It is
    gitignored and never persisted (VERIFIED: `.gitignore` line 18; the function writes the whole frame).
  - No bar carries the time it was fetched, so a bar's known-at time is only assumed (bar end), and a later
    revision by Yahoo replaces the earlier value without a trace.
  - The Sunday-open split needs exactly the bars nearest the weekend gap to be known at a stated time. That
    is the precondition this step names, and the record does not meet it.
- **Too short (INFERRED, arithmetic):** 60 days of bars hold about 8 Mondays. The split's two slopes need at least
  15 resolved Mondays, so even with trustworthy times W3 would sit on its P3 fallback for months.
- **What would make it feasible:** an append-only hourly record with a fetched-at time per bar, kept for at least
  15 weeks. That is a data change outside this ADR. If it is ever built, W3 needs a new pre-registration with
  forward Mondays counted from then.

W1 is not built yet (no PR). Its forward days still count from its own merge.

**W2 built 2026-10-28 (`ml/nextfix_w2.py`), shadow only.**
- The record is `data/nextfix_w2_bandbucket_oos.json`, encrypted (ADR 060 registry).
- **Forward days start the day after the first check-price run of the merged code.** The record writes that date into
  itself as `forward_from` on its first run, so no day before the merge can count.
- Only days on which P3's own fold is live (`retro` false) are recorded. Each fold holds both quantiles on the same day.
- The point forecast is P3's. The live range is not read or changed, and a failure in W2 leaves P3's run as it was.
- The run log shows the fold count only. Coverage and width are read only after 40 forward days, as frozen above.
- **Context at build time (descriptive, not a W2 result):** P3's live range held the rate on 10 of 13 days, 0.769.
  The 95% Wilson interval is [0.50, 0.92], which contains 0.80 (`data/forecast.json` at a904868b,
  2026-10-28). Nothing yet says the live range is too narrow.

**W2 read and closed 2027-01-01 (GG): passed its rule, not better than the live range on the same days.**

The one read was taken at 16:42 UTC by `w2-read.yml`, run 53167686847, exactly as frozen: 40 forward days.

| | W2 | The live range, same days |
|---|---|---|
| Held the rate, all 40 days | 30 (75%), 95% Wilson interval 59.8% to 85.8% | 31 (77.5%) |
| Average width | 1.04 times the live range (limit 1.10) | 1 |
| Held it, days with a large forecast move (19) | 73.7% | not split in this read |
| Held it, the other days (21) | 76.2% | not split in this read |
| Held the rate, the 35 days whose evening forecast was published | 28 (80%), interval 64.1% to 90.0% | 29 (82.9%) |

- **The rule was met:** the interval contains 80% and the width is within 10%. That made W2 eligible, not chosen.
- **It is not adopted.** W2 was built to hold more often where the model forecasts a large move. It is wider and held the rate one day less. One day in 40 is no difference in itself; there is simply nothing in its favour.
- The second comparison is a description, not a second read. It comes from run 53168409699, after the read, because five of the 40 evenings turned out to have no published forecast.
- Nothing live changed. The background record is still written by each price run; nothing reads it any more. Trying W2 again would need a new registration and new forward days.
