"""Tests for ml/backtest.py: the naive flat-hold walk-forward (the Chronos arm was retired, ADR 084)."""

from __future__ import annotations

import json
import sys

import numpy as np
import pandas as pd
import pytest

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_ibja_series(n: int = 25, base_date: str = "2026-04-01") -> pd.Series:
    """Deterministic date-indexed IBJA-level series (INR/g)."""
    rng = np.random.default_rng(42)
    base = pd.Timestamp(base_date)
    dates = [str((base + pd.Timedelta(days=i)).date()) for i in range(n)]
    values = 14_000.0 + np.arange(n, dtype=float) * 10 + rng.normal(0, 50, n)
    return pd.Series(values, index=dates, name="ibja_pm_g")


# ---------------------------------------------------------------------------
# load_ibja_series
# ---------------------------------------------------------------------------


def test_load_ibja_series(tmp_path):
    """load_ibja_series returns INR/g series sorted ascending, non-null."""
    import pandas as pd
    from ml.backtest import load_ibja_series

    df = pd.DataFrame(
        {
            "date": ["2026-05-18", "2026-05-15", "2026-05-17"],
            "pm_916": [144489.0, 144920.0, 147455.0],
        }
    )
    parquet_path = tmp_path / "ibja_rates.parquet"
    df.to_parquet(parquet_path, index=False)

    series = load_ibja_series(parquet_path)

    assert series.index.tolist() == ["2026-05-15", "2026-05-17", "2026-05-18"]
    assert abs(series.iloc[0] - 14492.0) < 0.1  # 144920 / 10
    assert abs(series.iloc[-1] - 14448.9) < 0.1  # 144489 / 10


# ---------------------------------------------------------------------------
# run_backtest — fold structure and leakage
# ---------------------------------------------------------------------------


def test_fold_count():
    """25-row series, min_context=8, horizon=5 → 13 folds."""
    from ml.backtest import run_backtest

    result = run_backtest(_make_ibja_series(25), horizon=5, min_context=8)

    # range(7, 20) → context_end_idx in [7..19] = 13 folds
    assert result["n_folds"] == 13


def test_default_min_context_is_8_as_before():
    """The first fold's context length was imported from ml.chronos_forecast; the value stays 8."""
    from ml.backtest import _MIN_CONTEXT_DAYS

    assert _MIN_CONTEXT_DAYS == 8


def test_no_leakage():
    """Each fold: context ends strictly inside the series, before its actuals."""
    from ml.backtest import run_backtest

    result = run_backtest(_make_ibja_series(20), horizon=5, min_context=8)

    for fold in result["folds"]:
        assert fold["context_size"] == fold["fold_id"] + 8
        assert fold["context_size"] < 20  # strictly inside the series


def test_expanding_window():
    """Each successive fold has exactly one more context row than the previous."""
    from ml.backtest import run_backtest

    folds = run_backtest(_make_ibja_series(20), horizon=5, min_context=8)["folds"]
    for i in range(1, len(folds)):
        assert folds[i]["context_size"] == folds[i - 1]["context_size"] + 1


def test_actuals_count():
    """Each fold has exactly horizon actuals, naive values and per-horizon errors."""
    from ml.backtest import run_backtest

    for fold in run_backtest(_make_ibja_series(20), horizon=5, min_context=8)["folds"]:
        assert len(fold["actuals"]) == 5
        assert len(fold["naive"]) == 5
        assert len(fold["mae_naive_per_h"]) == 5


def test_naive_is_flat_hold():
    """naive[h] == context_last for all h."""
    from ml.backtest import run_backtest

    for fold in run_backtest(_make_ibja_series(20), horizon=5, min_context=8)["folds"]:
        last_val = fold["naive"][0]
        assert all(abs(v - last_val) < 1e-6 for v in fold["naive"])


def test_sub_30_context_flag():
    """All folds sub_30_context=True when series has fewer than 35 rows."""
    from ml.backtest import run_backtest

    result = run_backtest(_make_ibja_series(20))

    assert all(f["sub_30_context"] for f in result["folds"])
    assert result["n_folds_sub_30_context"] == result["n_folds"]


def test_insufficient_folds_error():
    """Series too short to produce any fold raises RuntimeError."""
    from ml.backtest import run_backtest

    series = _make_ibja_series(12)  # need min_context(8) + horizon(5) = 13 rows
    with pytest.raises(RuntimeError, match="No valid backtest folds"):
        run_backtest(series, horizon=5, min_context=8)


# ---------------------------------------------------------------------------
# run_backtest — aggregate fields
# ---------------------------------------------------------------------------

_NAIVE_ONLY_FIELDS = {
    "backtest_run_at",
    "n_folds",
    "n_folds_sub_30_context",
    "horizon",
    "model_version",
    "mae_5d_avg_naive",
    "mae_naive_per_h",
    "dir_acc_5d_naive",
    "insufficient_evidence",
    "folds",
}


def test_aggregate_fields_present():
    """Result dict has exactly the naive-only top-level fields."""
    from ml.backtest import run_backtest

    result = run_backtest(_make_ibja_series(20))
    assert set(result) == _NAIVE_ONLY_FIELDS


def test_model_version_no_longer_names_chronos():
    from ml.backtest import run_backtest

    assert run_backtest(_make_ibja_series(20))["model_version"] == "naive_flat_hold"


