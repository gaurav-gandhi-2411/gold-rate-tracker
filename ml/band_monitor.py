"""ml.band_monitor -- the live-only demotion monitor of a promoted ADR 082 band (GG's decision A2c).

ADR 082 demotes a band on a rolling 30-day window, so a bad band would be unprotected for its first 30
live days. GG decided on 2026-12-26 that it gets the same anytime-valid monitor as P3 (ADR 075), first
look at 10 live days. This is that monitor. One value per live day: the last band shown before that day's
fix. Either check demotes, at once and for good (the caller's state is sticky):

  coverage  ADR 075's e-process against the 80% target (``ml.live_monitor.coverage_evalue``), looked at
            every day from day 10. It demotes a band that is too narrow. For P3 this check only alerts,
            because P3 also has a point to lose; a band is nothing but its coverage and its width.
  width     mean width over all live days above 1.25x the replaced band's: ADR 082's own limit, applied
            from day 10 instead of day 30. A width does not depend on where the fix lands, so luck
            with outcomes cannot trip it; widths that vary from day to day still can.

The coverage threshold is SET BY SIMULATION (scripts/analysis_band_monitor.py, reports/
adr082_band_monitor/) on synthetic hits with a true coverage of exactly 80%, at ADR 075's 5%. Its
operating characteristics come from backtest origins whose fix came before the shadow was registered. No
shadow entry and no live band day was used. A third check, on the interval score against the replaced
band's, was tried and dropped before any live day because it cannot be calibrated (docs/adr/082,
"Interpretation 3"). This is the only check that can demote a band: ADR 082's 30-day check only alerts
(GG, 2026-12-27, ``ml.adr082_live.BAND_30D_RULE``).

``BAND_LIVE_RULE`` is frozen by its hash. A record that cannot be scored raises, and the caller then keeps
the replaced band (fail closed).
"""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any

BAND_LIVE_RULE: dict[str, Any] = {
    "version": 1,
    "unit": "one value per live day: the last band shown before that day's PM fix",
    "first_look_days": 10,
    "action": "demote on either check; sticky",
    "coverage_nominal": 0.80,
    "coverage_false_demotion_allowance": 0.05,  # over 180 live days, as ADR 075
    "coverage_threshold": 150.0,  # SET BY SIMULATION
    "coverage_first_look_days": 10,
    "coverage_prior_lo": 0.50,
    "coverage_prior_hi": 0.78,
    "coverage_prior_step": 0.02,
    "width_ratio_max": 1.25,  # ADR 082's RULE["promotion"]["demotion"]
}


def rule_sha256(rule: dict[str, Any] | None = None) -> str:
    blob = json.dumps(
        BAND_LIVE_RULE if rule is None else rule, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(blob.encode()).hexdigest()


def status(
    days: list[dict[str, float | None]], rule: dict[str, Any] = BAND_LIVE_RULE
) -> dict[str, Any]:
    """``days``: oldest first, each {"err", "half", "replaced_half"} in one unit (ln price or a fraction
    of the price). ``replaced_half`` None: no replaced band is known for that day; it counts for the
    coverage and not for the width. ``breach`` True means: demote the band. Raises on a value that cannot
    be scored."""
    from ml import live_monitor as lmon

    hits: list[bool] = []
    widths: list[tuple[float, float]] = []
    for d in days:
        err, half, rep = d["err"], d["half"], d["replaced_half"]
        if err is None or half is None or not math.isfinite(err) or not 0 < half < math.inf:
            raise ValueError("band live day that cannot be scored")
        if rep is not None:
            if not 0 < rep < math.inf:
                raise ValueError("band live day with an impossible replaced width")
            widths.append((half, rep))
        hits.append(bool(abs(err) <= half))
    n = len(hits)
    out: dict[str, Any] = {
        "rule_sha256": rule_sha256(rule),
        "n_live": n,
        "n_width": len(widths),
        "first_look_days": rule["first_look_days"],
        "coverage_breach": False,
        "width_breach": False,
        "breach": False,
    }
    if n < rule["first_look_days"]:
        return {**out, "reason": "too few live days"}
    e_value = lmon.coverage_evalue(hits, rule)
    out.update(
        coverage=round(sum(hits) / n, 3),
        e_value=round(e_value, 3),
        coverage_breach=bool(e_value >= rule["coverage_threshold"]),
    )
    if len(widths) >= rule["first_look_days"]:
        ratio = sum(h for h, _ in widths) / sum(r for _, r in widths)
        out.update(
            width_ratio=round(ratio, 3), width_breach=bool(ratio > rule["width_ratio_max"] + 1e-9)
        )
    out["breach"] = out["coverage_breach"] or out["width_breach"]
    return out
