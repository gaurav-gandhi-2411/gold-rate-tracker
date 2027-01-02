"""The P3 live diagnosis on invented records: its arithmetic, and that it never looks at P4's evenings."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
import pytest
from scripts import analysis_p3_live_diagnosis as dg

P4_FROM = datetime(2031, 3, 20, 18, tzinfo=UTC)


def _folds(n: int = 180, live: int = 60, seed: int = 42) -> list[dict]:
    rng = np.random.default_rng(seed)
    days = pd.bdate_range("2030-09-02", periods=n + 1)
    out = []
    for i in range(n):
        ret = float(rng.normal(0, 0.004))
        y = ret + float(rng.normal(0, 0.008))
        out.append(
            {
                "d0": str(days[i].date()),
                "d1": str(days[i + 1].date()),
                "pm0": 1000.0,
                "pm1": 1000.0 * math.exp(y),
                "ret": ret,
                "p_up": 0.6 if ret > 0 else 0.4,
                "vol": 0.01 + 0.0001 * (i % 7),
                "retro": i < n - live,
            }
        )
    return out


def _issues(folds: list[dict], hours: float = 1.0) -> dict:
    out = {}
    for f in folds:
        t = datetime.fromisoformat(f["d0"] + "T22:15:00+00:00") + timedelta(hours=hours)
        out[f["d0"]] = {"published_at": t.strftime("%Y-%m-%dT%H:%MZ"), "ret": f["ret"]}
    return out


@pytest.fixture(scope="module")
def made() -> tuple[dict, list[dict], list[datetime]]:
    folds = _folds()
    asked: list[datetime] = []

    def at(t: datetime) -> float:
        asked.append(t)
        return 100.0 + t.timestamp() % 977 / 977

    issues = _issues(folds)
    del issues[[f for f in folds if not f["retro"]][3]["d0"]]
    return dg.report(folds, issues, at, P4_FROM), folds, asked


def test_the_halves_are_the_first_28_and_the_next_27_live_days(made) -> None:
    rep, folds, _ = made
    live = [f for f in folds if not f["retro"]]
    h = rep["halves"]
    assert (h["all"]["n"], h["A"]["n"], h["B"]["n"]) == (55, 28, 27)
    assert (h["A"]["first"], h["B"]["first"]) == (live[0]["d0"], live[28]["d0"])
    miss = np.mean([abs(f["pm1"] - f["pm0"] * math.exp(f["ret"])) for f in live[:28]])
    assert h["A"]["miss"] == pytest.approx(miss, abs=0.06)
    diff = rep["difference"]["b_minus_a"]
    assert diff == pytest.approx(h["B"]["gain"]["mean"] - h["A"]["gain"]["mean"], abs=0.02)


def test_p4s_input_is_never_read_on_p4s_evenings(made) -> None:
    _, _, asked = made
    at_issue = [t for t in asked if (t.hour, t.minute) == (22, 15)]
    assert at_issue
    assert max(at_issue) < P4_FROM


def test_the_monitors_act_on_a_steady_loss_and_not_on_a_steady_gain() -> None:
    rng = np.random.default_rng(42)
    half = np.array(["A"] * 28 + ["B"] * 27)
    bad = pd.DataFrame({"gain": rng.normal(-40, 5, 55), "half": half})
    good = pd.DataFrame({"gain": rng.normal(40, 5, 55), "half": half})
    assert dg.time_to_act([], bad, 20)["either"]["within_20_more_days"] == 1.0
    assert dg.time_to_act([], good, 20)["either"]["within_120_more_days"] == 0.0


def test_mix_and_inside_add_up_to_the_difference(made) -> None:
    rep, _, _ = made
    for name in ("volatility", "size_forecast", "weekday", "to_next"):
        part = rep["slices"][name]["b_minus_a"]
        total = part["mix_of_days"] + part["inside_slices"]
        assert total == pytest.approx(rep["difference"]["b_minus_a"], abs=0.15), name


def test_a_day_without_a_published_forecast_is_named(made) -> None:
    rep, folds, _ = made
    live = [f for f in folds if not f["retro"]]
    pub = rep["as_published"]
    assert pub["counted_live_but_no_evening_forecast_published"] == [live[3]["d0"]]
    assert pub["days_with_other_sign"] == 0 and pub["mean_abs_gap_to_record_bp"] == 0


def test_the_report_holds_no_price(made) -> None:
    rep, folds, _ = made
    text = json.dumps(rep, default=str)
    assert all(f"{f['pm1']:.2f}" not in text for f in folds)
    assert json.loads(text)["monitor"]["rule_unchanged"] is True


def test_small_cells_show_only_their_count() -> None:
    df = pd.DataFrame({"err": [1.0, 2.0], "hold": [2.0, 3.0]})
    assert dg.score(df) == {"n": 2}


def test_a_changed_mean_is_found_and_a_steady_one_is_not() -> None:
    rng = np.random.default_rng(42)
    noise = rng.normal(0, 1, 55)
    jump = noise + np.where(np.arange(55) < 28, 2.0, -2.0)
    assert dg.change_point(jump)["p"] < 0.01
    assert abs(dg.change_point(jump)["best_split_after_day"] - 28) <= 2
    assert dg.change_point(noise)["p"] > 0.05


def test_the_slope_says_one_when_moves_come_through_in_full() -> None:
    x = np.random.default_rng(42).normal(0, 1, 60)
    assert dg.slope(x, x)["slope"] == 1.0
    assert dg.slope(1.5 * x, x)["ci95"] == [1.5, 1.5]


@pytest.mark.parametrize(
    ("hours", "label"),
    [(None, "4 not published"), (0.8, "1 under 1.5 h"), (2.0, "2 1.5 to 3 h"), (8.0, "3 over 3 h")],
)
def test_lateness_labels(hours: float | None, label: str) -> None:
    assert dg.late_label(hours) == label


def test_the_power_figure_matches_a_known_case() -> None:
    p = dg.p4_power(0.0, 110)  # no effect: it passes as often as the level says
    assert (p["pass_if_p_below_0.05"], p["pass_if_p_below_0.025"]) == (0.05, 0.03)
