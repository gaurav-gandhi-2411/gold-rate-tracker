# ADR 078: the afternoon-window hourly model as a challenger to holding the fix (ADR 072 Amendment 7, design)

**Status:** Proposed 2026-11-29 (CC, under GG's 2026-11-26 brief item "ADR 072 amendment: hourly model, beta 1.0,
after_afternoon_rate only"); **approved by GG 2026-11-29; stage 1 (frozen rule, hash, record builder) registered 2026-11-30, see
"Registration" below. Nothing live changes; the live path is a separate PR that goes live only through rule v7.**
It becomes binding when the PR that implements stage 1 merges with its frozen hash (the ADR 072 pattern).

## Context

ADR 076's look (run 45653839030, 2026-11-25, look day 2026-11-23, unmodified) passed for `after_afternoon_rate`
on beta 1.0: change -22.6% against holding the fix, bootstrap 95% CI [-35.7, -6.3], n = 21, Diebold-Mariano
one-sided p = 0.0045, coverage 0.857 (Wilson 95% [0.654, 0.95]). ADR 076 point 4: the window is *eligible for an ADR 072
amendment*, GG's decision, "the `after_us_close` window question left open in ADR 066 still has to be settled".

The brief asks for the hourly model to be added to the challenger pool and `LIVE_CAPABLE` with a new frozen hash. Reading the code
before writing that hash showed that the pool as built cannot take the model that passed:

| | What passed (ADR 076) | What the pool has (`hourly`, `predict_hourly`, `CHAMPION_REGISTRY["hourly"]`) |
|---|---|---|
| Window | `after_afternoon_rate`: from the PM fix until the US close, target the next AM fix | `after_us_close`: decision at the US close, target the next PM fix |
| Comparator | holding the PM fix (`hold_latest_fix_pm_to_am`, what the page shows in that window, `ml/nextfix.py` lines 1136-1164) | P3 (the live model), compared per decision day by `ml.promotion.decide` |
| Record | the shadow log, one row per base fix | `hourly_shadow` folds, one per decision day |

Registering `hourly` as written would put a record that is NOT the one that passed in the pool and cite the pass for it.
The honest amendment has to add the thing that passed.

## Decision (proposed)

1. **A window slot, not a replacement.** A second champion file, `data/champion_state_afternoon.json`, for the afternoon window only.
   Default (file missing) is `hold`: today's behaviour, byte for byte. Unreadable or unknown id fails closed to `hold` and says so, as
   `data/champion_state.json` does for P3 (`ml.promotion.load_champion`).
2. **Candidate:** `hourly_pm`, beta 1.0 fixed in advance: next AM fix = PM fix x exp(ln(G(now) / G(PM fix))), G as in
   `ml.nextfix_intraday.forecast_at`. No parameter is fitted.
3. **Records.** One fold per base fix (the latest decision before the US close that day, the ADR 076 rule), with the same fields the
   daily folds carry (`d0`, `pm0` = PM fix, `pm1` = next AM fix, `ret`, `vol`, `p_up`, `retro`). Hold's folds are the same rows with
   `ret = 0`, so `ml.promotion.compare` and `cs_lower_bounds` run unchanged on loss `|pm1 - pm0 exp(ret)|`.
4. **Rule.** The frozen ADR 072 numbers are reused: 5% minimum gain on the loss (mean error at least 5% below holding), the
   normal-mixture confidence sequence, first look at 20 forward base fixes, 180 decision-day horizon, coverage and direction gates.
   Family: this slot has ONE challenger, but the family-wise 0.05 is split across the two slots (daily and afternoon) by Bonferroni, so
   the afternoon challenger's confidence-sequence level is 0.025 (the daily slot keeps its three at 0.05 / 3 until its own amendment).
5. **Forward only.** The 21 fixes of the look and everything before the merge are NOT counted: they chose the window. Registration is
   the first base fix after the implementing PR merges; its 20 forward fixes then start from zero. At about one base fix per IBJA day the
   first look is about 20 business days after the merge.
6. **Size calibration before it can promote.** As Amendments 3 to 6 did for the daily challengers: `promotion_blocked` lists
   `hourly_pm` until a variance inflation is calibrated and proven on held-out resamplers (the procedure of Amendment 5, round-2 criteria, on
   the afternoon loss differences). It is scored and shown meanwhile. The calibration must finish before its first look.
7. **Live path (separate PR, needs its own verifier).** Only when the afternoon champion file names `hourly_pm`, the `after_afternoon_rate`
   forecast uses the pass-through instead of the hold, with its range from `flat_record` on the pass-through's own errors, behind the
   runtime leak guard (ADR 073: both bar readings end before the decision). A failure falls back to hold, loudly. The page's wording for
   that window is unchanged until GG reviews copy (no new user-facing text in this ADR).
8. **Demotion and rollback.** The ADR 068 demotion rules apply from the first live day; `python -m ml.promotion rollback --slot afternoon`
   and `unpin --slot afternoon` mirror the daily commands; a rollback pins.

## Registration (stage 1, 2026-11-30): approved by GG on 2026-11-29, numbers frozen with a hash

GG approved this design on 2026-11-29 on two conditions: the numbers (minimum gain, alpha, minimum forward days, calibration sample)
are frozen with a hash before any forward data of this challenger is scored, none looser than rule v7; and the live path is its own PR
and goes live only through rule v7. `ml/afternoon_slot.py` carries the frozen `RULE`; its SHA-256 (canonical JSON, checked by
`tests/test_adr078_afternoon_slot.py`):

`ed4ff33d2862f4c3949d611a00da6bc4533dddc5e66ac5f763d5a612dfff0612`

| Item | Design text above | Frozen in `RULE` | Reason |
|---|---|---|---|
| Minimum gain | 5% | 5% | same as v7 |
| Alpha of this challenger | 0.025 | **0.0125** (0.05 over the 3 daily challengers plus this one) | GG's condition "no looser than v7": v7 gives each challenger 0.05 / 3 = 0.0167, so 0.025 was looser. A test pins every number against `ml.promotion.RULE` |
| Minimum forward days / horizon | 20 / 180 decision days | 20 / 180 decision days | same as v7 |
| Variance inflation | calibrated before promotion | floor **3.0** (the largest value in v7); the calibration may only raise it | cannot be looser than v7 |
| Calibration sample | Amendment 5 procedure | the ADR 066 backtest afternoon decisions up to the ADR 076 cut-off (2026-10-16T17:38Z), allowance 0.0125 | no entry after the cut-off is touched, so the look's evidence is never used to size the test |
| Registration instant | first base fix after merge | `REGISTERED_FROM` 2026-12-01T00:00Z; a fold counts only if its base fix and its decision are both strictly after it | the 21 look fixes stay spent |

Stage 1 delivers the frozen rule, the afternoon champion loader (missing file means `hold`; unreadable or unknown fails closed to `hold`) and
the record builder, all inert: no module imports them and `candidate hourly_pm` is listed in `promotion_blocked`. Still to do, each its own
PR: persist the folds (the shadow log keeps 120 days, the horizon is 180 decision days: before about 2027-03-30), the calibration run,
and the live path (separate PR, own verifier, goes live only through rule v7).

## What this does not decide

- `after_morning_rate` (17 of 20 fixes at 11-25; its own look, then its own amendment) and ADR 077's beta 0.5 challenger.
- The `after_us_close` hourly record stays a shadow, unregistered and not promotable, exactly as ADR 066 left it.

## Consequences

- Nothing a visitor sees changes until a promotion, which cannot happen before about 20 business days of new forward evidence plus a
  passed calibration.
- The cost of waiting is real: the look's -22.6% is not banked. That is the price of a forward-only rule; the look chose the window, so
  it cannot also count as its evidence.

## Alternatives

- **Register `hourly` (after_us_close) as written.** Rejected: it is not the model that passed.
- **Compare hourly_pm with P3 in the daily slot.** Rejected: P3 does not forecast in that window; the live comparator there is hold.
- **Count the 21 look fixes toward the first 20.** Rejected: selection after seeing the result.
- **Promote on the look alone (GG's call).** Possible only by GG overriding ADR 072's forward rule; CC does not recommend it.
