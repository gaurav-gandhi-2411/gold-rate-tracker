# ADR 083: The hourly world-price model (beta 0.5) goes live in the two hold windows

Status: accepted by GG on 2026-12-14. This ADR records that decision and what was built for it; it
does not pre-register a test.

## Context

Between India's morning fix and the afternoon fix, and between the afternoon fix and the US close, the
live next-rate estimate has been the latest fix held as it is ("hold"; `after_morning_rate`,
`after_afternoon_rate`). The hourly world-price model keeps a forward-only shadow
(`data/nextfix_intraday_shadow.json`, ADR 066) in which `hourly_b05` forecasts the next fix as
`last fix x (G_now / G_at_fix) ** 0.5`, where G is gold in USD times USD/INR at the close of the last
1-hour bar that had ended (`ml/nextfix_intraday.forecast_at`).

ADR 077 registered one look at beta 0.5. It was taken by the scheduled starter on 2026-12-14
(workflow run **49263228741**, `workflow_dispatch` 10:16:49Z; the frozen rule hash
`f41f5fa34a6d8666a53564cb29eeb127b59d1df4561c72e537202ee451015b72` matched). Both windows passed both
conditions of ADR 077 point 4 against holding the fix, as recorded in the run's output and the ops log:

| window | change in MAE vs hold | 95% cluster-bootstrap CI | resolved fixes (n) |
|---|---|---|---|
| after_morning_rate | -40.9% | [-51.0, -26.9] | 28 |
| after_afternoon_rate | -29.2% | [-40.7, -19.1] | 32 |

These figures are copied from that run's record. They are an out-of-sample forward result on the shadow's
own entries, not a live record: no live forecast of this model has been shown to a user yet.

## Decision

1. **Promote** `hourly_b05` to LIVE in `after_morning_rate` and `after_afternoon_rate`, replacing "hold" in
   those two windows only. Live forecast = last fix x (G at the latest hourly bar / G at the last fix
   time) ** 0.5. `after_us_close` (P3) is untouched, and so is every other file P3 reads or writes.
2. **Why 0.5 and not 1.0.** Beta 1.0 also has a shadow, and it also passed against hold in its own look
   (ADR 076's look, taken earlier), but on a different set of days, so the two results are not comparable
   and this ADR does not compare them. 0.5 is the conservative choice: half of the world move is
   passed through, so a wrong world move costs half as much. It was fixed in ADR 077 before any comparison
   between the two was looked at, and it is not tuned. No parameter is fitted anywhere in this path.
3. **P4 may replace it later, only by winning its own shadow.** ADR 082 (fitted beta, premium-aware
   forecasts) is a separate forward shadow with its own promotion rule; nothing here pre-empts it.
4. **The range** in those windows stays the current band method (`conformal_q x vol_now x last fix`,
   `ml.nextfix.flat_record`), now centred on the new figure, until a band passes its own promotion rule
   (ADR 082). Its coverage around the new centre has not been measured, so the page quotes no
   retrospective coverage for it; the live monitor counts its real hits from the first live day.
5. **Protections from day one, per window**, with the window's own live record
   (`data/hourly_live_record.json`, encrypted like the other model records, ADR 060): the ADR 073 runtime
   leak guard (both hourly bars must have ended strictly before the decision moment), the ADR 068 rules
   (error, direction, range) and the ADR 075 live-only error check, with their existing parameters. A
   trip is sticky (`data/model_demotion_state__hourly_pass_through_<am_to_pm|pm_to_am>.json`, loaded fail
   closed) and the window falls back to the exact old hold figure automatically; the daily summary gets
   one plain line. Any failure of the monitor, the record or the bars also means hold. A forecast that fell
   back to hold is never entered into the live record.
6. **Site wording** (EN and HI) says what the method is in plain words and states no look or backtest
   figure as a live record. The live record line (k of n live days the real rate stayed inside the range)
   appears only once the window has 10 real live days, as for P3.

## This overrides two earlier conditions, on purpose

ADR 077 point 5 said a pass makes the challenger eligible for a code PR and then rule v7 (ADR 072) judges
it against the live champion on forward days, the look being "a gate to that step, never a substitute for
it". ADR 078 says the afternoon slot goes live "only via rule v7". GG's decision of 2026-12-14 replaces
that route for beta 0.5 in these two windows with the look result plus the protections in point 5. It is
recorded here rather than absorbed: rule v7 does not judge this model, the v7 family is not extended to
include it (ADR 077 had planned family size 4), and the demotion rules are the only forward test it faces. `ml/afternoon_slot.py` and the champion
files are unchanged and still fail closed to hold.

## Consequences

- **Users:** in those two windows the headline estimate and range move with world gold during the day
  instead of sitting on the last fix. `after_us_close` is byte-identical (pinned by
  `tests/test_hourly_live.py`).
- **Evidence is thin and says so.** 28 and 32 resolved fixes, one registered period, one look. The look
  tested the shadow's entries; the live path calls the same function, so the forecast is identical on
  identical inputs (pinned by a replay over every hourly origin of a synthetic world), but only live days
  can show how it behaves, and the first monitor look is at 10 live days.
- **Stale fix cap.** If the latest fix is more than 12 h old (for example a missing PM fix), the window
  holds: the model was scored within about 11 h of a fix, and beyond that nothing supports it.
- **Band centre changed, band method did not.** The band was sized from errors around the held fix; it
  may be too wide or too narrow around the new centre. The ADR 075 coverage e-process alerts but does not
  demote; the page makes no coverage claim until 10 live days exist.
- **Not independent of the look.** The decision was made after reading the look, on the same entries the
  look scored. The live record starts empty and is the only evidence that is new.
- **Cost of a wrong promotion:** bounded by the demotion rules and the leak guard; the fallback is the old
  behaviour, byte for byte. Rollback of the code is a revert of this PR; rollback of one window is its
  state file.

## Alternatives

- Keep waiting for rule v7 on forward days (the ADR 077 route): safer on evidence, but GG chose not to.
- Promote beta 1.0: also passed, on different days; rejected for being the less conservative one.
- Promote P4 instead: not yet shadowed long enough (ADR 082 needs 20 real days).
- Replace the band at the same time: rejected, a band needs its own test (ADR 082).

## 2027-01-01 note: only what the page showed counts (ADR 091, addition)

For official rates dated 2027-01-06 or later, a daytime forecast enters the live record only if `data/forecast.json` carried it. The model, its range and the demotion rules are unchanged.
