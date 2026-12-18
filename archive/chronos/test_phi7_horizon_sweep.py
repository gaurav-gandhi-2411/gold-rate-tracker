"""Unit tests for ml/experiments/horizon_sweep.py -- mocked data, no Chronos calls."""

from __future__ import annotations

import pytest
from archive.chronos.horizon_sweep import extract_ge30ctx_gate_metrics


def _mock_bt_result(n_folds: int, sub30: int, chronos_mae: float, naive_mae: float) -> dict:
    """Build a minimal mock run_backtest() result dict for testing."""
    folds = []
    for i in range(n_folds):
        is_sub30 = i < sub30
        folds.append(
            {
                "sub_30_context": is_sub30,
                "mae_chronos_per_h": [chronos_mae] * 5,
                "mae_naive_per_h": [naive_mae] * 5,
            }
        )
    return {"folds": folds, "n_folds": n_folds, "n_folds_sub_30_context": sub30}


def test_extract_ge30ctx_counts_correctly() -> None:
    result = _mock_bt_result(n_folds=165, sub30=22, chronos_mae=55.1, naive_mae=50.0)
    metrics = extract_ge30ctx_gate_metrics(result)
    assert metrics["n_folds_ge30ctx"] == 143


def test_extract_ge30ctx_chronos_worse_than_naive() -> None:
    result = _mock_bt_result(n_folds=165, sub30=22, chronos_mae=55.1, naive_mae=50.0)
    metrics = extract_ge30ctx_gate_metrics(result)
    assert metrics["mae_variant"] > metrics["mae_naive"]  # type: ignore[operator]
    assert metrics["beats_naive"] is False


def test_extract_ge30ctx_chronos_beats_naive_gate() -> None:
    """When Chronos wins by >=2% with consistent per-fold improvement and >=30 folds, beats_naive=True.

    All 143 ge30ctx folds have chronos_mae=48.5 < naive_mae=50.0 (3% improvement).
    Paired diffs are all -1.5 (all-same-sign, non-zero) -> Wilcoxon p=0.0 < 0.05.
    pct_improvement = (50.0 - 48.5) / 50.0 = 0.03 >= 0.02 gate.
    n_folds_ge30ctx = 143 >= 30 gate.
    All three gate conditions satisfied -> beats_naive=True.
    """
    naive_mae = 50.0
    chronos_mae = naive_mae * 0.97  # 3% improvement, consistent across all folds
    result = _mock_bt_result(n_folds=165, sub30=22, chronos_mae=chronos_mae, naive_mae=naive_mae)
    metrics = extract_ge30ctx_gate_metrics(result)
    assert metrics["beats_naive"] is True
    assert metrics["n_folds_ge30ctx"] == 143


def test_extract_ge30ctx_no_ge30_folds() -> None:
    result = _mock_bt_result(n_folds=10, sub30=10, chronos_mae=55.0, naive_mae=50.0)
    metrics = extract_ge30ctx_gate_metrics(result)
    assert metrics["n_folds_ge30ctx"] == 0
    assert metrics["beats_naive"] is False


def test_the_sweeps_own_fold_loop_matches_the_backtest_folds(monkeypatch) -> None:
    # ADR 084: run_backtest() is naive-only, so the sweep keeps its own Chronos fold loop. Same
    # folds and naive errors as the backtest; a failed forecast skips its fold, as the old loop did.
    import sys
    import types

    import numpy as np
    import pandas as pd
    from archive.chronos import horizon_sweep as hs
    from ml.backtest import run_backtest

    rng = np.random.default_rng(42)
    s = pd.Series(
        9000 + np.cumsum(rng.normal(0, 20, 60)), index=pd.bdate_range("2025-01-01", periods=60)
    )
    calls = {"n": 0}

    def forecast_ibja(pipeline, context, horizon):  # stub: last value + 1; the 4th call fails
        calls["n"] += 1
        if calls["n"] == 4:
            raise RuntimeError("boom")
        return pd.DataFrame({"p50": [float(context.iloc[-1]) + 1.0] * horizon})

    fake = types.ModuleType("archive.chronos.chronos_forecast")
    fake.forecast_ibja = forecast_ibja  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "archive.chronos.chronos_forecast", fake)

    got = hs._chronos_folds(s, object(), horizon=5)
    want = run_backtest(s, horizon=5)["folds"]
    assert got["n_folds"] == len(want) - 1 == calls["n"] - 1
    kept = want[:3] + want[4:]
    assert [f["mae_naive_per_h"] for f in got["folds"]] == [f["mae_naive_per_h"] for f in kept]
    assert [f["sub_30_context"] for f in got["folds"]] == [f["sub_30_context"] for f in kept]
    for f, w in zip(got["folds"], kept, strict=True):
        last = w["naive"][0]
        # the backtest's stored levels are rounded to 2 dp, so allow one rounding step
        want_c = [abs(last + 1.0 - a) for a in w["actuals"]]
        assert f["mae_chronos_per_h"] == pytest.approx(want_c, abs=0.011)
    assert got["n_folds_sub_30_context"] == sum(f["sub_30_context"] for f in kept)
