"""scripts/analysis_range_coverage.py: the Wilson interval, one count per target rate, and the width."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import analysis_range_coverage as rc


def test_wilson_matches_a_known_value() -> None:
    lo, hi = rc.wilson(40, 49)
    assert lo == pytest.approx(0.6855, abs=1e-3)
    assert hi == pytest.approx(0.9001, abs=1e-3)


def test_a_target_rate_shared_by_two_days_counts_once() -> None:
    rows = [
        {
            "day": "2026-12-18",
            "target": "2026-12-21 pm",
            "hit": False,
            "width": 100.0,
            "base": 12000.0,
        },
        {
            "day": "2026-12-19",
            "target": "2026-12-21 pm",
            "hit": True,
            "width": 80.0,
            "base": 12000.0,
        },
        {
            "day": "2026-12-21",
            "target": "2026-12-22 pm",
            "hit": True,
            "width": 60.0,
            "base": 12000.0,
        },
    ]
    b = rc.window_block(rows)
    assert (b["live_days"], b["distinct_target_rates"], b["inside"]) == (3, 2, 2)
    assert b["mean_width_rs_per_g"] == 70.0
    assert b["target_inside_interval"] is True


def test_a_window_far_below_target_is_flagged() -> None:
    rows = [
        {"day": f"d{i}", "target": f"t{i}", "hit": i < 20, "width": 50.0, "base": 10000.0}
        for i in range(50)
    ]
    b = rc.window_block(rows)
    assert b["share_inside"] == 0.4
    assert b["target_inside_interval"] is False
