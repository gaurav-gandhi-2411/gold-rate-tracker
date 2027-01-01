"""The power simulation for P4's look: the same test as the look, and no day after the registration."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
import pytest
from scripts import analysis_p4_power as pw
from scripts import look_adr082 as lk


@pytest.mark.parametrize("n", [20, 30, 40, 60])
def test_the_simulated_test_is_the_looks_own_test(n: int) -> None:
    d = np.random.default_rng(42).normal(0.1, 1, (25, n))
    want = [lk.dm_one_sided(row)["p"] for row in d]
    assert np.allclose(pw.p_values(d), want)


def test_the_correction_over_the_two_windows_is_the_looks_own() -> None:
    ps = np.random.default_rng(42).uniform(0, 0.1, (200, 2))
    got = pw.passes(ps[:, 0], ps[:, 1])
    for p, g in zip(ps, got, strict=True):
        want = lk.bh_reject(dict(zip(pw.WINDOWS, p, strict=True)))
        assert [want[w] for w in pw.WINDOWS] == list(g)


def test_a_missing_p_value_never_passes() -> None:
    assert pw.passes(np.array([np.nan]), np.array([0.04])).tolist() == [[False, False]]


def test_more_days_help_a_real_edge_and_not_a_missing_one() -> None:
    d = np.random.default_rng(42).normal(0, 1, (150, 2))
    real = [pw.simulate(d, (0.3, 0.3), n, paths=2000)["after_us_close"] for n in (20, 60)]
    none = [pw.simulate(d, (0.0, 0.0), n, paths=2000)["either"] for n in (20, 60)]
    assert real[1] > real[0] + 0.2
    assert max(none) < 0.09


def test_the_choice_follows_the_fixed_rule() -> None:
    assert pw.choose({20: 0.3, 40: 0.81, 60: 0.95}) == (40, True)
    assert pw.choose({20: 0.3, 40: 0.5, 60: 0.7}) == (60, False)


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
