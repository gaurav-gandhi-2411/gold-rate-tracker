"""Unexplained-miss diagnosis on hand-built folds: the U term, the classification, the slot schedule."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from scripts import analysis_unexplained_misses as um


def _fc() -> tuple[pd.DataFrame, list[dict]]:
    # half 0.01. Fold A: missed because P3 under-reacted (U 0.012), W_post and R small -> "neither".
    # Fold B: missed by a world move after the decision (W_post 0.02) -> explained. Fold C: hit.
    rows = [
        {
            "d0": "2026-01-05",
            "regime": "calm",
            "hit": False,
            "half": 0.01,
            "y": 0.015,
            "w_pre": 0.014,
            "w_post": 0.0005,
            "r": 0.0005,
        },
        {
            "d0": "2026-01-06",
            "regime": "calm",
            "hit": False,
            "half": 0.01,
            "y": 0.021,
            "w_pre": 0.001,
            "w_post": 0.02,
            "r": 0.0,
        },
        {
            "d0": "2026-01-07",
            "regime": "calm",
            "hit": True,
            "half": 0.01,
            "y": 0.002,
            "w_pre": 0.002,
            "w_post": 0.0,
            "r": 0.0,
        },
    ]
    folds = [
        {"d0": "2026-01-05", "ret": 0.002},  # P3 forecast 0.002 against a pre-move of 0.014
        {"d0": "2026-01-06", "ret": 0.001},
        {"d0": "2026-01-07", "ret": 0.002},
    ]
    return pd.DataFrame(rows), folds


def test_u_is_the_pre_decision_move_P3_did_not_forecast() -> None:
    fc, folds = _fc()
    out = um.enrich(fc, folds, {})
    assert out.loc[0, "u"] == pytest.approx(0.012)
    assert out.loc[0, "e"] == pytest.approx(0.013)
    assert out.loc[0, "abs_e_over_half"] == pytest.approx(1.3)


def test_only_the_under_reaction_miss_is_unexplained_and_u_carries_it() -> None:
    fc, folds = _fc()
    s = um.summarise(um.enrich(fc, folds, {"2026-01-05": 0.5}))
    assert (s["misses"], s["neither"]) == (2, 1)
    row = s["table"][0]
    assert row["d0"] == "2026-01-05"
    assert row["lead_component"] == "U"
    assert row["U_alone_exceeds_half"] is True  # U 0.012 > half 0.01
    assert row["U_same_sign_as_e"] is True
    assert row["inputs_stale_h"] == 0.5
    assert s["neither_summary"]["U_alone_exceeds_half"] == 1


def test_calibration_slope_recovers_a_known_slope() -> None:
    ret = np.linspace(-0.02, 0.02, 40)
    y = 1.64 * ret
    got = um.calibration_slope(y, ret)
    assert got["slope_through_origin"] == pytest.approx(1.64)
    assert got["slope_with_intercept"] == pytest.approx(1.64)
    assert um.calibration_slope(y[:3], ret[:3]) == {"n": 3}


def test_the_6_to_10_hour_bucket_exists_only_for_the_am_target() -> None:
    """The schedule, not a bug: PM-target slots are 13.25, 5, 3 and 1 h before the fix."""
    sched = um.hours_to_fix_by_slot()
    assert sched["PM"] == [13.25, 5.0, 3.0, 1.0]
    assert sched["AM"] == [8.25, 5.5, 3.0, 1.0]
    assert [h for h in sched["PM"] if 6.0 < h <= 10.0] == []
    assert [h for h in sched["AM"] if 6.0 < h <= 10.0] == [8.25]
