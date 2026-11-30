"""ADR 078 stage 1: the afternoon slot's rule is frozen, no looser than rule v7, and the module is inert."""

from __future__ import annotations

import copy
import json
from datetime import datetime
from pathlib import Path

import pytest
from ml import afternoon_slot as a
from ml import promotion

ROOT = Path(__file__).resolve().parent.parent
ADR = ROOT / "docs" / "adr" / "078-afternoon-window-hourly-challenger-design.md"
ADR076_CUTOFF = "2026-10-16T17:38:00Z"


def test_the_rule_hash_is_the_registered_one_and_appears_in_the_adr():
    assert a.rule_hash() == a.RULE_SHA256
    assert a.RULE_SHA256 in ADR.read_text(encoding="utf-8")


def test_changing_any_registered_value_changes_the_hash():
    for path, value in [
        (("beta",), 0.5),
        (("test", "min_gain"), 0.01),
        (("test", "alpha_challenger"), 0.05),
        (("test", "min_forward_days"), 10),
        (("variance_inflation_floor",), 1.5),
        (("calibration", "allowance"), 0.05),
        (("records", "counts_only_if_base_and_decision_after"), "2026-11-01T00:00:00Z"),
        (("promotion_blocked",), {}),
    ]:
        rule = copy.deepcopy(a.RULE)
        d = rule
        for k in path[:-1]:
            d = d[k]
        d[path[-1]] = value
        assert a.rule_hash(rule) != a.RULE_SHA256, path


def test_no_number_is_looser_than_rule_v7():
    v7, t = promotion.RULE, a.RULE["test"]
    assert t["min_gain"] >= v7["min_gain"]
    assert t["alpha_challenger"] <= v7["alpha"] / v7["family_size"]
    assert t["min_forward_days"] >= v7["min_forward_days"]
    assert t["horizon_days"] <= v7["horizon_days"] and t["horizon_unit"] == v7["horizon_unit"]
    assert t["hac_lags"] == v7["hac_lags"] and t["variance_floor_iid"] is v7["variance_floor_iid"]
    assert t["mix_sd"] == v7["mix_sd"]
    biggest = max(v7["variance_inflation_by_challenger"].values() or [0], default=0)
    assert a.RULE["variance_inflation_floor"] >= max(biggest, v7["variance_inflation"])
    g = a.RULE["gates"]
    assert g["coverage_nominal"] >= v7["coverage_nominal"]
    assert g["coverage_alpha"] <= v7["coverage_alpha"]
    assert a.RULE["calibration"]["allowance"] <= v7["alpha"] / v7["family_size"]
    assert a.CANDIDATE_ID in a.RULE["promotion_blocked"]  # blocked until calibrated


def test_registration_is_after_the_adr076_cutoff_and_the_calibration_sample_ends_at_it():
    assert a._parse(a.REGISTERED_FROM) > a._parse(ADR076_CUTOFF)
    assert ADR076_CUTOFF in a.RULE["calibration"]["sample"]


def _entry(base_at: str, logged_at: str, **kw) -> dict:
    e = {
        "logged_at": logged_at,
        "base_kind": "pm",
        "base_date": base_at[:10],
        "base_at": base_at,
        "base": 15000.0,
        "window": a.WINDOW,
        "target_kind": "am",
        "x_since_fix": 0.01,
        "target": 15100.0,
        "target_date": "2026-12-03",
    }
    return {**e, **kw}


B1 = "2026-12-02T10:05:00Z"


def test_one_fold_per_base_fix_from_its_latest_decision_with_the_hold_comparator():
    entries = [
        _entry(B1, "2026-12-02T10:30:00Z", x_since_fix=0.001),
        _entry(B1, "2026-12-02T13:30:00Z", x_since_fix=0.01),  # the latest decision wins
        _entry(B1, "2026-12-02T12:00:00Z", x_since_fix=-0.5),
    ]
    snapshot = copy.deepcopy(entries)
    (f,) = a.build_folds(entries)
    assert entries == snapshot  # the input is never modified
    assert f == {
        "d0": "2026-12-02",
        "pm0": 15000.0,
        "pm1": 15100.0,
        "ret": 0.01,
        "p_up": 1.0,
        "retro": False,
    }
    (h,) = a.hold_folds([f])
    assert h["ret"] == 0.0 and h["pm0"] == f["pm0"] and h["pm1"] == f["pm1"] and h["d0"] == f["d0"]
    assert "vol" not in f  # a pass-through has no fitted volatility (documented in the rule)


