"""ADR 088, addendum 1: a second, tighter range for the silver forecast (GG, 2026-12-29).

ADR 088's rule (ml/experiment_family_088.RULE) is not changed by a character. This registers one more range around
the same forecasts, and which of the two ranges may be shown. Frozen with its own SHA-256 on 2026-12-29, before the
first issue time that counts (2026-12-31T00:00Z) and before any forward entry existed.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from ml.experiment_family_088 import REGISTERED_FROM, RULE_SHA256

RULE_B: dict[str, Any] = {
    "adr": "088",
    "addendum": 1,
    "registered_on": "2026-12-29",
    "counts_from": REGISTERED_FROM,
    "adr088_rule_sha256": RULE_SHA256,
    "forecasts": "ADR 088's three versions, unchanged: same issue times, centres, sigma, open hours and target",
    "range": "centre x exp(+-half), half = sqrt((q_world x sigma)^2 x h + premium^2); h = open hours from issue to publication; "
    "nothing in it is learned after the registration",
    "q_world": 1.006,
    "premium": {"fit": 0.00553, "one": 0.00852, "half": 0.01253},
    "no_change_range": "half = q_hold x sigma x sqrt(H); H = open hours from the last rate to the target's publication; it is a "
    "narrower opponent than ADR 088's own range for no change",
    "q_hold": 1.196,
    "chosen_on": "data before 2026-12-29 only. q_world and q_hold: the 80% point of |error| / (sigma x sqrt(hours)) of world silver in "
    "rupees at 11:30 UTC, 548 dates from 2024-10-07 to 2026-12-28. premium: the 80% rank quantile of |y - beta x| over the 72 "
    "pairs of consecutive afternoon rates IBJA gives since 2026-08-28, for each version's beta (fit: 0.822)",
    "look": {
        "when": "ADR 088's one look, on the same first 20 dates; no look of its own",
        "p_max": "0.05 / 6 for every interval-score test of either range (three versions x two ranges); ADR 088's point test stays "
        "at 0.05 / 3",
        "second_range": {
            "coverage": [0.72, 0.88],
            "wilson": "the Wilson 95% interval of coverage x n over n dates contains 0.80",
            "width": "mean ln width at most 1.10 x the mean ln width of each of the two ranges for no change",
            "interval_score": "mean interval score (alpha 0.2, ln price) lower than that of each of the two ranges for no change, by "
            "ADR 088's one-sided test at p_max",
        },
        "first_range": "ADR 088's own gates as registered, and its interval-score p also at most 0.05 / 6",
        "promote": "a version needs ADR 088's point gate and at least one range that passes; of several versions the lowest mean "
        "absolute error is taken, and of its two ranges, if both pass, the one with the lower mean interval score. One "
        "version with one range at most",
        "adr088_result": "ADR 088's look is computed and published exactly as registered. This addendum can hold back its range (p "
        "between 0.05 / 6 and 0.05 / 3), never let it through",
    },
    "demotion": "ADR 088's, unchanged, for whichever range is shown",
    "no_changes": "no number here changes after this commit; later work needs a new registration on later dates",
}


def rule_hash(rule: dict[str, Any] | None = None) -> str:
    blob = json.dumps(RULE_B if rule is None else rule, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


RULE_B_SHA256 = "b0fa06c9d007c668f8ecd788b1c8fd66e2d77cf0cf7f5469f994f7a908fc071e"
