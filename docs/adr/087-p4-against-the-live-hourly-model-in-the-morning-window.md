# ADR 087: P4 against the live hourly model in the morning window

Status: registered 2026-12-20, before any day it counts exists. It counts target PM fixes dated 2026-12-21 or later.

**For information only since 2026-12-31 (GG's decision, before any look).** ADR 082's Interpretation 5 lets ADR 082's own P4 look decide this window alone. The result of this ADR is reported, never before that look, and cannot promote P4. Point 4 of the decision below no longer applies. The frozen rule and its hash are unchanged.

## Context

GG's brief of 2026-12-20 (item A2) asks for P4 to be promoted per window, against whatever is live in that window:
- **After the US close:** P3 is live. ADR 082 point 4 already registers that comparison (rule v7 against P3 at the after-close issue).
- **The two daytime windows:** since ADR 083 the hourly world-price pass-through at beta 0.5 is live (last fix × exp(0.5 × world move since the fix)). No registration compares P4 with it, so a P4 result in those windows could not promote anything.

ADR 082's forward record already holds what that comparison needs. Each PM-target entry stores:
- the last fix;
- the world move since it (`w_pre`), from the hourly bars known at the slot;
- P4's value;
- the target once published.

So no new writer is needed; this ADR only fixes, in advance, how the record is read for this purpose.

**The afternoon window** (after the PM fix, for the next AM fix, until the US close) has no ADR 082 slot. ADR 082's AM-target slots are 22:15 the day before, 01:00, 03:30 and 05:30 UTC, all after the US close. P4 cannot be compared there without new issue slots. That would be a separate registration and is not made here.

## Decision

1. **Window and sample.** The window is `after_morning_rate`. The sample is ADR 082's PM-target entries of slots 06:30, 08:30 and 10:30 UTC (slot index 1, 2 and 3 of ADR 082's PM issues), not void, with the target published. The unit is one target PM fix: the absolute errors (Rs/g, against the published PM fix) of its entries are averaged within the fix. Only target fixes dated 2026-12-21 or later count.
2. **Challenger and champion.**
   - The challenger is P4, the entry's `p4_value`.
   - The champion is the live morning-window model, recomputed on the same entry's inputs: last fix × exp(0.5 × `w_pre`).
   - Recomputing on the same inputs isolates the model difference. The figure the page published at another instant can differ by the bar fetched then; that difference is not what this comparison decides.
3. **Rule.** Rule v7 (ADR 072), unchanged:
   - a one-sided normal-mixture confidence sequence on the mean of e = 0.95 × loss_champion − loss_challenger, promoting when the lower bound is above 0;
   - level 0.05 / 3 (v7's alpha over its family size);
   - variance max(Newey-West with 4 lags, plain variance) × 1.5, v7's default, because this series has no calibrated inflation;
   - at least 20 counted fixes, and retirement at 180.

   The bound is valid at every look, so the look may run on each counted day from day 20 on. v7's direction condition is not used: P4 and the champion move in the same direction whenever P4's beta is positive, so it carries no information here. Coverage is not part of this rule; the range is decided by ADR 082's band rule.
4. **If it passes.** P4 replaces the hourly figure as the morning-window centre; GG pre-approved this in the brief. The range method is unchanged unless a band passes ADR 082's band rule.
5. **Demotion from day one.** ADR 083 point 5's monitors run on the window's own live record of P4. A trip falls back to the hourly figure, and from there to hold, as ADR 083 already does.
6. **Nothing reads ADR 082's record before its look.** The look tooling for this ADR and ADR 082 lands together, after the first look date, under ADR 082's effect guard. Changing that guard's allow-list is GG's decision.

SHA-256 of `ml/experiment_family_087.RULE` (sorted-key compact JSON): `50ac3d3191794845192c82a4cdf25c53f92b03c700d5529dda74e8cad9159e38`.
No number changes after the first counted fix exists.

## Consequences

- **Earliest look:** 20 counted PM fixes from 2026-12-21, which is 2027-01-15 with no IBJA holiday. Each holiday (Dec 25 and Jan 1 are candidates) moves it one day later. These dates are INFERRED from the weekday calendar, not measured.
- **Slot coverage:** in ADR 082's first week the 10:30 slot was always missed, because the run that would create it comes 90 min 27 s after the slot. A fix then rests on its 06:30 (and sometimes 08:30) entry. This changes the per-fix average, not the unit.
- **If P4's beta is close to 0.5,** P4 and the champion nearly coincide and the 5% gain in rule v7 cannot be reached. The comparison then ends at 180 fixes without promotion. That is the intended outcome for a challenger that adds nothing.

## Alternatives

- **Compare against the published live record** (`data/hourly_live_record.json`) instead of the recomputed figure. Rejected: its entries are issued at other instants from another bar fetch, so the comparison would mix the model difference with a timing difference.
- **Pool both daytime windows.** Rejected: the afternoon window has no P4 entry.
- **A new rule** instead of v7. Rejected: the brief names rule v7, and changing the rule is a separate decision.
