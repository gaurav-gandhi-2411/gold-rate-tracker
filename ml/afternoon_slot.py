"""ml.afternoon_slot -- ADR 078: the afternoon-window slot and its challenger ``hourly_pm``, registered, frozen, inert.

Registration and the record builder only. Nothing here reaches the page, forecast.json, any champion
file or any existing record: no module imports it (tests/test_adr078_afternoon_slot.py and the ADR 076
effect guard pin that), so the live forecast cannot change because of it.

``ml.nextfix_intraday`` already logs the beta 1.0 forecast of every decision on the shadow log, so no new
data is produced. This module freezes WHICH base fixes may ever count (forward only: the 21 look fixes
of ADR 076 chose the window and are spent), WHAT will be asked of them (``RULE``, hashed before any forward
fixture exists) and builds one fold per base fix from entries handed to it. It computes no error, no
effect, no interval and no p-value: a fold carries the forecast (``ret``) and the later published fix
(``pm1``), and loss = |pm1 - pm0 * exp(ret)| is taken by ``ml.promotion`` when a registered look runs.

Honest limit: the shadow log keeps 120 days (``SHADOW_KEEP_DAYS``) and the rule's horizon is 180 decision
days, so the folds must be persisted (encrypted, like the shadow log) by a later PR before about
2027-03-30; the first look needs only 20 base fixes (about 30 days).
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

CANDIDATE_ID = "hourly_pm"
HOLD_ID = "hold"
SLOT = "afternoon"
WINDOW = "after_afternoon_rate"
BETA = 1.0
CHAMPION_FILE = "champion_state_afternoon.json"
SLOTS_VALID = (HOLD_ID, CANDIDATE_ID)
# Strictly later than the merge of the PR that carries this module (a test checks it is after the
# ADR 076 cut-off; the merge time is checked after the merge and reported). A fold counts only when
# BOTH its base fix and its decision are strictly after it.
REGISTERED_FROM = "2026-12-01T00:00:00Z"
ADR076_LOOK_FIXES_SPENT = (
    "every base fix of the ADR 076 look (21 fixes for this window) and all earlier ones"
)

RULE: dict[str, Any] = {
    "version": 1,
    "id": CANDIDATE_ID,
    "adr": "078",
    "slot": SLOT,
    "window": WINDOW,
    "beta": BETA,
    "forecast": "next AM fix = PM fix x exp(beta x ln(G(now) / G(PM fix))); nothing fitted",
    "comparator": "hold_latest_fix_pm_to_am (loss with ret = 0)",
    "records": {
        "one_fold_per_base_fix": True,
        "decision": "the base fix's latest decision before the US close",
        "counts_only_if_base_and_decision_after": REGISTERED_FROM,
        "never_counts": ADR076_LOOK_FIXES_SPENT,
        "fold_fields": ["d0", "pm0", "pm1", "ret", "p_up", "retro"],
        "no_vol_field": "a pass-through has no fitted volatility; its range comes from the live PR",
    },
    "test": {
        "loss": "|pm1 - pm0 * exp(ret)|",
        "design": "one-sided normal-mixture confidence sequence on e = (1 - min_gain) * loss_hold - loss_hourly_pm",
        "min_gain": 0.05,
        "family_alpha": 0.05,
        "family_size_for_this_slot": 4,
        "alpha_challenger": 0.0125,
        "alpha_note": "family alpha 0.05 over the 3 daily challengers plus this one; stricter than "
        "ADR 078's 0.025 and than rule v7's 0.05 / 3 per challenger",
        "mix_sd": 0.3,
        "hac_lags": 4,
        "variance_floor_iid": True,
        "min_forward_days": 20,
        "horizon_days": 180,
        "horizon_unit": "decision_days",
    },
    "variance_inflation_floor": 3.0,
    "variance_inflation_note": "the largest value in rule v7; the calibrated value may only raise it",
    "calibration": {
        "required_before": "the first look and before the candidate can be promoted",
        "sample": "ADR 066 backtest, replayed afternoon-window decisions, one per base fix, target "
        "published at or before 2026-10-16T17:38:00Z (the ADR 076 cut-off); no later entry is used",
        "procedure": "ADR 072 Amendment 5 round 2: smallest inflation on a 0.25 grid from the floor "
        "up to 8 whose boundary wrongful-promotion rate is at most the allowance on every calibration "
        "resampler (circular blocks 10, 20, 30, 40, 60; stationary bootstrap mean 20; AR(1) 0.2 to 0.5; "
        "seed 42; 10000 paths of 180 decision days), then held-out proof (circular block 25 seed 11; "
        "stationary mean 30 seed 12; AR(1) 0.25, 0.35, 0.45 seed 13)",
        "allowance": 0.0125,
        "held_out_pass": "point rate at most the allowance and upper 95% Wilson bound at most allowance + 0.01",
        "if_sample_too_small": "the candidate stays blocked; the rule is never loosened",
    },
    "gates": {
        "coverage_nominal": 0.80,
        "coverage_alpha": 0.05,
        "direction_rule": "candidate direction hit-rate >= hold's on the same days",
    },
    "promotion_blocked": {CANDIDATE_ID: "size calibration not yet run (ADR 078 point 6)"},
    "live_path": "a separate PR with its own verifier; live only via rule v7 against the afternoon champion",
    "final": "no amendment before the first look",
}


def rule_hash(rule: dict[str, Any] | None = None) -> str:
    blob = json.dumps(RULE if rule is None else rule, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


RULE_SHA256 = "ed4ff33d2862f4c3949d611a00da6bc4533dddc5e66ac5f763d5a612dfff0612"


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(UTC)


def load_champion(data_dir: Path) -> dict[str, Any]:
    """Who holds the afternoon slot. A missing file means ``hold`` (today's behaviour, byte for byte);
    an unreadable file or an unknown id fails closed to ``hold`` and says so."""
    path = data_dir / CHAMPION_FILE
    if not path.exists():
        return {"champion": HOLD_ID, "unreadable": False}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"champion": HOLD_ID, "unreadable": True}
    cid = data.get("champion") if isinstance(data, dict) else None
    if cid not in SLOTS_VALID:
        return {"champion": HOLD_ID, "unreadable": True}
    return {"champion": cid, "unreadable": False}


def _positive(*xs: Any) -> bool:
    return all(isinstance(x, int | float) and x > 0 for x in xs)


def build_folds(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One fold per base fix from shadow entries: the base fix's latest afternoon-window decision that is
    resolved, with its base fix and decision both strictly after the registration instant.
    Computes no error or effect; the input is not modified."""
    start = _parse(REGISTERED_FROM)
    latest: dict[str, dict[str, Any]] = {}
    for e in entries:
        try:
            if e.get("window") != WINDOW or e.get("target") is None or e.get("target_kind") != "am":
                continue
            if _parse(str(e["logged_at"])) <= start or _parse(str(e["base_at"])) <= start:
                continue
            if not _positive(e["base"], e["target"]) or not isinstance(
                e["x_since_fix"], int | float
            ):
                continue
            key = str(e["base_at"])
        except (KeyError, TypeError, ValueError):
            continue  # a malformed entry is no record; it is never repaired or guessed
        if key not in latest or str(e["logged_at"]) > str(latest[key]["logged_at"]):
            latest[key] = e
    folds = []
    for e in latest.values():
        ret = BETA * float(e["x_since_fix"])
        folds.append(
            {
                "d0": str(e["base_date"]),
                "pm0": float(e["base"]),
                "pm1": float(e["target"]),
                "ret": ret,
                "p_up": 1.0 if ret > 0 else (0.0 if ret < 0 else 0.5),
                "retro": False,
            }
        )
    return sorted(folds, key=lambda f: f["d0"])


def hold_folds(folds: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The comparator's folds: the same rows with ret = 0 (holding the PM fix)."""
    return [{**f, "ret": 0.0, "p_up": 0.5} for f in folds]
