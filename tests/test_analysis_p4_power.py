"""The power simulation for P4's look: the same test as the look, and no day after the registration."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
import pytest
from scripts import analysis_p4_power as pw
from scripts import look_adr082 as lk


@pytest.mark.parametrize("n", [60, 100, 150])
def test_the_simulated_test_is_the_looks_own_test(n: int) -> None:
    d = np.random.default_rng(42).normal(0.1, 1, (25, n))
    want = [lk.dm_one_sided(row)["p"] for row in d]
    assert np.allclose(pw.p_values(d), want)


def test_the_simulated_looks_are_the_registered_ones() -> None:
    """Path by path against look_adr082.p4_passes, called as the runner calls it: open windows only."""
    rng = np.random.default_rng(42)
    ps = rng.uniform(0, 0.03, (400, 3, 2)) * np.array([0.1, 0.7, 2.0])[None, :, None]
    ps[:20, :, 0] = np.nan
    got = pw.sequential(
        [ps[:, k, 0] for k in range(3)],
        [ps[:, k, 1] for k in range(3)],
        [lk.P4_BOUNDS[n] for n in lk.P4_LOOKS],
    )
    for path, at in zip(ps, got, strict=True):
        won = dict.fromkeys(pw.WINDOWS, 0)
        for k, need in enumerate(lk.P4_LOOKS):
            left = {w: path[k][i] for i, w in enumerate(pw.WINDOWS) if not won[w]}
            for w in lk.p4_passes(left, need) if left else []:
                won[w] = k + 1
        assert list(won.values()) == list(at)
    assert {0, 1, 2, 3} <= set(got.ravel())


def test_more_days_help_a_real_edge_and_looking_three_times_does_not_help_a_missing_one() -> None:
    d = np.random.default_rng(42).normal(0, 1, (150, 2))
    real = pw.simulate(d, (0.3, 0.3), paths=4000)["after_us_close"]
    none = pw.simulate(d, (0.0, 0.0), paths=4000)["either"]
    assert real["60"] < real["100"] < real["150"] and real["150"] > 0.85
    assert none["150"] < 0.065  # 5% plus the noise of 4000 paths and of one sample


def test_one_case_above_the_nominal_level_stops_the_merge() -> None:
    assert pw.may_merge({"a": 0.05, "b": 0.01})
    assert not pw.may_merge({"a": 0.0501, "b": 0.01}) and not pw.may_merge({})


def test_only_rates_before_the_registration_count_and_each_goes_to_its_window() -> None:
    day = pd.Timestamp("2026-12-11")
    late = pd.Timestamp("2026-12-14")

    def ev(d: pd.Timestamp, kind: str, v: float) -> tuple:
        h, m = (6, 30) if kind == "am" else (11, 30)
        return (datetime(d.year, d.month, d.day, h, m, tzinfo=UTC), kind, d, v)

    events = [
        ev(day - timedelta(days=1), "pm", 100.0),
        ev(day, "am", 101.0),
        ev(day, "pm", 103.0),
        ev(late, "pm", 104.0),
    ]

    def row(d: pd.Timestamp, slot: int, t: datetime, pl: float, pf: float) -> dict:
        ft = datetime(d.year, d.month, d.day, 11, 30, tzinfo=UTC).timestamp()
        base = {"fix": "PM", "slot": slot, "t": t.timestamp(), "ft": ft, "d": d}
        return base | {"pl": pl, "pf": pf, "beta": 1.0, "wpre": 0.01}

    rows = [
        row(day, 0, datetime(2026, 12, 10, 22, 15, tzinfo=UTC), 100.0, 103.0),
        row(day, 1, datetime(2026, 12, 11, 8, 30, tzinfo=UTC), 101.0, 103.0),
        row(late, 0, datetime(2026, 12, 13, 22, 15, tzinfo=UTC), 103.0, 104.0),
    ]
    got = pw.day_differences(rows, events, {"2026-12-11": math.log(100.0), "2026-12-14": 0.0})
    assert list(got["after_us_close"]) == list(got["after_morning_rate"]) == ["2026-12-11"]
    assert got["after_us_close"]["2026-12-11"] == pytest.approx(0.01)
    assert got["after_morning_rate"]["2026-12-11"] == pytest.approx(0.005)


def test_the_stress_cases_show_the_size_problem_and_the_calibrated_boundaries_fix_it(monkeypatch):
    monkeypatch.setattr(pw, "STRESS_PATHS", 20_000)
    d = np.random.default_rng(1).standard_normal((147, 2))
    rho = {"strong": (0.5, 0.5)}
    look = pw.stress(d, rho, pw.P4_BOUNDS)
    cal = pw.stress(d, rho, pw.CALIBRATED)
    assert look["normal days, windows independent"] > 0.053
    assert cal["normal days, windows independent"] < 0.054
    assert all(cal[k] <= look[k] for k in look)
    assert look["normal days, dependence strong"] > look["normal days"]
    assert all(
        c <= o for m in pw.P4_LOOKS for c, o in zip(pw.CALIBRATED[m], pw.P4_BOUNDS[m], strict=True)
    )


def test_shape_measures_skew_and_dependence():
    rng = np.random.default_rng(2)
    z = rng.standard_normal(4000)
    y = z.copy()
    for t in range(1, len(y)):
        y[t] += 0.5 * y[t - 1]
    assert pw.shape(y)["autocorrelation_days_1_to_5"][0] == pytest.approx(0.5, abs=0.05)
    assert pw.shape(np.exp(z))["skew"] > 2 and abs(pw.shape(z)["skew"]) < 0.2


def test_one_window_uses_the_strict_set_solved_for_one_series_and_counts_the_first_pass():
    assert {n: pw.STRICT[n][1] for n in pw.P4_LOOKS} == pw.SINGLE
    p = [
        np.array(v)
        for v in ([0.0002, 0.5, 0.5, np.nan], [0.9, 0.006, 0.9, 0.9], [0.9, 0.9, 0.03, 0.02])
    ]
    assert list(pw.first_pass(p, pw.SINGLE)) == [1, 2, 0, 3]


def test_one_window_report_adopts_only_when_every_case_is_within_the_limit(monkeypatch):
    monkeypatch.setattr(pw, "PATHS", 10_000)
    monkeypatch.setattr(pw, "PRECISE", 10_000)
    x = np.random.default_rng(3).normal(0.25, 1, 147)
    out = pw.single_window(x)
    worst = max(v["150"] for v in out["false_passes_by_look"].values())
    assert len(out["false_passes_by_look"]) == 8 and out["highest_false_pass_rate"] == worst
    assert out["adopt"] is (worst <= pw.NOMINAL) and worst < 0.07
    power = out["power_by_look"]["blocks of 1"]
    half = out["power_by_look_half_the_effect"]["blocks of 1"]
    assert power["60"] < power["100"] < power["150"] and half["150"] < power["150"]
    monkeypatch.setattr(pw, "SINGLE", {60: 0.05, 100: 0.05, 150: 0.05})
    assert pw.single_window(x)["adopt"] is False
