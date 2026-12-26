"""ml.band_monitor: the live-only demotion monitor of a promoted ADR 082 band (Interpretation 3)."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest
from ml import band_monitor as bm
from ml import live_monitor as lmon

ROOT = Path(__file__).resolve().parent.parent
FROZEN = "52f15ffd9a1c2069c72c1ffd77e30debeafcd13acc96f487c8825131602a564b"


def _days(hits: list[bool], half: float = 0.01, rep: float | None = 0.02) -> list[dict]:
    return [{"err": 0.0 if h else 0.03, "half": half, "replaced_half": rep} for h in hits]


def test_the_rule_is_frozen_and_recorded_in_the_adr() -> None:
    assert bm.rule_sha256() == FROZEN
    adr = (ROOT / "docs/adr/082-forward-shadow-of-p4-and-premium-aware-bands.md").read_text(
        encoding="utf-8"
    )
    assert FROZEN in adr


def test_the_numbers_come_from_the_committed_simulation() -> None:
    reports = sorted((ROOT / "reports/adr082_band_monitor").glob("run_*_frozen.json"))
    assert len(reports) == 1
    rep = json.loads(reports[0].read_text(encoding="utf-8"))
    assert rep["ok"] is True and rep["rule_sha256"] == FROZEN
    assert rep["calibration"]["threshold_chosen"] == bm.BAND_LIVE_RULE["coverage_threshold"]


def test_it_is_adr_075s_coverage_check_and_adr_082s_width_limit() -> None:
    for k, v in lmon.LIVE_RULE.items():
        if k.startswith("coverage_") and k in bm.BAND_LIVE_RULE:
            assert bm.BAND_LIVE_RULE[k] == v, k
    assert bm.BAND_LIVE_RULE["first_look_days"] == 10
    assert bm.BAND_LIVE_RULE["width_ratio_max"] == 1.25


def test_no_look_before_ten_live_days() -> None:
    assert bm.status(_days([False] * 9, half=0.05))["breach"] is False
    ten = bm.status(_days([False] * 10, half=0.02, rep=0.01))
    assert ten["coverage_breach"] and ten["width_breach"] and ten["breach"]


def test_a_band_at_its_target_passes_and_a_narrow_one_does_not() -> None:
    good = [i % 5 != 0 for i in range(180)]  # 80%
    assert not any(bm.status(_days(good[:n]))["breach"] for n in range(1, 181))
    poor = [i % 2 == 0 for i in range(60)]  # 50%
    first = next(n for n in range(1, 61) if bm.status(_days(poor[:n]))["breach"])
    assert 10 <= first < 30


def test_width_uses_only_days_with_a_known_replaced_band() -> None:
    hits = [True] * 12
    assert bm.status(_days(hits, half=0.026, rep=0.02))["width_breach"] is True
    assert bm.status(_days(hits, half=0.025, rep=0.02))["width_breach"] is False  # exactly 1.25
    unknown = bm.status(_days(hits, half=0.026, rep=None))
    assert unknown["breach"] is False and unknown["n_width"] == 0 and unknown["coverage"] == 1.0


@pytest.mark.parametrize(
    "bad",
    [{"err": math.nan}, {"err": None}, {"half": 0.0}, {"half": math.inf}, {"replaced_half": 0.0}],
)
def test_a_day_that_cannot_be_scored_raises(bad: dict) -> None:
    days = _days([True] * 12)
    days[3] = {**days[3], **bad}
    with pytest.raises(ValueError, match="band live day"):
        bm.status(days)


def test_a_miss_on_either_side_counts() -> None:
    days = [{"err": -0.03, "half": 0.01, "replaced_half": 0.02}] * 12
    assert bm.status(days)["coverage"] == 0.0 and bm.status(days)["breach"] is True


def test_a_band_that_is_too_wide_is_demoted_on_width_alone_and_not_before_ten_known_days() -> None:
    wide = {"err": 0.0, "half": 0.026, "replaced_half": 0.02}
    unknown = {**wide, "replaced_half": None}
    s = bm.status([wide] * 10)
    assert s["breach"] is True and s["coverage_breach"] is False
    nine = bm.status([unknown] * 3 + [wide] * 9)
    assert nine["n_live"] == 12 and nine["breach"] is False
