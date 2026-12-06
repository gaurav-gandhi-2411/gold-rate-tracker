"""ADR 080 point-model backtest: causality, resolved-only k, slots and tests on synthetic data (no network)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
import pytest
from scripts import analysis_point_models as apm


def _daily_inputs(n: int = 260, seed: int = 42) -> pd.DataFrame:
    from ml import nextfix as nf

    rng = np.random.default_rng(seed)
    days = pd.bdate_range("2024-01-01", periods=n)
    g = pd.Series(
        1000 * np.exp(np.cumsum(rng.normal(0, 0.008, 2 * n))),
        index=pd.date_range("2023-12-28", periods=2 * n),
    )
    pm = (g.reindex(days).to_numpy() * 0.8 * np.exp(rng.normal(0, 0.004, n))).astype(float)
    ibja = pd.DataFrame({"date": days, "pm": pm, "am": pm})
    return nf.build_pairs(ibja, g)


def test_daily_arm_returns_all_models_with_rupee_errors() -> None:
    pairs = _daily_inputs()
    d = apm.daily_arm(pairs, min_train=60)
    assert len(d) > 100
    for m in ("hold", "P3", "E1", "E4"):
        assert (d[f"err_{m}"] >= 0).all()
    assert (d["d1"] > d["d0"]).all()


def test_daily_arm_forecast_at_a_day_is_unchanged_when_later_pairs_are_removed() -> None:
    pairs = _daily_inputs()
    full = apm.daily_arm(pairs)
    day = full["d0"].iloc[len(full) // 2]
    cut = apm.daily_arm(pairs[pairs["d0"] <= day].reset_index(drop=True))
    a = full[full["d0"] == day].iloc[0]
    # the last pair of the cut series has no target (dropped), so compare an earlier day it does contain
    day2 = full["d0"].iloc[len(full) // 2 - 3]
    a = full[full["d0"] == day2].iloc[0]
    b = cut[cut["d0"] == day2].iloc[0]
    for m in ("P3", "E1", "E4"):
        assert a[f"ret_{m}"] == pytest.approx(b[f"ret_{m}"], rel=1e-10)


def test_ridge_and_feature_selection_basics() -> None:
    rng = np.random.default_rng(42)
    x = rng.normal(size=(200, 3))
    u = 0.5 * x[:, 0] + rng.normal(0, 0.1, 200)
    assert apm.select_features(x, u)[0] == 0  # the informative feature is picked first
    noise = rng.normal(0, 0.1, 200)
    assert apm.select_features(x, noise) == [] or len(apm.select_features(x, noise)) <= 1
    pred = apm.ridge_fit_predict(x[:, :1], u, np.array([2.0]))
    assert pred == pytest.approx(1.0, abs=0.15)


def _events_and_bars(days: int = 160, seed: int = 42) -> tuple[list, pd.Series]:
    rng = np.random.default_rng(seed)
    start = datetime(2025, 1, 6, tzinfo=UTC)
    idx = pd.date_range(start, periods=days * 24, freq="h", tz="UTC")
    g = pd.Series(
        1000 * np.exp(np.cumsum(rng.normal(0, 0.001, len(idx)))), index=idx + pd.Timedelta(hours=1)
    )
    events = []
    for dd in range(days):
        d = pd.Timestamp(start.date()) + pd.Timedelta(days=dd)
        for kind, (h, m) in (("am", (6, 30)), ("pm", (11, 30))):
            ft = datetime(d.year, d.month, d.day, h, m, tzinfo=UTC)
            gv = g[g.index <= ft].iloc[-1]
            events.append((ft, kind, d, float(gv * 0.8 * np.exp(rng.normal(0, 0.001)))))
    return events, g


def test_hourly_arm_slots_hours_and_buckets() -> None:
    events, bars = _events_and_bars()
    h = apm.hourly_arm(events, bars)
    assert len(h) > 200
    pm_after_close = h[(h["fix"] == "PM") & (h["slot"] == 0)]
    assert pm_after_close["hours"].round(2).eq(13.25).all()
    assert set(pm_after_close["bucket"]) == {"(10,14]"}
    assert h[(h["fix"] == "AM") & (h["slot"] == 3)]["hours"].round(2).eq(1.0).all()
    assert (h["err_E2"] >= 0).all() and (h["err_hold"] >= 0).all()


def test_hourly_k_uses_only_resolved_fixes() -> None:
    events, bars = _events_and_bars()
    base = apm.hourly_arm(events, bars)
    # make one far-future fix absurd: nothing issued before it resolves may change
    changed = list(events)
    ft, kind, d, v = changed[-1]
    changed[-1] = (ft, kind, d, v * 5)
    again = apm.hourly_arm(changed, bars)
    early = base[base["t"] < pd.Timestamp(ft - timedelta(days=2))].reset_index(drop=True)
    early2 = again[again["t"] < pd.Timestamp(ft - timedelta(days=2))].reset_index(drop=True)
    assert np.allclose(early["ret_E2"], early2["ret_E2"])


def test_evaluate_reports_tests_and_detects_a_better_challenger() -> None:
    events, bars = _events_and_bars()
    hourly = apm.hourly_arm(events, bars)
    daily = apm.daily_arm(_daily_inputs())
    res = apm.evaluate(daily, hourly)
    assert set(res["daily"]["tests"]) == {"P1_E1_vs_P3", "P2_E1_vs_hold", "P5_E4_vs_E1"}
    assert "P4_E2_vs_hold" in res["hourly"]["tests"]
    assert set(res["hourly"]["by_hours_to_fix"]) <= {"[1,3]", "(3,6]", "(6,10]", "(10,14]"}
    rng = np.random.default_rng(42)
    better = apm.dm_row(0.3 + rng.normal(0, 1, 300), "x")
    worse = apm.dm_row(-0.3 + rng.normal(0, 1, 300), "x")
    assert better["p"] < 0.05 < 0.95 < worse["p"]
    assert "interpretation" in res
