"""ADR 086: the registration is frozen with a hash and its parameters equal the values in the ADR text."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
from ml import experiment_family_086 as ef

ROOT = Path(__file__).resolve().parent.parent
ADR = ROOT / "docs" / "adr" / "086-shop-price-estimate-when-the-laptop-is-off.md"
P = ef.RULE["params"]
TEXT = " ".join(ADR.read_text(encoding="utf-8").split())  # line breaks and indents do not matter


def test_the_rule_hash_is_the_registered_one_and_is_the_last_line_of_the_adr() -> None:
    assert ef.rule_hash() == ef.RULE_SHA256
    last = ADR.read_text(encoding="utf-8").strip().splitlines()[-1]
    assert ef.RULE_SHA256 in last and "experiment_family_086.RULE" in last
    assert ef.RULE_SHA256 == "5295913d37a29723c6d840a544bb392b02121d508ba477c248dea9212705a7e3"


def test_the_frame_and_markup_parameters_are_the_adr_values() -> None:
    assert ef.REGISTERED_FROM == "2026-12-21T00:00:00Z"
    assert P["stale_threshold_h"] == 8 and P["target_max_wait_h"] == 72
    assert "over 8 hours" in TEXT and "more than 72 hours later" in TEXT
    m = P["markup"]
    assert (m["half_life_pairs"], m["min_pairs"], m["pair_min_minutes_after_fix"]) == (10, 10, 30)
    assert "half-life 10 pairs" in TEXT and "at least 10 pairs" in TEXT
    assert "one pair per fix" in TEXT and "one pair per fix" in m["pair"]
    assert (
        "FIRST reading" in m["pair"] and "later readings in the same window are not pairs" in TEXT
    )
    assert "at least 30 minutes after that fix" in TEXT
    assert P["ibja"]["publish_utc"] == {"AM": [6, 30], "PM": [11, 30]}
    assert "06:30/11:30 UTC" in TEXT


def test_the_bar_and_beta_parameters_are_the_adr_values() -> None:
    assert P["beta"] == 0.5 and "^0.5" in TEXT
    b = P["bars"]
    assert b["tickers"] == {"gold_usd": "GC=F", "usd_inr": "INR=X"}
    assert (b["interval"], b["fetch_period"], b["max_stale_minutes"]) == ("1h", "7d", 180)
    assert "3-hour limit" in TEXT and "`M1` = `M0` for that entry" in TEXT


def test_the_tests_gate_and_descriptive_rules_are_the_adr_values() -> None:
    assert P["tests"]["bonferroni_alpha"] == 0.025 and "Bonferroni at 0.05/2 = 0.025" in TEXT
    assert P["tests"]["H1"] == "M1 vs B1" and P["tests"]["H2"] == "M0 vs B1"
    assert "lag 1" in P["tests"]["method"] and "horizon 2" in P["tests"]["method"]
    flags = P["tests"]["m1_flag_handling"]
    assert "'fetch_failed' are excluded from H1" in flags and "kept in H2" in flags
    assert "'no_bar_at_run' or 'no_bar_at_fix' stay in both" in flags
    assert "`fetch_failed`" in TEXT and "excluded from H1 and kept in H2" in TEXT
    g = P["success_gate"]
    assert g["min_episodes"] == 30 and g["hard_read_date"] == "2027-04-30"
    assert "n >= 30 episodes" in TEXT and "**2027-04-30**" in TEXT
    d = P["descriptive"]
    assert (d["band_quantile"], d["band_window"], d["band_min"]) == (0.8, 40, 20)
    assert "last 40 scored-able past entries, at least 20" in TEXT
    assert "8-12, 12-24, 24-48, over 48 h" in TEXT and "over 8 up to 12" in d["buckets_h"]


def test_the_reading_filter_is_registered() -> None:
    r = P["readings"]
    assert r["sources"] == [ef.TANISHQ_LIVE_SOURCE, "repository_dispatch"]
    assert "history backfill" in r["excluded"] and "history-backfill rows" in TEXT


def test_the_display_demotion_and_isolation_text_is_registered() -> None:
    assert "labelled as an estimate" in ef.RULE["display_if_pass"]
    assert "the age of the last real reading" in ef.RULE["display_if_pass"]
    assert "rolling 30 episodes" in ef.RULE["demotion"]
    assert "rolling 30 episodes' MAE above B1's" in TEXT
    assert "never on master" in ef.RULE["record"]
    assert "every 2 hours at :50" in ef.RULE["entries"]["rule"] and "every 2 hours at :50" in TEXT
    assert "scripts/run_kalman_shadow.py" in ef.RULE["kalman"]


@pytest.mark.parametrize(
    "path, value",
    [
        (("params", "stale_threshold_h"), 6),
        (("params", "target_max_wait_h"), 48),
        (("params", "beta"), 1.0),
        (("params", "markup", "half_life_pairs"), 20),
        (("params", "markup", "min_pairs"), 5),
        (("params", "markup", "pair_min_minutes_after_fix"), 15),
        (("params", "bars", "max_stale_minutes"), 60),
        (("params", "tests", "bonferroni_alpha"), 0.05),
        (("params", "success_gate", "min_episodes"), 20),
        (("params", "success_gate", "hard_read_date"), "2027-03-31"),
        (("params", "descriptive", "band_window"), 60),
        (("params", "readings", "sources"), ["x"]),
        (("registered_from",), "2026-12-01T00:00:00Z"),
        (("demotion",), "none"),
        (("display_if_pass",), "none"),
    ],
)
def test_changing_any_registered_value_changes_the_hash(
    path: tuple[str, ...], value: object
) -> None:
    changed = copy.deepcopy(ef.RULE)
    node = changed
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    assert ef.rule_hash(changed) != ef.RULE_SHA256
