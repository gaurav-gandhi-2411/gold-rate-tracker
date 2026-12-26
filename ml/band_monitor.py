"""ml.band_monitor -- the live-only demotion monitor of a promoted ADR 082 band (GG's decision A2c).

ADR 082 demotes a band on a rolling 30-day window, so a bad band would be unprotected for its first 30
live days. GG decided on 2026-12-26 that it gets the same anytime-valid monitor as P3 (ADR 075), first
look at 10 live days. This is that monitor: ADR 075's own two statistics (``ml.live_monitor``,
``ml.promotion.cs_lower_bounds``), applied to a band. One value per live day: the last band shown before
that day's fix. Either check demotes, because a band is nothing but its coverage and its width:

  coverage  the e-process against the 80% target. Demotes a band that is too narrow.
  score     a one-sided confidence sequence on the mean of (interval score of the band - interval score
            of the band it replaced, both around the same centre). Demotes a band that is clearly worse
            than what it replaced, which includes one that is too wide to be useful.

Both are valid at every look. The two thresholds are SET BY SIMULATION, on backtest origins whose fix came
before the shadow was registered (scripts/analysis_band_monitor.py, reports/adr082_band_monitor/), each at
2.5% so that the pair stays within ADR 075's 5%. No shadow entry and no live band day was used. The 30-day
check of ADR 082 stays as an additional check (``ml.adr082_live.band_breach``).

``BAND_LIVE_RULE`` is frozen by its hash (docs/adr/082, "Interpretation 3"). A record that cannot be scored
raises, and the caller then keeps the replaced band (fail closed).
"""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any

import numpy as np

BAND_LIVE_RULE: dict[str, Any] = {
    "version": 1,
    "unit": "one value per live day: the last band shown before that day's PM fix",
    "first_look_days": 10,
    "nominal": 0.80,
    "action": "demote on either check; sticky",
    # score check: ADR 075's error check on the interval-score difference
    "score_alpha": 0.2,  # interval score of an 80% band: width + (2 / 0.2) x the miss distance
    "alpha": 0.05,
    "family_size": 1,
    "hac_lags": 4,
    "variance_floor_iid": True,
    "variance_inflation": 1.0,
    "mix_sd": 0.3,
    # coverage check: ADR 075's e-process
    "coverage_nominal": 0.80,
    "coverage_threshold": 1.0,
    "coverage_first_look_days": 10,
    "coverage_prior_lo": 0.50,
    "coverage_prior_hi": 0.78,
    "coverage_prior_step": 0.02,
    "false_demotion_allowance_per_check": 0.025,
}


def rule_sha256(rule: dict[str, Any] | None = None) -> str:
    blob = json.dumps(
        BAND_LIVE_RULE if rule is None else rule, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(blob.encode()).hexdigest()


def interval_score(err: float, half: float, alpha: float = 0.2) -> float:
    """Interval (Winkler) score of centre +/- half for a fix ``err`` away from the centre."""
    return 2.0 * half + (2.0 / alpha) * max(abs(err) - half, 0.0)


def status(days: list[dict[str, float]], rule: dict[str, Any] = BAND_LIVE_RULE) -> dict[str, Any]:
    """``days``: oldest first, each {"err", "half", "replaced_half"} in one unit (ln price or a fraction
    of the price). ``breach`` True means: demote the band. Raises on a value that cannot be scored."""
    from ml import live_monitor as lmon
    from ml import promotion

    vals = np.array([[d["err"], d["half"], d["replaced_half"]] for d in days], float).reshape(-1, 3)
    if not np.all(np.isfinite(vals)) or not np.all(vals[:, 1:] > 0):
        raise ValueError("band live day that cannot be scored")
    n = len(days)
    out: dict[str, Any] = {
        "rule_sha256": rule_sha256(rule),
        "n_live": n,
        "first_look_days": rule["first_look_days"],
        "coverage_breach": False,
        "score_breach": False,
        "breach": False,
    }
    if n < rule["first_look_days"]:
        return {**out, "reason": "too few live days"}
    hits = [bool(h) for h in np.abs(vals[:, 0]) <= vals[:, 1]]
    e_value = lmon.coverage_evalue(hits, rule)
    d = np.array(
        [
            interval_score(e, h, rule["score_alpha"]) - interval_score(e, r, rule["score_alpha"])
            for e, h, r in vals
        ]
    )
    lower = float(promotion.cs_lower_bounds(d, lmon.cs_rule(rule))[-1])  # nan: zero variance
    out.update(
        coverage=round(sum(hits) / n, 3),
        e_value=round(e_value, 3),
        mean_score_diff=float(d.mean()),
        score_lower_bound=None if math.isnan(lower) else lower,
        coverage_breach=bool(e_value >= rule["coverage_threshold"]),
        score_breach=bool(lower > 0.0),
    )
    out["breach"] = out["coverage_breach"] or out["score_breach"]
    return out
