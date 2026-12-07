# ADR 081: pre-registration of the premium decomposition, the anchored forecast P4 and the premium-aware band R4

Status: stage 1 (frozen definitions, thresholds, family and hash) registered 2026-12-07 09:00Z; GG's brief of 2026-12-07 (item 3).
Binding when the PR that carries it merges with the hash below. Inert: only `ml/experiment_family_081.py`, its test and (later) offline
report tooling touch it. Nothing here has been scored. ADR 080 (hash `6c0f70fa...`) is frozen and is not amended; this ADR is a new family
with its own multiplicity control.

## Context

ADR 080's results (`docs/analysis/MODEL_EXPERIMENTS_2026-12.md`, CI runs 47727757388, 47728831436, 47730440355): the world-price band E3
beats the current band by 2.0% on the interval score at about the same width, but only on the world-price component. The parity-level
point models E1, E2 and E4 lost to holding the last fix (daily MAE 163, 156 vs 113 Rs/g). The live miss rate is not explained by the
world component. Two questions follow: where does the error come from (world move vs the Indian premium), and does a forecast anchored
on the last fix, moved by the world move since that fix, beat P3 and hold; and does a band with a premium term narrow toward the fix
while holding about 80%.

## Decision

1. **Exploratory first: premium decomposition.** For every live fold and every intraday origin, y = ln(next fix / last fix) is split into
   W_pre (world move from the last fix to the issue instant, known), W_post (world move from the issue instant to the next fix, unknown)
   and R = y - W_pre - W_post (the premium residual). Reported: variance shares, and for each missed band whether W_post alone, R alone,
   both or neither exceeds the half-width, by calm vs volatile and by hours to the fix. Not in the family; never promoted on.
2. **P4 (anchored).** `ln pF_hat = ln pL + beta x W_pre`, beta by least squares through the origin over the last 120 resolved origins of
   the same fix (min 40, clipped to [0, 1.5], 1.0 until then and those origins unscored). beta = 1.0 and 0.5 are exploratory variants.
   Issued at the ADR 080 intraday issue times; error reported by hours to the fix.
3. **R4 (premium-aware band).** Half-width `q x sqrt(sigma_E3^2 x hours + s_R^2)` with `s_R^2` an EWMA (half-life 10 resolved fixes) of the
   squared premium residual, q the 80% conformal quantile over the last 60 resolved origins of the same hours-to-fix bucket, centred on
   P4. Baselines: the current live band and `E3_centered_P4` (the world-only band on the same centre, so R4 vs it isolates the premium term).
4. **Data and leak control** exactly as ADR 080 (known-at times, 3 h staleness, 14 h cap, embargo = target fix at or before the issue time,
   rolling-origin, forward-only); IBJA values are decrypted on CI only and only derived numbers are published.
5. **Test and multiplicity.** One-sided Diebold-Mariano, Newey-West/Bartlett HAC, HLN correction, Student t with n-1 df.
   **Benjamini-Hochberg at q = 0.05 over exactly these 4 confirmatory tests:** Q1 P4 vs P3 (MAE, at the after-close issue), Q2 P4 vs hold
   (MAE, averaged over each target fix's slots), Q3 R4 vs current (Winkler), Q4 R4 vs E3_centered_P4 (Winkler). Everything else is exploratory.
6. **Shadow entry.** P4 only if Q1 is rejected. R4 only if Q3 is rejected and its three gates hold (coverage in [0.72, 0.88], Wilson 95%
   contains 0.80, mean width at most 1.10x the current band). Q4 decides whether the premium term stays.

SHA-256 of `ml/experiment_family_081.RULE` (sorted-key compact JSON): `6222db2974beb1bc84ae81aa29fae3d81d46d836da5e1a7b85c16f2a873d8d90`.
No number changes after the first result exists. Results are interpreted only against this hash.

## Consequences

- If Q1 and Q2 are rejected, P4 gets a forward shadow before any live use; if not, the finding is that the world move since the last fix does not
  improve on P3, which is itself reported.
- A band that narrows toward the fix without losing coverage is a product claim only after the forward shadow; no page text changes before it.
- The premium term may widen the band; that is a result, not a failure.
- Two limits are stated now: about two years of hourly data (a few hundred fixes), so the tests are low powered; and the world proxy is Yahoo
  GC=F x USDINR=X, not the IBJA reference.

## Alternatives

- Amend ADR 080: rejected, it is frozen (GG, 2026-12-06).
- Use 22 years of daily data: it cannot test hours to the fix, the product question.
- Fit beta on all history including the future: leaks; rejected.
