# ADR 079: pre-registration of the range challenger B1 (volatility-adaptive band) and the point challenger P4

Status: stage 1 (frozen rule, hash, promotion decision) registered 2026-12-06; GG's brief of 2026-12-05 (Phase 3). Binding when the
PR that carries it merges with the hash below. Everything in this stage is inert: no module imports `ml/range_challengers.py`.

## Context

`docs/analysis/RANGE_DIAGNOSIS_2026-12.md` (CI run 47640795641, folds since 2026-10-07): the live 80% range held on 25 of 37 folds
(67.6%, Wilson 95% [51.5%, 80.4%]). Late forecasts (p = 0.292), bias (p = 0.388) and weekend gaps (p = 1.000) show no
evidence at this n. The best-supported driver is width lag: 5 of the 7 folds from 2026-11-17 to 2026-11-26 missed while the band
(EWMA half-life 10 days, q from the last 60 folds) had not yet followed a volatility jump; the middle volatility tercile held 50% (n = 12).
n = 37 is small, so this is a hypothesis to test forward, not a finding.

## Decision

1. **Band B1** replaces the band's volatility term with `max(vol_slow, vol_fast)`, fast = the same EWMA estimator with half-life 3 days,
   and recomputes q on the same normalised score over the last 60 folds. One variant, chosen before any B1 number exists; no
   alternative half-lives are tried.
2. **Evaluation.** A rolling-origin backtest over every fold with a band, on the same folds and the same current-band definition as the
   diagnosis. It is reported and never used to change this rule. Then at least **15 forward shadow days** after `REGISTERED_FROM`
   (2026-12-07T00:00Z), the current band and B1 recorded on the same days.
3. **Promotion (all required):** coverage of B1 in [0.72, 0.88]; the Wilson 95% interval of its hit rate contains 0.80; its mean width
   is at most 1.10x the current band's on the same days (amendment 1; originally "no larger"); its mean Winkler interval score (alpha 0.2) is strictly lower. Otherwise B1
   stays a shadow and nothing here is loosened.
4. **Demotion protections from day one:** after promotion, if B1's rolling 30-day coverage leaves [0.60, 0.95] or its mean width exceeds
   1.25x the old band's on the same days, the previous band is restored automatically.
5. **P4 (P3 plus fresher inputs, free sources only, leak guard).** The design is registered here; its numbers are **not** frozen in this
   stage. They are frozen, with their own hash, in P4's own stage-1 PR before any forward day of P4 is scored. P4 goes live only through
   rule v7 against P3, in its own PR with its own verifier. Reason for not freezing now: the diagnosis gives no evidence about which
   input is missing, and a frozen number without a stated mechanism would be a guess.
6. Until a variant is promoted, the site states the measured live hit rate of the current range (done: #4391, #4405).

## Registration (stage 1, 2026-12-06)

`ml/range_challengers.py` carries the frozen `RULE`; its SHA-256 (canonical JSON, checked by `tests/test_adr079_range_challengers.py`):

`42c1a5176a815a9a2e2f4f51c16ef2d8c26d7e801f134bc6ad2c2a0ef491d122`

The promotion decision is a pure function tested on synthetic passing and failing records; a test pins every number in the module against
this ADR's text and asserts that no other module imports it.

## Amendment 1 (2026-12-06, GG's decision): promotion width rule

Changed: criterion 3's width test is now "B1's mean width is **at most 1.10x** the current band's on the same days" (was "no larger").
Coverage in [0.72, 0.88], the Wilson interval containing 0.80 and a strictly lower mean Winkler score (alpha 0.2) are unchanged and
remain the primary criterion. Reason: the current band is undersized in volatile weeks (RANGE_DIAGNOSIS_2026-12), so a well-calibrated
band must widen there; the Winkler score already rewards ranges that are both narrow and correct, and "no wider" would reject the very
correction the diagnosis points to. The demotion width limit (1.25x) is unchanged and sits above the 1.10x promotion limit.

Made before any B1 forward day exists. Evidence (enumeration, 2026-12-06 17:35Z, master at the #4409 merge):
`git grep -l "b1_fast_vol\|range_challengers"` returns exactly three files (this ADR, `ml/range_challengers.py`, its test);
no B1 band computation, shadow log or data file exists, and `REGISTERED_FROM` (2026-12-07T00:00Z) is still in the future, so no B1
fold can have been scored or resolved. The original registration's hash (`42c1a5176a815a9a2e2f4f51c16ef2d8c26d7e801f134bc6ad2c2a0ef491d122`)
is superseded; the amended rule's SHA-256 (canonical JSON, same method) is:

`0ac51a2d8af67e68956cbba5d6505a5ae13ee8b80395b29449915fcef7b94251`

The registration instant is not moved. A later change needs its own dated amendment made before the data it could be tuned on exists.

## What this does not decide

The B1 band computation and its shadow log (next PR), the rolling-origin backtest (an analysis run), P4's numbers, and any live use.
Each is its own PR; a live use goes through the promotion rule above with its own verifier.

## Consequences

B1 cannot be promoted on the strength of the backtest alone: it needs 15 paired forward days, and 15 days gives a wide Wilson interval
(about +-0.2 at 80%), so a pass will mostly mean "not demonstrably off 80%", not "proven at 80%". That is accepted and stated. The
demotion rule can restore the old band within a month of a regime change; it is deliberately wide.

## Alternatives

Widen the current band by a constant (1.41x makes the diagnosed period hit 80% in-sample): rejected, it costs width on every calm day
and cannot satisfy the "no wider than the current band" criterion. Freeze P4's numbers now: rejected (point 5). Try several fast
half-lives and keep the best: rejected, it is a forking-paths search that this ADR exists to prevent.
