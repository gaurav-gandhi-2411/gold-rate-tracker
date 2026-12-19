# ADR 086: the shop price while the laptop is off - a learned-markup estimate, shadowed at stale moments

**Status:** Accepted 2026-12-19 (GG brief of 2026-12-20, item A5). Pre-registration; frozen before any entry exists.
The rule is `ml/experiment_family_086.RULE` (SHA-256 below, checked on every run). Shadow only: nothing a user sees
changes unless the success gate below passes, and then only as described in "If it passes".

## Context

- The Tanishq 22K reading comes from the laptop's self-hosted scrape. When the laptop is off the reading goes stale
  for hours or days; the site then shows the last reading with its age (`app.js` `STALE_THRESHOLD_H = 8`).
- ADR 062 (2026-09-25) registered the right test for this moment: score only when the last reading is over 8 hours
  old, against the next reading, with the last reading itself as the primary baseline. Its challenger is ADR 055's
  Kalman nowcast. **ADR 062's shadow was never wired**: no workflow runs `scripts/run_kalman_shadow.py` (enumeration:
  `git log origin/master -S run_kalman_shadow -- .github` returns no commit), so it has 0 entries.
- ADR 055's audit found the board rarely moves between readings a few hours apart; the IBJA fixes and the world
  price do move. A markup learned from past Tanishq/IBJA pairs carries the board's level; the latest fix (and the world
  move since it) carries the market. That is the estimate GG asked for.

## Decision

1. **Frame: ADR 062's, unchanged.** Run moment R (now; no back-dating); inputs known strictly before R (ADR 062's
   table: Tanishq reading at its timestamp, IBJA AM/PM at 06:30/11:30 UTC of the value date, hourly bars at their
   end); "stale" = R minus the last Tanishq reading's timestamp over 8 hours; only stale entries are scored; target Y
   = the first Tanishq 22K reading stamped strictly after R, unscored if more than 72 hours later; baseline B1 =
   Tanishq's last reading before R; episode = all scored entries sharing a target, loss = mean absolute error in Rs/g
   over its entries; episodes ordered by target time. A "reading" is a real Tanishq board reading only: the rows of
   `data/prices.json` whose source is the live Tanishq scrape or the retired worker dispatch (`repository_dispatch`);
   the history-backfill rows (stamped 06:30 UTC of a day, written later), IBJA-calibrated rows and any other source
   are neither a last reading, a target nor a pair member.
2. **Challengers** (all from inputs known before R):
   - `M0` = I x k: I = the latest IBJA 916 fix (AM or PM) published before R, in Rs/g (value / 10); k = the markup;
   - `M1` = I x (G(R) / G(I))^0.5 x k: `M0` moved by the world price since that fix with ADR 083's live form (hourly
     bars, end <= R, 3-hour limit; if either bar is missing, `M1` = `M0` for that entry and the entry says so);
   - the markup k = an EWMA (half-life 10 pairs, i.e. 10 fixes) of ln(T / I_same) over past pairs, exponentiated: one
     pair per fix I_same, the FIRST Tanishq reading T stamped at least 30 minutes after that fix was published and
     before the next fix of the same UTC day was published (later readings in the same window are not pairs); only
     pairs whose reading is stamped before R; at least 10 pairs, otherwise no entry (counted). Forward-only by construction: k at R never uses a reading at or after R.
   - ADR 062's Kalman nowcast, run by its own frozen script at the same R and logged by it (this ADR wires it; it
     keeps ADR 062's own gate and read rule, unchanged).
3. **Tests.** One-sided paired HAC Diebold-Mariano on episode losses, lag 1 (ADR 062's `diebold_mariano_test`,
   horizon 2): H1 `M1` vs B1, H2 `M0` vs B1. Bonferroni at 0.05/2 = 0.025 (ADR 062's own Kalman test is a separate,
   already-registered family). Entries whose `M1` flag is `fetch_failed` (the hourly-bar download failed) are excluded
   from H1 and kept in H2; entries flagged `no_bar_at_run` or `no_bar_at_fix` stay in both (`M1` = `M0` there is the
   estimator as defined).
4. **Success gate.** PASS only if n >= 30 episodes and H1 or H2 is significant under Bonferroni; if both pass, the
   lower MAE is chosen, never both. Fewer than 30 episodes by **2027-04-30**: read that day, INCONCLUSIVE.
5. **Descriptive (no gate):** MAE of B1, `M0`, `M1` by hours since the last reading (8-12, 12-24, 24-48, over 48 h),
   with n per bucket; the 80% band hit rate of `M0`/`M1` (band = estimate x exp(+-q), q the 80% rank quantile of
   |ln(T / estimate)| over the last 40 scored-able past entries, at least 20).
6. **Runs and record.** Workflow `shadow-086.yml`, every 2 hours at :50 and by manual start; it runs this writer and
   ADR 062's `scripts/run_kalman_shadow.py`. Record `data/adr086_shadow.json` encrypted (ADR 060) on the `shadow-data`
   branch; logs carry counts only.
7. **If it passes** (GG pre-approved in the 2026-12-20 brief): whenever the real reading is older than 8 hours the
   page shows the chosen estimate, labelled as an estimate, with its measured error (the read's MAE and n) and the age
   of the last real reading; the real reading returns the moment a fresh one exists. Demotion from day one: rolling
   30 episodes' MAE above B1's on the same episodes restores the last-reading display automatically.

## Consequences

- ADR 062 estimated about 8 episodes a month (INFERRED there); the timed visits since then make gaps rarer, so n = 30
  may take until spring 2027. The hard read date bounds it.
- No `check-price` change, no live file, no page change before a pass.

## Alternatives

- Fixed markup (ADR 062's B2): kept as ADR 062's secondary baseline; a fixed markup cannot follow the board's drift.
- Fit k by regression on hours since the fix: rejected, a second parameter for a sample of about 30 episodes.

SHA-256 of `ml/experiment_family_086.RULE` (sorted-key compact JSON): `5295913d37a29723c6d840a544bb392b02121d508ba477c248dea9212705a7e3`.
