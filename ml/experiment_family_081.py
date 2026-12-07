"""ADR 081 stage 1: the frozen registration of the premium-decomposition and anchored-forecast experiments. INERT.

Nothing imports this module except the offline report tooling. It carries the pre-registered definitions,
thresholds, the 4 confirmatory tests (the Benjamini-Hochberg family) and their SHA-256, so none of them can
move after any ADR 081 result is scored. ADR 080 (hash 6c0f70fa...) stays frozen and is not amended: its P4
and R-tests are untouched; this ADR adds a new family with its own multiplicity control. The backtests
(analysis-only, CI) are later PRs; any promotion goes through ADR 079 as amended (ranges) or rule v7 (points).
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

REGISTERED_AT = "2026-12-07T09:00:00Z"

RULE: dict[str, Any] = {
    "adr": "081",
    "amendment": 0,
    "motivation": "ADR 080 showed E3 narrows the WORLD-price band by 2.0% (Winkler) and that parity-level point models lose to "
    "holding the last fix. The live miss rate (25 of 37 folds hit) is not explained by the world component alone. "
    "This ADR separates the world move from the Indian premium on real IBJA folds and tests an anchored forecast and a band "
    "with a premium term.",
    "data": {
        "folds": "every IBJA target fix (AM at 06:30Z, PM at 11:30Z, the times in ml/nextfix.py) that has a previous published fix and "
        "hourly world bars; fix values are the decrypted IBJA records on CI only; only derived numbers are published",
        "world": "G = GC=F x USDINR=X from Yahoo hourly bars (interval 1h); a bar stamped t is known at t + 1h; the value 'at time T' is "
        "the last bar known at T; ^GVZ of date d known at d 22:00Z",
        "leak_guard": "no input with known_at after the issue instant; fix values known only after their publish time",
        "embargo": "an origin t' is resolved for training at issue time t only if its target fix time is at or before t",
        "validity": "ADR 080 intraday rules: drop an origin if the last bar known at the issue time or the fix time is older than 3 h, "
        "or the issue-to-fix wall time exceeds 14 h; the sample scored is the origins where every method has a value",
        "issue_times_utc": {
            "AM": ["22:15 previous day", "01:00", "03:30", "05:30"],
            "PM": ["22:15 previous day", "06:30", "08:30", "10:30"],
        },
        "hours_to_fix_buckets": ["[1,3]", "(3,6]", "(6,10]", "(10,14]"],
        "regimes": "volatile = hourly slow EWMA volatility at the issue time above the 67th percentile of it over data strictly before; calm otherwise",
    },
    "notation": {
        "L": "last published fix at the issue time (value pL, publish time tL)",
        "F": "the next fix to be published (value pF, time tF)",
        "y": "ln(pF / pL), the quantity forecast",
        "W_pre": "ln(G(issue time) / G(tL)): world move from the last fix to the issue time (known)",
        "W_post": "ln(G(tF) / G(issue time)): world move from the issue time to the fix (unknown at issue)",
        "R": "y - W_pre - W_post: the premium residual (what the world move does not explain)",
    },
    "exploratory_premium_decomposition": {
        "status": "exploratory, reported first, not in the family, never promoted on",
        "scope": "every live P3 fold (decision at the US close, as stored in the decrypted fold record) and every origin of the "
        "intraday arm, split by calm vs volatile and by hours-to-fix bucket",
        "reported": "variance share of y, and of the forecast error, due to W_post, R and their covariance; for each missed band, "
        "whether |W_post| alone, |R| alone, both or neither exceeds the half-width; mean |R| and mean |W_post| in Rs per 10,000 Rs/g",
        "purpose": "to say where the range has to widen and where it can narrow",
    },
    "methods": {
        "hold": "forecast ln pF = ln pL",
        "P3": "the live model (ml.nextfix.predict_p3) at the after-close issue only; unavailable at other slots",
        "P4": "anchored forecast: ln pF_hat = ln pL + beta x W_pre, issued at each E2 issue time; beta by least squares through the "
        "origin of y on W_pre over the last 120 resolved origins of the same fix (AM or PM), at least 40 required, clipped to [0, 1.5]; "
        "beta falls back to 1.0 until 40 resolved origins exist, and those origins are not scored",
        "P4_beta_1.0": "exploratory: beta fixed at 1.0",
        "P4_beta_0.5": "exploratory: beta fixed at 0.5",
        "current": "the live band: centred on P3 at the after-close issue, sized by EWMA volatility half-life 10 of fix-to-fix moves with q the "
        "80% quantile over the last 60 folds, and the same band for every later slot of that fix (the live page does not update)",
        "E3_centered_P4": "the world-only band: centre P4; half-width q x sigma_E3,hourly x sqrt(hours to fix) with sigma_E3 = max(EWMA half-life 240 bars, "
        "EWMA half-life 72 bars, GVZ/100/sqrt(252)/sqrt(23)) exactly as in ADR 080; q = 80% quantile of |y - centre| / (sigma x sqrt(hours)) over "
        "the last 60 resolved origins of the same hours-to-fix bucket, at least 20 required",
        "R4": "the world band plus a premium term: half-width = q x sqrt(sigma_E3,hourly^2 x hours to fix + s_R^2), s_R^2 = EWMA (half-life 10 "
        "resolved fixes of the same fix, AM or PM) of the squared premium residual R of resolved origins; q = 80% quantile of "
        "|y - centre| / sqrt(sigma^2 x hours + s_R^2) over the last 60 resolved origins of the same bucket, at least 20 required; centre P4",
    },
    "metrics": {
        "points": "mean absolute error in Rs/g of the forecast fix value (pL x exp of the forecast), paired by fix; direction accuracy "
        "reported; error by hours-to-fix bucket reported",
        "ranges": "mean Winkler interval score at alpha 0.2 on ln pF, paired by fix; coverage, Wilson 95% interval, mean width reported; "
        "width reported in Rs per 10,000 Rs/g of price",
        "pairing": "origins of the same target fix are averaged within the fix before the test, so overlapping slots count once (ADR 080 P4 rule)",
        "gates": "coverage in [0.72, 0.88]; Wilson 95% interval contains 0.80; mean width at most 1.10x the current band's",
    },
    "test": {
        "kind": "one-sided Diebold-Mariano on the paired loss differential with a Newey-West (Bartlett) HAC variance, "
        "lag floor(4 x (n/100)^(2/9)), Harvey-Leybourne-Newbold correction, Student t with n-1 df",
        "alternative": "the challenger's loss is lower than the baseline's",
    },
    "family": {
        "control": "Benjamini-Hochberg at q = 0.05 over exactly these confirmatory tests",
        "tests": [
            "Q1: P4 vs P3 (MAE), at the after-close issue where both exist",
            "Q2: P4 vs hold (MAE), averaged over the slots of each target fix",
            "Q3: R4 vs current (Winkler)",
            "Q4: R4 vs E3_centered_P4 (Winkler)",
        ],
        "m": 4,
        "exploratory": "the premium decomposition; P4 with beta 1.0 and 0.5; every by-bucket, by-regime and by-fix table; E3 vs current on IBJA folds; "
        "anything not listed above. Reported, never promoted on.",
    },
    "shadow_entry": "P4 enters forward shadow only if Q1 is rejected by BH at q = 0.05; R4 only if Q3 is rejected AND its three gates hold; "
    "Q4 decides whether the premium term is kept or R4 is replaced by E3_centered_P4 (rejected: keep the term); otherwise reported and dropped",
    "promotion": "ranges: ADR 079 as amended, at least 15 paired forward days, own registration instant; points: rule v7 against P3. "
    "Demotion protections from day one. Nothing goes live without a verifier and GG's decision on the product wording.",
    "no_changes": "no number here changes after the first ADR 081 result exists; later work needs a dated amendment made before the data it could be tuned on",
}


def rule_hash(rule: dict[str, Any] | None = None) -> str:
    blob = json.dumps(RULE if rule is None else rule, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


RULE_SHA256 = "6222db2974beb1bc84ae81aa29fae3d81d46d836da5e1a7b85c16f2a873d8d90"
