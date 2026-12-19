# ADR 085: issue times near the fix - a forward measurement of error and range width by minutes to the fix

**Status:** Accepted 2026-12-19 (GG brief of 2026-12-20, item A4: "register (new ADR, frozen before scoring) extra
shadow issue slots in the last 3 h before each fix ... using the finest free bars available at that time ... Measure
error and range width by minutes-to-fix"). Pre-registration. The rule is `ml/experiment_family_085.RULE`; its SHA-256
is below and is checked by the writer on every run. No entry exists at registration time and nothing is scored before
the first read below.

Shadow and measurement only. Nothing a user sees changes; no model is promoted by this ADR.

## Context

- ADR 082's issue slots stop 1 h before each fix (AM target: 22:15 the day before, 01:00, 03:30, 05:30 UTC; PM:
  22:15, 06:30, 08:30, 10:30), and its entries exist only when a `check-price` run lands within 90 minutes of a slot.
  The 3-hourly cron and the Worker windows reach the 05:30 (AM) and 08:30 (PM) slots rarely (ADR 082, Consequences).
- The live forecast in the two daytime windows is the hourly beta 0.5 pass-through (ADR 083) on 1-hour bars. Its
  error should shrink as the fix approaches, because less of the world move is still to come; how fast, and whether
  5-minute bars help in the last hour, has never been measured on real fixes.
- The range the page shows in those windows is the hold band (ADR 083: "the range is unchanged ... until a band
  passes its own promotion rule"). If error falls quickly near the fix, a range sized by minutes to the fix would be
  much narrower there. This ADR measures that; it does not change the range.

## Decision

1. **Slots.** For each weekday target fix, six issue times in the 3 hours before its nominal publication
   (`ml.nextfix.IBJA_AM_PUBLISH_UTC` 06:30, `IBJA_PM_PUBLISH_UTC` 11:30): AM target 03:30, 04:00, 04:30, 05:00,
   05:30, 06:00 UTC; PM target 08:30, 09:00, 09:30, 10:00, 10:30, 11:00 UTC. Minutes to the fix m = 180, 150, 120,
   90, 60, 30.
2. **Bars and known-at.** Yahoo `GC=F` and `INR=X` closes at two resolutions, the finest free ones and the live
   model's: 5-minute bars (`fine`) and 1-hour bars (`hourly`). G = gold_usd x usd_inr for a bar start present in both
   tickers; no fill of any kind. A bar is known at its END (start + interval). At slot S the usable bar is the last one
   with end <= S, and only if S - end <= 30 minutes (fine) or 3 hours (hourly, ADR 081's limit). The bar at the last
   fix is the last bar with end <= the last fix's nominal publication time, under the same limits.
3. **The last fix** is the latest published fix before S from the IBJA record (an AM target's is the previous PM fix,
   a PM target's is the same day's AM fix); a fix counts as known from its nominal publication time.
4. **Forecasts at S** (no fitted parameter, so nothing can be tuned on the data):
   - `H`: hold, the last fix;
   - `L1`: the live model's form, last fix x (G(S) / G(fix))^0.5 on hourly bars (ADR 083's formula);
   - `L5`: the same on 5-minute bars.
5. **Band** for `L1` and `L5`: `f x exp(+-q)`, q the 80% rank quantile (ceil(0.8 (n+1))-th smallest) of
   |ln(fix / f)| over the last 40 resolved entries of the same forecast, fix kind and slot whose target was
   published before S; at least 20, otherwise no band (counted). Walk-forward: an entry's band uses only fixes
   published before its own slot.
6. **When an entry is computed.** One run a day (`shadow-085.yml`, weekdays 13:10 UTC, plus manual start) computes
   every slot of every target fix of the last 7 weekdays that is not yet in the record, from bars fetched in that run
   whose end is at or before the slot. Because the forecasts have no fitted parameter, an entry computed after its
   target is published is the same number it would have been at S, except where Yahoo revised a bar after S (the
   ADR 083 replay measured revisions up to 0.0007 relative). Each entry records `fetched_at` and the bar ends used.
   A target fix not published within 5 days is void (a holiday), counted and excluded. A slot without usable bars is
   counted by reason (`stale_fine`, `stale_hourly`, `no_last_fix`), never filled. An entry with such a skip is
   provisional: later runs recompute and replace it while its slot is less than 3 days old (`finalize_after_days`), so
   a transient bad fetch cannot fix a slot as stale; after 3 days it is final. Any other entry is final at once. The
   window is 7 weekdays so that every unpublished target is still in view when its 5 days have passed (a Monday
   holiday is seen on the next Monday).
7. **Record.** `data/adr085_shadow.json`, encrypted (ADR 060), kept on the `shadow-data` branch (pushed by the
   workflow; never on master, never a bot PR). No price is printed in a log; logs carry counts only.
8. **The measurement (descriptive; no promotion).** Per fix kind and slot: n fixes; mean absolute error in Rs/g of
   `H`, `L1`, `L5`; the paired ratios MAE(L5)/MAE(L1) and MAE(L1)/MAE(H) with a 95% bootstrap CI over fixes (10,000
   resamples, seed 42); for `L1` and `L5` bands, mean width in Rs/g and the hit rate with a Wilson 95% interval.
   Pooled over slots: the same by m. Forward fixes only (published after `registered_from`).
9. **First read** when both kinds have at least 20 resolved forward fixes; afterwards weekly in `docs/MODEL_STATUS.md`
   (aggregates only). Nothing here promotes a forecast or a band: putting a minutes-to-fix range or 5-minute bars
   live needs its own pre-registered rule, written after this read and frozen before the data it is judged on.
10. **Exploratory backfill**, labelled as such and never mixed with the forward record: the same computation over the
    target fixes of the last 60 days (Yahoo's 5-minute history limit) before `registered_from`, written to
    `reports/adr085/backfill_summary.json` as aggregates only.

## Consequences

- About 5 weekday fixes of each kind a week: the first read is about 4 weeks after the first run (early February 2027
  with holidays). A slot that a feed gap leaves without bars lowers n for that slot only.
- No `check-price` change, no live file, no page change. A new workflow and a data branch.
- 5-minute `INR=X` bars may be sparse; the `stale_fine` count says how often the fine series is unusable, which is
  itself an answer to "do finer free bars help".

## Alternatives

- Log only at real run times (ADR 082's way): rejected, the runs do not exist at 30-minute spacing and GitHub drops
  crons (seen 2026-12-19: no scheduled run of a new 2-hourly workflow for 5 hours).
- Add the slots to ADR 082: rejected, ADR 082 is frozen once its first entry exists.
- Fit beta per slot (P4-style): rejected for now, a fitted parameter would make late computation a look-ahead risk
  and needs a separate registration.

SHA-256 of `ml/experiment_family_085.RULE` (sorted-key compact JSON): `c6403bbd666a26291494940b49da30f94ee96fc725247b5c160693eeada07ff6`.
