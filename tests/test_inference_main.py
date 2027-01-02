"""Smoke tests for ml.inference.main(): the naive headline (the Chronos companion is retired, ADR 084)."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime, timedelta

import ml.inference as inf
import ml.sources.grt as grt_mod
import ml.sources.malabar as malabar_mod
import numpy as np
import pytest
from ml.sources.base import SourceNetworkError


def _raise_network(*_a, **_k) -> None:
    raise SourceNetworkError("test: network disabled")


def _disable_fusion(monkeypatch) -> None:
    """Never let a unit test hit the real network via the tier-3 fusion fallback.

    These fixtures use dated (2026-01-xx) prices/IBJA data that read as stale
    against wall-clock "now" whenever inf.main() is called without an explicit
    `now=`, so tiers 1-2 fail and tier 3 would otherwise attempt live fetches.
    """
    monkeypatch.setattr(grt_mod, "fetch_grt", _raise_network)
    monkeypatch.setattr(malabar_mod, "fetch_malabar", _raise_network)


def _make_prices(n: int, base: int = 14400) -> list[dict]:
    start = datetime(2026, 1, 1, 10, 0, 0, tzinfo=UTC)
    return [
        {
            "timestamp": (start + timedelta(days=i)).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "22k": base + (i % 7) * 20,
            "24k": round((base + (i % 7) * 20) * 24 / 22),
            "18k": round((base + (i % 7) * 20) * 18 / 22),
            "source": "smoke-test",
        }
        for i in range(n)
    ]


def _make_backtest(n_folds: int = 35) -> dict:
    """Synthetic backtest.json with deterministic folds for conformal PI testing."""
    folds = []
    for i in range(n_folds):
        base = 14000.0 + i * 10
        naive_val = [base] * 5
        actuals = [base + (j + 1) * 50 for j in range(5)]
        folds.append(
            {
                "fold_id": i,
                "context_end_date": f"2026-01-{(i % 28) + 1:02d}",
                "context_size": 30 + i,
                "actuals": actuals,
                "chronos_p50": [base + (j + 1) * 60 for j in range(5)],
                "naive": naive_val,
            }
        )
    return {
        "n_folds": n_folds,
        "mae_5d_avg_naive": 249.5,
        "folds": folds,
    }


def _make_probe(status: str = "success") -> dict:
    if status != "success":
        return {"status": status, "model_version": "amazon/chronos-bolt-tiny@a0e552de"}
    return {
        "status": "success",
        "ibja_last_value": 14450.0,
        "ibja_forecast": [
            {"day": d, "p10": 14200.0, "p50": 14600.0 + d * 50, "p90": 14900.0} for d in range(1, 6)
        ],
        "model_version": "amazon/chronos-bolt-tiny@a0e552de",
        "schema_version": 1,
    }


@pytest.mark.smoke
def test_inference_main_produces_valid_forecast(tmp_path, monkeypatch):
    """main() writes forecast.json with correct new schema and top-level aliases."""
    monkeypatch.setattr(inf, "DATA_DIR", tmp_path)
    _disable_fusion(monkeypatch)

    (tmp_path / "prices.json").write_text(json.dumps(_make_prices(40)))
    (tmp_path / "backtest.json").write_text(json.dumps(_make_backtest(35)))
    (tmp_path / "chronos_probe.json").write_text(json.dumps(_make_probe("success")))
    (tmp_path / "calibration.json").write_text(json.dumps({"valid": False}))

    inf.main()

    fc = json.loads((tmp_path / "forecast.json").read_text())

    # Top-level aliases
    for key in (
        "predicted_22k",
        "lower",
        "upper",
        "predicted_at",
        "target_time",
        "model_status",
        "model_version",
        "warmup",
        "real_readings_count",
    ):
        assert key in fc, f"Missing top-level key: {key}"

    # PI ordering via aliases
    assert fc["lower"] < fc["predicted_22k"] < fc["upper"]

    # Naive flat-hold: predicted == current price
    prices = _make_prices(40)
    current_22k = prices[-1]["22k"]
    assert fc["predicted_22k"] == current_22k

    # Nested headline block
    hl = fc["headline"]
    assert hl["method"] == "naive_flat_hold"
    assert hl["predicted_22k"] == current_22k
    assert hl["lower"] < hl["predicted_22k"] < hl["upper"]
    assert hl["conformal_pi_half"] > 0
    assert hl["naive_mae_recent_30"] > 0

    # PI symmetry (within rounding tolerance of ±1)
    assert abs((hl["upper"] - hl["predicted_22k"]) - (hl["predicted_22k"] - hl["lower"])) <= 1

    # The Chronos companion block is retired (ADR 084)
    assert "chronos_companion" not in fc

    # No LightGBM artifacts in new schema
    for legacy_key in ("val_mae", "training_rows", "blend_weight_lgbm", "ensemble"):
        assert legacy_key not in fc, f"Legacy key {legacy_key!r} must not appear in new schema"

    # All required values are finite positives
    for key in ("predicted_22k", "lower", "upper"):
        assert math.isfinite(fc[key]) and fc[key] > 0

    assert fc["model_status"] == "naive_headline"
    assert fc["warmup"] is False


@pytest.mark.smoke
def test_inference_conformal_pi_uses_h1_not_h5(tmp_path, monkeypatch):
    """ADR 022: headline.conformal_pi_half is h=1 (next trading day), matching the
    horizon ml.metrics.compute_band_coverage actually measures — not h=5.
    vol_context.static_pi_half stays h=5 (floors the genuinely-5-day realized-vol
    estimate in ml/volatility.py, which must not silently inherit the h=1 magnitude).
    """
    monkeypatch.setattr(inf, "DATA_DIR", tmp_path)
    _disable_fusion(monkeypatch)

    (tmp_path / "prices.json").write_text(json.dumps(_make_prices(40)))
    (tmp_path / "backtest.json").write_text(json.dumps(_make_backtest(35)))
    (tmp_path / "chronos_probe.json").write_text(json.dumps(_make_probe("success")))
    (tmp_path / "calibration.json").write_text(json.dumps({"valid": False}))

    inf.main()

    fc = json.loads((tmp_path / "forecast.json").read_text())
    hl = fc["headline"]

    # _make_backtest: naive=[base]*5, actuals[j]=base+(j+1)*50 -> h1 error=50 (constant),
    # h5 error=250 (constant) across all 35 folds -> both 80th percentiles are exact.
    assert hl["conformal_pi_half"] == pytest.approx(50.0)
    assert hl["upper"] - hl["lower"] == pytest.approx(100.0, abs=2)  # 2 * h1 half-width
    assert hl["vol_context"]["static_pi_half"] == pytest.approx(250.0)


@pytest.mark.smoke
def test_inference_probe_failed(tmp_path, monkeypatch):
    """A failed Chronos probe is irrelevant now (ADR 084): nothing reads it, so there is no companion
    block and model_fallback stays false; the headline is unaffected."""
    monkeypatch.setattr(inf, "DATA_DIR", tmp_path)
    _disable_fusion(monkeypatch)

    (tmp_path / "prices.json").write_text(json.dumps(_make_prices(20)))
    (tmp_path / "backtest.json").write_text(json.dumps(_make_backtest(35)))
    (tmp_path / "chronos_probe.json").write_text(json.dumps(_make_probe("failed")))
    (tmp_path / "calibration.json").write_text(json.dumps({"valid": False}))

    inf.main()

    fc = json.loads((tmp_path / "forecast.json").read_text())
    assert fc["model_fallback"] is False
    assert "chronos_companion" not in fc
    assert fc["predicted_22k"] > 0
    assert fc["lower"] < fc["predicted_22k"] < fc["upper"]


@pytest.mark.smoke
def test_inference_no_backtest(tmp_path, monkeypatch):
    """When backtest.json is missing, writes insufficient_backtest_history — no fabricated PI."""
    monkeypatch.setattr(inf, "DATA_DIR", tmp_path)

    (tmp_path / "prices.json").write_text(json.dumps(_make_prices(10)))
    (tmp_path / "chronos_probe.json").write_text(json.dumps(_make_probe("failed")))

    inf.main()

    fc = json.loads((tmp_path / "forecast.json").read_text())
    assert fc["model_status"] == "insufficient_backtest_history"
    assert fc["predicted_22k"] > 0
    assert fc["lower"] is None
    assert fc["upper"] is None
    assert "headline" not in fc


def test_a_page_without_a_forecast_settles_the_last_one_before_replacing_it(tmp_path, monkeypatch):
    """ADR 091: a daytime forecast that was shown is not lost when the next run has too little history."""
    import ml.inference as inf
    from ml import hourly_live as hl

    monkeypatch.setattr(inf, "DATA_DIR", tmp_path)
    _disable_fusion(monkeypatch)
    (tmp_path / "prices.json").write_text(json.dumps(_make_prices(30)))
    e = {"window": "after_morning_rate", "base_date": "2027-01-06", "pred": 100.5, "shown": None}
    hl.save_record(tmp_path, [e])
    page = {"active": True, "mode": e["window"], "base_date": e["base_date"]}
    (tmp_path / "forecast.json").write_text(
        json.dumps({"next_fix": {**page, "predicted_ibja": e["pred"]}})
    )
    inf.main()
    assert "next_fix" not in json.loads((tmp_path / "forecast.json").read_text())
    assert hl.load_record(tmp_path) == [{**e, "shown": True}]


@pytest.mark.smoke
def test_inference_valid_calibration_writes_no_companion(tmp_path, monkeypatch):
    """With calibration.valid=True the forecast is still written and carries no companion block (the
    companion's calibrated horizon arrays were retired with it, ADR 084)."""
    monkeypatch.setattr(inf, "DATA_DIR", tmp_path)
    _disable_fusion(monkeypatch)  # calibration here has no residual_std -> tier 2 gate fails too

    (tmp_path / "prices.json").write_text(json.dumps(_make_prices(20)))
    (tmp_path / "backtest.json").write_text(json.dumps(_make_backtest(35)))
    (tmp_path / "chronos_probe.json").write_text(json.dumps(_make_probe("success")))
    (tmp_path / "calibration.json").write_text(
        json.dumps(
            {
                "valid": True,
                "slope": 1.02,
                "intercept": 150.0,
            }
        )
    )

    inf.main()

    fc = json.loads((tmp_path / "forecast.json").read_text())
    assert "chronos_companion" not in fc
    assert fc["headline"]["method"] == "naive_flat_hold"


@pytest.mark.smoke
def test_compute_conformal_pi_uses_last_30_folds():
    """_compute_conformal_pi uses only the last _CONFORMAL_FOLDS folds."""
    # Build 50 folds: first 20 have h=5 error=1000, last 30 have error=100
    folds = []
    for i in range(50):
        error = 100.0 if i >= 20 else 1000.0
        base = 14000.0
        folds.append(
            {
                "actuals": [base, base, base, base, base + error],
                "naive": [base, base, base, base, base],
            }
        )
    bt = {"n_folds": 50, "mae_5d_avg_naive": 249.5, "folds": folds}

    pi_half, mae = inf._compute_conformal_pi(bt)
    # All 30 recent folds have error=100 → 80th pct = 100.0
    assert pi_half == pytest.approx(100.0, abs=1.0)
    assert mae == pytest.approx(100.0, abs=1.0)


@pytest.mark.smoke
def test_compute_conformal_pi_horizon_idx_selects_correct_step():
    """horizon_idx=0 (h=1, next trading day) and the default horizon_idx=4 (h=5) read
    different steps of each fold's actuals/naive arrays (ADR 022)."""
    folds = [
        {
            "actuals": [14000.0 + (j + 1) * 50 for j in range(5)],
            "naive": [14000.0] * 5,
        }
        for _ in range(35)
    ]
    bt = {"folds": folds}

    pi_h1, _ = inf._compute_conformal_pi(bt, horizon_idx=0)
    pi_h5, _ = inf._compute_conformal_pi(bt)  # default horizon_idx=4

    assert pi_h1 == pytest.approx(50.0)
    assert pi_h5 == pytest.approx(250.0)
    assert pi_h1 < pi_h5


def test_conformal_pi_numpy_dtype_safety():
    """numpy 2.x dtype guard for the conformal PI path (Φ12-1 safety check).

    numpy 2.x changed scalar/dtype semantics.  The exact pattern in
    _compute_conformal_pi is:
        arr = np.array(errors)                      # list[float] → float64
        round(float(np.percentile(arr, 80)), 1)
        round(float(np.mean(arr)), 1)

    A silent dtype shift (e.g. object array, integer truncation) would corrupt
    the conformal PI bands without raising an error.  This test pins the
    observed behaviour so any regression surfaces immediately.
    """
    errors = [float(14000.0 + i * 10) for i in range(30)]
    arr = np.array(errors)

    assert arr.dtype == np.float64, f"Expected float64, got {arr.dtype}"

    p80 = np.percentile(arr, 80)
    avg = np.mean(arr)

    result_pct = round(float(p80), 1)
    result_mean = round(float(avg), 1)

    assert isinstance(result_pct, float) and np.isfinite(result_pct) and result_pct > 0
    assert isinstance(result_mean, float) and np.isfinite(result_mean) and result_mean > 0

    # End-to-end: _compute_conformal_pi must return finite (pi_half, mae) on 35 folds
    folds = [
        {
            "actuals": [14000.0] * 4 + [14250.0],
            "naive": [14000.0] * 5,
        }
        for _ in range(35)
    ]
    pi_half, mae = inf._compute_conformal_pi({"folds": folds})
    assert isinstance(pi_half, float) and np.isfinite(pi_half) and pi_half > 0
    assert isinstance(mae, float) and np.isfinite(mae) and mae > 0