def test_per_horizon_list_length_5():
    from ml.backtest import run_backtest

    assert len(run_backtest(_make_ibja_series(20))["mae_naive_per_h"]) == 5


def test_mae_5d_avg_naive_is_the_mean_of_the_per_horizon_means():
    """The number how-we-know.js gates its accuracy section on is a plain float, derived this way."""
    from ml.backtest import run_backtest

    result = run_backtest(_make_ibja_series(30))
    folds = result["folds"]
    actuals = np.array([f["actuals"] for f in folds])
    naive = np.array([f["naive"] for f in folds])
    expected = float(np.mean(np.abs(actuals - naive)))
    assert isinstance(result["mae_5d_avg_naive"], float)
    assert result["mae_5d_avg_naive"] == pytest.approx(expected, abs=0.01)
    assert result["mae_5d_avg_naive"] >= 0
    assert all(v >= 0 for v in result["mae_naive_per_h"])


def test_dir_acc_naive_is_05():
    """dir_acc_5d_naive is always 0.5 (no directional signal)."""
    from ml.backtest import run_backtest

    assert run_backtest(_make_ibja_series(20))["dir_acc_5d_naive"] == 0.5


def test_insufficient_evidence_below_6_folds():
    from ml.backtest import run_backtest

    # range(7, 12) → 5 folds; 5 < 6 → insufficient_evidence
    result = run_backtest(_make_ibja_series(17), horizon=5, min_context=8)
    assert result["n_folds"] == 5
    assert result["insufficient_evidence"] is True


# ---------------------------------------------------------------------------
# The published file: python -m ml.backtest --run, hermetic
# ---------------------------------------------------------------------------

_CHRONOS_KEYS = (
    "mae_5d_avg_chronos",
    "mae_chronos_per_h",
    "dir_acc_5d_chronos",
    "pi_coverage_80_per_h",
    "pi_coverage_80_5d_avg",
    "decision_acc",
    "peak_timing_err_days_median",
    "paired_diff_median",
    "wilcoxon_signed_rank_p",
)


def _run_main(tmp_path, monkeypatch, p3_series):
    """Run ``ml.backtest.main()`` with --run against a synthetic IBJA parquet in tmp_path."""
    import ml.backtest as bt

    series = _make_ibja_series(80)
    parquet = tmp_path / "ibja_rates.parquet"
    # date + pm_916 in Rs/10g, the shape load_ibja_series reads
    pd.DataFrame({"date": series.index, "pm_916": (series.values * 10).round(1)}).to_parquet(
        parquet, index=False
    )
    out = tmp_path / "backtest.json"
    real_load = bt.load_ibja_series
    monkeypatch.setattr(bt, "IBJA_PARQUET", parquet)
    # the default argument of load_ibja_series was bound to the real path at import time
    monkeypatch.setattr(bt, "load_ibja_series", lambda: real_load(parquet))
    monkeypatch.setattr(bt, "BACKTEST_JSON", out)
    monkeypatch.setattr(bt, "DATA_DIR", tmp_path)
    monkeypatch.setattr(bt, "p3_past_errors", lambda: p3_series)
    monkeypatch.setattr(sys, "argv", ["ml.backtest", "--run"])
    bt.main()
    return json.loads(out.read_text(encoding="utf-8"))


def test_run_writes_a_chronos_free_file_with_every_live_field(tmp_path, monkeypatch):
    p3 = {"rows": [{"date": "2026-12-01", "err": 10.0}], "n": 1}
    doc = _run_main(tmp_path, monkeypatch, p3)

    assert "chronos" not in json.dumps(doc).lower()
    for key in _CHRONOS_KEYS:
        assert key not in doc, key

    # what the pages, the conformal range and the drift anchor still read
    assert isinstance(doc["mae_5d_avg_naive"], float)  # how-we-know.js gates its section on it
    assert doc["naive_error_recent"]["folds_window"] == 30
    assert len(doc["naive_error_recent"]["p_by_h"]) == 5
    assert doc["p3_past_errors"] == p3  # the main page's "A test on past days" chart
    assert isinstance(doc["backtest_run_at"], str)
    assert doc["schema"] == "scores_only_v1"
    assert doc["n_folds"] == len(doc["folds"])
    assert doc["model_version"] == "naive_flat_hold"
    assert all("mae_naive_5d" in f for f in doc["folds"])
    # scores only: no price levels
    assert all("actuals" not in f and "naive" not in f for f in doc["folds"])


def test_run_omits_p3_past_errors_when_unavailable(tmp_path, monkeypatch):
    doc = _run_main(tmp_path, monkeypatch, None)
    assert "p3_past_errors" not in doc
    assert isinstance(doc["mae_5d_avg_naive"], float)


def test_the_conformal_band_is_the_same_from_the_levels_and_the_published_file():
    from ml.backtest import run_backtest, scores_only
    from ml.inference import _compute_conformal_pi

    levels = run_backtest(_make_ibja_series(80))
    published = scores_only(levels)
    for idx in range(5):
        assert _compute_conformal_pi(published, idx) is not None
        assert _compute_conformal_pi(published, idx) == _compute_conformal_pi(levels, idx)


def test_report_prints_without_chronos(capsys):
    from ml.backtest import _print_report, run_backtest

    _print_report(run_backtest(_make_ibja_series(20)))
    out = capsys.readouterr().out
    assert "Naive flat-hold" in out
    assert "Chronos" not in out
