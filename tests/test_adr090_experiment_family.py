"""ADR 090: the registration is frozen with a hash, equals its ADR's text, and says that past days cannot count."""

from __future__ import annotations

import copy
import inspect
from pathlib import Path

import pandas as pd
import pytest
from ml import calibration, nextfix
from ml import experiment_family_090 as ef

ROOT = Path(__file__).resolve().parent.parent
ADR = ROOT / "docs" / "adr" / "090-tanishqs-last-rate-moved-by-malabars-change.md"
TEXT = " ".join(ADR.read_text(encoding="utf-8").replace("**", "").split())
P = ef.RULE["params"]


def test_the_rule_hash_is_the_registered_one_and_closes_the_adr() -> None:
    assert ef.rule_hash() == ef.RULE_SHA256
    assert ef.RULE_SHA256 in ADR.read_text(encoding="utf-8").strip().splitlines()[-1]


def test_it_says_the_candidate_was_found_afterwards_and_past_days_cannot_count() -> None:
    assert "after its first results were seen" in ef.RULE["post_hoc"]
    assert "no day before registered_from counts" in ef.RULE["post_hoc"]
    assert ef.REGISTERED_FROM == ef.RULE["registered_from"] == "2027-01-02T00:00:00Z"
    assert "found after the fact" in TEXT and "No day before 2027-01-02 can count" in TEXT


def test_the_numbers_are_the_adrs() -> None:
    assert P["ages_h"] == [12, 24, 48, 72] and "12, 24, 48 and 72 hours are hidden" in TEXT
    assert (P["real_gap_h"], P["settle_h"], P["wait_max_days"]) == (12, 48, 5)
    assert "at least 48 hours after" in TEXT and "after 5 days without them" in TEXT
    assert P["malabar"]["max_age_h"] == 24 and "at most 24 hours old" in TEXT
    look = ef.RULE["look"]
    assert (look["min_days"], look["min_real_episodes"]) == (120, 20)
    assert "120 counted days and 20 real stale episodes" in TEXT
    assert look["hard_date"] == "2027-07-31" and "by 2027-07-31" in TEXT
    assert ef.RULE["primary"]["alpha"] == 0.05 and "p is below 0.05" in TEXT
    assert "h = 4" in ef.RULE["primary"]["test"] and "h = 4 days" in TEXT
    assert "1.10 x" in ef.RULE["pass"]["all_of"][2] and "at most 1.10 times" in TEXT
    assert len(ef.RULE["pass"]["all_of"]) == 3
    assert "last 30 counted days" in ef.RULE["demotion"] and "last 30 counted days" in TEXT


def test_pass_fail_and_approval_are_registered() -> None:
    assert "pre-approved this on 2026-12-31" in ef.RULE["if_it_passes"]
    assert "at least 12 h old" in ef.RULE["if_it_passes"] and "at least 12 hours old" in TEXT
    assert "config/retailers.json" in ef.RULE["if_it_passes"]
    assert "final until a new registration" in ef.RULE["if_it_fails"]


def test_the_comparators_parameters_are_the_live_calibrations() -> None:
    """The comparator is the page's own estimate; a changed calibration would change the test in silence."""
    c = P["calibration"]
    sig = inspect.signature(calibration.fit_calibration).parameters
    assert sig["half_life"].default == c["half_life"]
    assert sig["huber_epsilon"].default == c["huber_epsilon"]
    assert c["min_pairs"] == calibration._MIN_FIT_OBSERVATIONS
    publish = P["ibja"]["publish_utc"]
    assert publish == {
        "AM": list(nextfix.IBJA_AM_PUBLISH_UTC),
        "PM": list(nextfix.IBJA_PM_PUBLISH_UTC),
    }


def test_the_comparators_line_on_fixed_rates_is_the_registered_one() -> None:
    """Any change to the fit, ours or the library's, shows here before it moves the comparator."""
    days = [f"{d:%Y-%m-%d}" for d in pd.date_range("2026-01-01", periods=45)]
    x = [100.0 + (i * 7) % 11 + i / 5 for i in range(45)]
    y = [1.04 * v + 3 + ((i * 5) % 7 - 3) / 2 + (25 if i == 30 else 0) for i, v in enumerate(x)]
    p = calibration.fit_calibration(
        pd.DataFrame({"date": days, "pm_916": [10 * v for v in x]}),
        pd.DataFrame({"date": days, "22k": y}),
        run_oos_validation=False,
    )
    assert (p.slope, p.intercept) == pytest.approx((1.04325, 2.6976), abs=1e-3)


@pytest.mark.parametrize(
    "path, value",
    [
        (("registered_from",), "2026-12-01T00:00:00Z"),
        (("params", "ages_h"), [24]),
        (("params", "malabar", "max_age_h"), 48),
        (("primary", "alpha"), 0.1),
        (("look", "min_days"), 60),
        (("look", "min_real_episodes"), 5),
        (("look", "hard_date"), "2028-01-01"),
        (("pass", "all_of"), []),
        (("candidate",), "x"),
        (("comparator",), "x"),
        (("demotion",), "none"),
    ],
)
def test_any_change_to_a_registered_term_changes_the_hash(
    path: tuple[str, ...], value: object
) -> None:
    rule = copy.deepcopy(ef.RULE)
    node = rule
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    assert ef.rule_hash(rule) != ef.RULE_SHA256