def test_forward_only_the_base_fix_and_the_decision_must_both_be_after_registration():
    before = "2026-11-30T10:05:00Z"
    entries = [
        _entry(before, "2026-12-02T10:30:00Z"),  # decision after, but its base fix was before
        _entry(B1, a.REGISTERED_FROM),  # a decision AT the instant is not after it
        _entry("2026-11-23T10:05:00Z", "2026-11-23T12:00:00Z"),  # a look fix (spent)
    ]
    assert a.build_folds(entries) == []


def test_unresolved_wrong_window_malformed_and_non_positive_entries_make_no_fold():
    t = "2026-12-02T13:30:00Z"
    entries = [
        _entry(B1, t, target=None),
        _entry(B1, t, window="after_us_close"),
        _entry(B1, t, target_kind="pm"),
        _entry(B1, t, base=0.0),
        _entry(B1, t, target=-1.0),
        _entry(B1, t, x_since_fix="x"),
        {"logged_at": t},
        _entry(B1, "garbage"),
    ]
    assert a.build_folds(entries) == []


def test_ret_is_beta_times_the_move_and_direction_follows_its_sign():
    up = a.build_folds([_entry(B1, "2026-12-02T13:30:00Z", x_since_fix=0.02)])[0]
    dn = a.build_folds([_entry(B1, "2026-12-02T13:30:00Z", x_since_fix=-0.02)])[0]
    flat = a.build_folds([_entry(B1, "2026-12-02T13:30:00Z", x_since_fix=0.0)])[0]
    assert (up["ret"], dn["ret"], flat["ret"]) == (a.BETA * 0.02, a.BETA * -0.02, 0.0)
    assert (up["p_up"], dn["p_up"], flat["p_up"]) == (1.0, 0.0, 0.5)


def test_folds_are_sorted_by_decision_day():
    e2 = _entry("2026-12-03T10:05:00Z", "2026-12-03T13:30:00Z")
    e1 = _entry(B1, "2026-12-02T13:30:00Z")
    assert [f["d0"] for f in a.build_folds([e2, e1])] == ["2026-12-02", "2026-12-03"]


def test_the_afternoon_champion_defaults_to_hold_and_fails_closed(tmp_path: Path):
    assert a.load_champion(tmp_path) == {"champion": "hold", "unreadable": False}  # no file
    p = tmp_path / a.CHAMPION_FILE
    p.write_text(json.dumps({"champion": "hourly_pm"}), encoding="utf-8")
    assert a.load_champion(tmp_path) == {"champion": "hourly_pm", "unreadable": False}
    for bad in ("{not json", json.dumps({"champion": "p3"}), json.dumps([1]), json.dumps({})):
        p.write_text(bad, encoding="utf-8")
        assert a.load_champion(tmp_path) == {"champion": "hold", "unreadable": True}, bad


def test_there_is_no_afternoon_champion_file_in_the_repo_so_nothing_is_live():
    assert not list((ROOT / "data").glob("champion_state_afternoon*"))


def test_the_live_forecast_modules_do_not_import_the_slot():
    for rel in ("ml/nextfix.py", "ml/inference.py", "ml/promotion.py", "ml/nextfix_intraday.py"):
        src = (ROOT / rel).read_text(encoding="utf-8")
        assert "afternoon_slot" not in src and "hourly_pm" not in src, rel


@pytest.mark.parametrize("ts", [a.REGISTERED_FROM, ADR076_CUTOFF])
def test_timestamps_parse(ts: str):
    assert isinstance(a._parse(ts), datetime)
