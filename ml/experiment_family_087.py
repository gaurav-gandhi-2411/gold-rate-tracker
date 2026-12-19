"""ADR 087: the frozen registration of P4 against the live hourly model in the morning window.

ADR 082 registered P4 against P3 at the after-close issue only. Since ADR 083 the live forecast in the
morning window (after the AM fix, for the PM fix) is the hourly world-price pass-through at beta 0.5, so a
P4 promotion there needs its own comparison against that model. This module freezes it before any day it
counts exists. It adds no writer: the comparison is computed at the look from ADR 082's forward record,
which already stores, per entry, the last fix, the world move since it (``w_pre``) and P4's value. ADR 082
(hash ebe26ed3...) and rule v7 (ADR 072, hash e4efabec...) are not amended.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

REGISTERED_FROM = "2026-12-21T00:00:00Z"

RULE: dict[str, Any] = {
    "adr": "087",
    "amendment": 0,
    "registered_from": REGISTERED_FROM,
    "window": "after_morning_rate (ml.nextfix): after the AM fix is published, the forecast of the same day's PM fix",
    "challenger": "P4 (ADR 081/082): the entry's stored p4_value",
    "champion": "the live morning-window model (ADR 083): last fix x exp(0.5 x w_pre), recomputed on the same entry's inputs "
    "(its stored last_fix and w_pre, both known at the slot); this isolates the model difference, and can differ from the "
    "figure the page published at another instant by the bar fetched then",
    "sample": {
        "entries": "ADR 082 PM-target entries of slots 06:30, 08:30 and 10:30 UTC (slot index 1, 2, 3 of ADR 082's PM issues), "
        "not void, target published",
        "unit": "one target PM fix; the absolute errors of its entries are averaged within the fix (ADR 082 pairing)",
        "counts_from": "target PM fixes dated 2026-12-21 or later; no earlier fix is compared",
        "loss": "absolute error in Rs/g against the published PM fix",
    },
    "promotion": {
        "rule": "rule v7 (ADR 072) unchanged: one-sided normal-mixture confidence sequence on the mean of "
        "e = 0.95 x loss_champion - loss_challenger; promote when the lower bound > 0",
        "per_challenger_alpha": "0.05 / 3 (v7's alpha over its family size 3); the per-day series has no calibrated inflation, "
        "so v7's default variance (max of Newey-West with 4 lags and the plain variance) x 1.5 applies",
        "min_days": 20,
        "horizon": "180 counted fixes; at or after it the comparison is retired, not promoted",
        "looks": "the bound is valid at every look, so the look may run on each counted day from day 20 on",
        "direction": "not used: P4 and the champion move in the same direction whenever P4's beta is positive, so the v7 direction "
        "condition is uninformative here (recorded, not tested)",
        "coverage": "not part of this rule: the range is decided by ADR 082's band rule, separately",
    },
    "if_it_passes": "P4 replaces the hourly figure as the morning-window centre (GG pre-approved this in the 2026-12-20 brief, A2); "
    "the range method is unchanged unless a band passes ADR 082's band rule",
    "demotion": "from day one, ADR 083 point 5's monitors on the window's own live record of P4; a trip falls back to the hourly "
    "figure (and from there to hold, as ADR 083 already does)",
    "not_covered": "the afternoon window (after the PM fix, for the next AM fix, until the US close) has no ADR 082 slot: P4 cannot be "
    "compared there without new issue slots, which would be a separate registration",
}

RULE_SHA256 = "50ac3d3191794845192c82a4cdf25c53f92b03c700d5529dda74e8cad9159e38"


def rule_hash(rule: dict[str, Any] | None = None) -> str:
    blob = json.dumps(RULE if rule is None else rule, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()
