"""data/backtest.json is scores only (ADR 060, 2026-10-09): no IBJA price levels, and the numbers the
pipeline and the page derive from it are unchanged. Naive-only since ADR 084 (2026-12-18)."""

from __future__ import annotations

import json

import numpy as np
from ml.backtest import CONFORMAL_FOLDS, CONFORMAL_PCT, scores_only
from ml.inference import _CONFORMAL_FOLDS, _CONFORMAL_PCT, _compute_conformal_pi

LEVEL_KEYS = {"actuals", "naive", "mae_naive_per_h"}


def _levels_result(n: int = 40, legacy_chronos: bool = False) -> dict:
    """A run_backtest()-shaped result; ``legacy_chronos`` adds the fields a pre-ADR-084 run carried."""
    rng = np.random.default_rng(42)
    base = 13000.0 + np.cumsum(rng.normal(0, 40, n + 6))
    folds = []
    for i in range(n):
        last = float(base[i])
        act = [round(float(v), 2) for v in base[i + 1 : i + 6]]
        fold = {
            "fold_id": i,
            "context_end_date": f"2026-01-{i + 1:02d}" if i < 28 else f"2026-02-{i - 27:02d}",
            "context_size": 100 + i,
            "actuals": act,
            "naive": [round(last, 2)] * 5,
            "mae_naive_per_h": [round(abs(last - a), 2) for a in act],
            "sub_30_context": False,
        }
        if legacy_chronos:
            p50 = [round(last + float(rng.normal(0, 60)), 2) for _ in range(5)]
            fold.update(
                chronos_p10=[round(v - 150, 2) for v in p50],
                chronos_p50=p50,
                chronos_p90=[round(v + 150, 2) for v in p50],
                mae_chronos_per_h=[round(abs(p - a), 2) for p, a in zip(p50, act, strict=True)],
                in_pi_80=[abs(p - a) <= 150 for p, a in zip(p50, act, strict=True)],
            )
        folds.append(fold)
    out = {"n_folds": n, "mae_5d_avg_naive": 123.4, "folds": folds}
    if legacy_chronos:
        out.update(
            mae_5d_avg_chronos=1.0,
            dir_acc_5d_chronos=0.5,
            mae_chronos_per_h=[1.0] * 5,
            pi_coverage_80_per_h=[0.8] * 5,
            pi_coverage_80_5d_avg=0.8,
            decision_acc={"n_chronos_predicted_100_drop": 0},
            peak_timing_err_days_median=2.0,
            paired_diff_median=1.0,
            wilcoxon_signed_rank_p=0.5,
            model_version="amazon/chronos-bolt-tiny@a0e552de",
        )
    return out


def test_matching_constants():
    # The scores-only file's aggregates are only used by inference when these agree exactly.
    assert (CONFORMAL_FOLDS, CONFORMAL_PCT) == (_CONFORMAL_FOLDS, _CONFORMAL_PCT)


def test_no_price_level_survives_in_any_fold():
    out = scores_only(_levels_result())
    assert all(not (LEVEL_KEYS & set(f)) for f in out["folds"])
    text = json.dumps(out)
    for k in LEVEL_KEYS:
        assert f'"{k}"' not in text, k


def test_conformal_band_is_unchanged():
    old = _levels_result()
    new = scores_only(old)
    for idx in range(5):
        assert _compute_conformal_pi(new, idx) == _compute_conformal_pi(old, idx), idx
    # every non-fold field is carried over untouched
    for k, v in old.items():
        if k != "folds":
            assert new[k] == v


def test_idempotent_and_naive_mean():
    old = _levels_result(8)
    new = scores_only(old)
    assert scores_only(new) is new
    f0, g0 = old["folds"][0], new["folds"][0]
    assert g0["mae_naive_5d"] == round(float(np.mean(f0["mae_naive_per_h"])), 2)
    assert set(g0) == {
        "fold_id",
        "context_end_date",
        "context_size",
        "sub_30_context",
        "mae_naive_5d",
    }


def test_a_pre_adr084_result_loses_every_chronos_field_and_keeps_the_naive_ones():
    legacy = _levels_result(legacy_chronos=True)
    new = scores_only(legacy)
    assert "chronos" not in json.dumps(new).lower()
    for k in (
        "pi_coverage_80_per_h",
        "pi_coverage_80_5d_avg",
        "decision_acc",
        "peak_timing_err_days_median",
        "paired_diff_median",
        "wilcoxon_signed_rank_p",
        "in_pi_80",
        "dir_correct_5d",
    ):
        assert k not in json.dumps(new), k
    assert new["mae_5d_avg_naive"] == 123.4
    assert new["naive_error_recent"] == scores_only(_levels_result())["naive_error_recent"]
    for idx in range(5):
        assert _compute_conformal_pi(new, idx) == _compute_conformal_pi(legacy, idx), idx


def test_inference_ignores_aggregates_with_a_different_window_or_percentile():
    new = scores_only(_levels_result())
    assert _compute_conformal_pi(new, 0) is not None
    for key, val in (("folds_window", 20), ("pct", 90)):
        bad = {**new, "naive_error_recent": {**new["naive_error_recent"], key: val}}
        # no folds with levels either, so the safe outcome is "not enough history", never a wrong band
        assert _compute_conformal_pi(bad, 0) is None


def test_too_few_recent_folds_gives_no_band():
    assert _compute_conformal_pi(scores_only(_levels_result(12)), 0) is None


def test_per_fold_mae_is_the_same_from_either_shape():
    from ml.metrics import fold_mae_5d

    old = _levels_result(12)
    new = scores_only(old)
    for a, b in zip(old["folds"], new["folds"], strict=True):
        assert abs(fold_mae_5d(a, "naive") - fold_mae_5d(b, "naive")) < 0.006


def test_the_contract_schema_accepts_every_shape():
    import pytest

    jsonschema = pytest.importorskip("jsonschema")
    from tests.test_schema_contracts import BACKTEST_SCHEMA

    # the run's levels, the published naive-only file, and a legacy chronos-bearing run converted
    for result in (
        _levels_result(8),
        scores_only(_levels_result(8)),
        scores_only(_levels_result(8, legacy_chronos=True)),
        _levels_result(8, legacy_chronos=True),
    ):
        jsonschema.validate({**result, "dir_acc_5d_naive": 0.5}, BACKTEST_SCHEMA)
