"""ADR 079 stage 1: B1's rule is frozen with a hash, the promotion decision is correct, the module is inert."""

from __future__ import annotations

import copy
import subprocess
from pathlib import Path

import pytest
from ml import range_challengers as rc

ROOT = Path(__file__).resolve().parent.parent
ADR = ROOT / "docs" / "adr" / "079-range-challenger-b1-and-p4-preregistration.md"


def test_the_rule_hash_is_the_registered_one_and_appears_in_the_adr() -> None:
    assert rc.rule_hash() == rc.RULE_SHA256
    assert rc.RULE_SHA256 in ADR.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "path, value",
    [
        (("b1", "vol_fast_halflife_days"), 5),
        (("b1", "conformal_window_folds"), 30),
        (("evaluation", "shadow_min_days"), 10),
        (("promotion", "coverage_min"), 0.70),
        (("promotion", "coverage_max"), 0.90),
        (("promotion", "all_required"), False),
        (("promotion", "width_max_ratio"), 1.0),
        (("demotion_from_day_one", "after_promotion"), "never"),
    ],
)
def test_changing_any_registered_value_changes_the_hash(
    path: tuple[str, ...], value: object
) -> None:
    changed = copy.deepcopy(rc.RULE)
    node = changed
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    assert rc.rule_hash(changed) != rc.RULE_SHA256


def test_the_adr_text_matches_the_frozen_numbers() -> None:
    text = ADR.read_text(encoding="utf-8")
    assert "half-life 3 days" in text and "[0.72, 0.88]" in text
    assert "15 forward shadow days" in text and "2026-12-07T00:00Z" in text
    assert "[0.60, 0.95]" in text and "1.25x" in text
    assert rc.RULE["evaluation"]["shadow_min_days"] == 15
    assert rc.REGISTERED_FROM == "2026-12-07T00:00:00Z"


def _day(b1: float, cur: float, actual: float) -> dict:
    """One paired day; b1 and cur are the half-widths (fractions of the base fix), actual the move."""
    return {"lo_b1": -b1, "hi_b1": b1, "lo_cur": -cur, "hi_cur": cur, "actual": actual}


def _passing_record() -> list[dict]:
    # 20 days. B1 (+-0.0099) is narrower than the current band (+-0.0100). On 4 days the actual move
    # (0.00995) is just outside B1 and inside the current band: B1 coverage = 16/20 = 0.80.
    return [_day(0.0099, 0.0100, 0.00995 if i % 5 == 0 else 0.0) for i in range(20)]


def test_a_passing_record_promotes() -> None:
    r = rc.decide_promotion(_passing_record())
    assert r["coverage"] == pytest.approx(0.8)
    assert r["width_b1"] < r["width_cur"] and r["score_b1"] < r["score_cur"]
    assert r["promote"] is True and r["reasons"] == []


def test_too_few_paired_days_never_promote() -> None:
    r = rc.decide_promotion(_passing_record()[:14])
    assert r["promote"] is False and "only 14 paired days" in r["reasons"][0]


def test_a_band_more_than_ten_percent_wider_is_blocked_even_with_a_better_score() -> None:
    # B1 1.16x the current band (+-0.0116 vs +-0.0100); both miss 8 of 20 days by a wide margin, B1 by
    # less, so its Winkler score is lower (penalty slope 10 x 0.0016 x 0.4 days > the 0.0032 extra width)
    days = [_day(0.0116, 0.0100, 0.03 if i % 5 in (0, 1) else 0.0) for i in range(20)]
    r = rc.decide_promotion(days)
    assert r["score_b1"] < r["score_cur"]
    assert r["promote"] is False and any("mean width" in x for x in r["reasons"])


def test_amendment_1_a_band_up_to_ten_percent_wider_passes_the_width_test() -> None:
    # 1.08x wider: the original rule blocked this; the amended one does not. Coverage 0.80, score lower.
    days = [_day(0.0108, 0.0100, 0.0104 if i % 5 == 0 else 0.0) for i in range(20)]
    r = rc.decide_promotion(days)
    assert not any("mean width" in x for x in r["reasons"])
    assert r["coverage"] == pytest.approx(1.0)  # 0.0104 is inside +-0.0108
    assert r["width_b1"] == pytest.approx(1.08 * r["width_cur"])
    # exactly at the cap is accepted, just above is not
    at = [_day(0.0110, 0.0100, 0.0) for _ in range(20)]
    over = [_day(0.01101, 0.0100, 0.0) for _ in range(20)]
    assert not any("mean width" in x for x in rc.decide_promotion(at)["reasons"])
    assert any("mean width" in x for x in rc.decide_promotion(over)["reasons"])


def test_the_superseded_hash_is_recorded_and_differs() -> None:
    assert rc.SUPERSEDED_SHA256 != rc.RULE_SHA256
    assert rc.SUPERSEDED_SHA256 in ADR.read_text(encoding="utf-8")
    assert "Amendment 1" in ADR.read_text(encoding="utf-8")


def test_a_tie_is_not_an_improvement() -> None:
    # identical bands that both miss 4 of 20: same width, same score, coverage 0.80
    days = [_day(0.0100, 0.0100, 0.0105 if i % 5 == 0 else 0.0) for i in range(20)]
    r = rc.decide_promotion(days)
    assert r["promote"] is False and any("not lower" in x for x in r["reasons"])


def test_coverage_outside_the_band_and_a_wilson_interval_off_80_are_named() -> None:
    miss = [_day(0.0100, 0.0100, 0.05)] * 20
    r = rc.decide_promotion(miss)
    assert r["promote"] is False
    assert any("coverage 0.000" in x for x in r["reasons"]) and any(
        "Wilson" in x for x in r["reasons"]
    )
    never = [_day(0.0100, 0.0100, 0.0)] * 20
    r2 = rc.decide_promotion(never)
    assert r2["promote"] is False and any("coverage 1.000" in x for x in r2["reasons"])


def test_coverage_just_inside_the_edges_is_accepted_by_that_criterion() -> None:
    # 18 of 25 = 0.72 (edge, inclusive): no coverage reason (other criteria may still fail)
    days = [_day(0.0099, 0.0100, 0.00995 if i < 7 else 0.0) for i in range(25)]
    r = rc.decide_promotion(days)
    assert r["coverage"] == pytest.approx(0.72)
    assert not any("coverage 0.720" in x for x in r["reasons"])


def test_winkler_known_values() -> None:
    assert rc.winkler(-1.0, 1.0, 0.0) == 2.0
    assert rc.winkler(-1.0, 1.0, 1.5) == pytest.approx(2.0 + 10 * 0.5)  # 2 / 0.2 = 10
    assert rc.winkler(-1.0, 1.0, -3.0) == pytest.approx(2.0 + 10 * 2.0)


def test_a_day_counts_only_strictly_after_the_registration_instant() -> None:
    assert rc.counts_day("2026-12-07T00:00:01Z") is True
    assert rc.counts_day("2026-12-07T00:00:00Z") is False
    assert rc.counts_day("2026-12-06T23:59:59Z") is False


def test_the_module_is_inert_nothing_imports_it() -> None:
    out = subprocess.run(
        ["git", "grep", "-l", "range_challengers", "--", "*.py", "*.js", "*.yml"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.split()
    allowed = {"ml/range_challengers.py", "tests/test_adr079_range_challengers.py"}
    assert set(out) <= allowed, set(out) - allowed
