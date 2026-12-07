"""ADR 079 stage 1: the frozen rule for the range challenger B1 (and the P4 placeholder). INERT.

Nothing imports this module: no live path, no shadow job, no page. It carries the pre-registered
numbers and their SHA-256 so they cannot move after any forward day is scored, plus the pure
promotion decision, tested on synthetic pass and fail records. B1's band computation and the shadow
log are later PRs (ADR 079 "What this does not decide"); promotion of any band is a separate PR.

Band B1 = the current conformal band, with the volatility term replaced by max(slow vol, fast vol):
half-width = q * max(vol_slow, vol_fast) * pm0, where vol_slow is the existing EWMA (half-life 10
days) and vol_fast the same estimator with half-life 3 days, and q is the 80% quantile of
|error| / (max(vol_slow, vol_fast) * pm0) over the last 60 folds. Motivation: RANGE_DIAGNOSIS_2026-12
(5 of 7 folds from 2026-11-17 to 2026-11-26 missed while the slow vol and q had not yet risen).
"""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any

CANDIDATE_ID = "b1_fast_vol"
REGISTERED_FROM = "2026-12-07T00:00:00Z"  # a day counts only if its decision is strictly after this

RULE: dict[str, Any] = {
    "adr": "079",
    "amendment": 1,
    "b1": {
        "id": CANDIDATE_ID,
        "vol_slow_halflife_days": 10,
        "vol_fast_halflife_days": 3,
        "vol_used": "max(vol_slow, vol_fast)",
        "conformal_window_folds": 60,
        "min_conformal_folds": 20,
        "nominal": 0.80,
        "inputs": "past fix-to-fix log moves only; no data after the decision instant",
    },
    "evaluation": {
        "backtest": "rolling-origin over every fold with a band, same folds and same current-band definition "
        "as docs/analysis/RANGE_DIAGNOSIS_2026-12.md; reported, never used to change this rule",
        "shadow_min_days": 15,
        "shadow_days_definition": "live decision days strictly after REGISTERED_FROM on which both bands were recorded",
        "paired": "current band and B1 on the same days",
    },
    "promotion": {
        "coverage_min": 0.72,
        "coverage_max": 0.88,
        "coverage_ci": "Wilson 95% interval of B1's hit rate must contain 0.80",
        "width": "mean width of B1 at most 1.10x the mean width of the current band on the same days (amendment 1)",
        "width_max_ratio": 1.10,
        "interval_score": "mean Winkler interval score at alpha 0.2 strictly lower than the current band's",
        "all_required": True,
        "if_not_met": "B1 stays a shadow; the rule is never loosened and no number here is revisited",
    },
    "demotion_from_day_one": {
        "after_promotion": "if B1's rolling 30-day coverage leaves [0.60, 0.95] or its mean width exceeds "
        "1.25x the old band's on the same days, the previous band is restored automatically",
    },
    "p4": {
        "status": "design registered, numbers NOT frozen",
        "definition": "P3 plus fresher inputs from free sources only, behind a leak guard (no input dated "
        "after the decision instant)",
        "numbers_frozen_when": "its own stage-1 PR, with its own hash, before any forward day of P4 is scored",
        "live_path": "only through rule v7 against P3, in its own PR with its own verifier",
    },
    "live_path": "a separate PR with its own verifier; B1 goes live only through the promotion rule above",
    "final": "no amendment before the first shadow evaluation",
}


def rule_hash(rule: dict[str, Any] | None = None) -> str:
    blob = json.dumps(RULE if rule is None else rule, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


# Amendment 1 (2026-12-06, before any B1 forward day exists): the width criterion moved from "no larger" to
# "at most 1.10x". The original registration's hash is kept so the history is checkable.
SUPERSEDED_SHA256 = "42c1a5176a815a9a2e2f4f51c16ef2d8c26d7e801f134bc6ad2c2a0ef491d122"
RULE_SHA256 = "0ac51a2d8af67e68956cbba5d6505a5ae13ee8b80395b29449915fcef7b94251"


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def winkler(lo: float, hi: float, actual: float, alpha: float = 0.2) -> float:
    """Winkler interval score: width plus (2 / alpha) times the distance outside the interval."""
    miss = max(lo - actual, 0.0) + max(actual - hi, 0.0)
    return (hi - lo) + (2.0 / alpha) * miss


def decide_promotion(days: list[dict[str, Any]]) -> dict[str, Any]:
    """Pure promotion decision from paired shadow days.

    Each day: ``lo_cur, hi_cur, lo_b1, hi_b1`` (any common unit, e.g. fractions of the base fix) and
    ``actual`` in the same unit. Every criterion must hold; the reasons list says which did not.
    """
    r = RULE["promotion"]
    n = len(days)
    out: dict[str, Any] = {"n": n, "promote": False, "reasons": []}
    if n < RULE["evaluation"]["shadow_min_days"]:
        out["reasons"].append(
            f"only {n} paired days, {RULE['evaluation']['shadow_min_days']} required"
        )
        return out
    hits = sum(1 for d in days if d["lo_b1"] <= d["actual"] <= d["hi_b1"])
    cov = hits / n
    lo, hi = wilson(hits, n)
    w_b1 = sum(d["hi_b1"] - d["lo_b1"] for d in days) / n
    w_cur = sum(d["hi_cur"] - d["lo_cur"] for d in days) / n
    s_b1 = sum(winkler(d["lo_b1"], d["hi_b1"], d["actual"]) for d in days) / n
    s_cur = sum(winkler(d["lo_cur"], d["hi_cur"], d["actual"]) for d in days) / n
    out.update(
        coverage=cov,
        wilson=(lo, hi),
        width_b1=w_b1,
        width_cur=w_cur,
        score_b1=s_b1,
        score_cur=s_cur,
    )
    if not (r["coverage_min"] <= cov <= r["coverage_max"]):
        out["reasons"].append(
            f"coverage {cov:.3f} outside [{r['coverage_min']}, {r['coverage_max']}]"
        )
    if not (lo <= 0.80 <= hi):
        out["reasons"].append(f"Wilson interval [{lo:.3f}, {hi:.3f}] does not contain 0.80")
    cap = r["width_max_ratio"]
    if not (w_b1 <= cap * w_cur):
        out["reasons"].append(
            f"mean width {w_b1:.4f} exceeds {cap}x the current band's {w_cur:.4f}"
        )
    if not (s_b1 < s_cur):
        out["reasons"].append(
            f"interval score {s_b1:.4f} is not lower than the current band's {s_cur:.4f}"
        )
    out["promote"] = not out["reasons"]
    return out


def counts_day(decision_instant: str) -> bool:
    """A day counts only if its decision is strictly after REGISTERED_FROM (ISO UTC strings compare)."""
    return decision_instant > REGISTERED_FROM
