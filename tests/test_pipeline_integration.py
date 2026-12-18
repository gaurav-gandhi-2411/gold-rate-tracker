"""End-to-end pipeline integration tests: calibration → inference → notifications.

Prevents re-occurrence of four historically silent bugs:
1. calibration refit never called in CI (weeks)
2. commentary consumer miss (8 PRs)
3. IBJA PM-fix write-once (silent)
4. ntfy delivery never verified

Two tests cover the two critical branching paths:
- refit → inference → notifications with a healthy forecast → no T5 fire
- the retired Chronos probe failing is harmless (ADR 084) → model_fallback=False, no T5;
  forecast.model_fallback=True is still what raises T5
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import ml.calibration as cal
import ml.inference as inf
import ml.sources.grt as grt_mod
import ml.sources.malabar as malabar_mod
import pandas as pd
from ml.notifications import NotificationState, check_triggers
from ml.sources.base import SourceNetworkError

IST = ZoneInfo("Asia/Kolkata")


def _raise_network(*_a, **_k) -> None:
    raise SourceNetworkError("test: network disabled")


def _disable_fusion(monkeypatch) -> None:
    """Never let a unit test hit the real network via the tier-3 fusion fallback."""
    monkeypatch.setattr(grt_mod, "fetch_grt", _raise_network)
    monkeypatch.setattr(malabar_mod, "fetch_malabar", _raise_network)


# ---------------------------------------------------------------------------
# Shared fixture builders (mirrors patterns in test_calibration_unlock_chain.py)
# ---------------------------------------------------------------------------


def _iso_dates(n: int, start: str = "2026-01-02") -> list[str]:
    base = pd.Timestamp(start)
    return [(base + pd.Timedelta(days=i)).strftime("%Y-%m-%d") for i in range(n)]


def _write_ibja_parquet(path, dates: list[str]) -> None:
    """Write ibja_rates.parquet with pm_916 in Rs/10g.

    ibja_per_g = 14000 + i*10  →  pm_916 stored as (ibja_per_g * 10).
    """
    ibja_per_g = [14000.0 + i * 10 for i in range(len(dates))]
    df = pd.DataFrame({"date": dates, "pm_916": [v * 10 for v in ibja_per_g]})
    df.to_parquet(path, index=False)


def _write_prices_json(path, dates: list[str]) -> None:
    """Write prices.json with tanishq_22k ≈ 1.02 * ibja_per_g + 100.

    Non-trivial linear relationship ensures slope≠1 and intercept≠0, so
    horizon_p50 values change after calibration (Link 3 math check).
    """
    readings = [
        {
            "timestamp": f"{d}T12:00:00.000Z",
            "22k": round(1.02 * (14000.0 + i * 10) + 100.0, 2),
            "24k": 15500.0,
            "18k": 12500.0,
            "source": "integration-test",
        }
        for i, d in enumerate(dates)
    ]
    path.write_text(json.dumps(readings))


def _make_backtest(n_folds: int = 35) -> dict:
    """Synthetic backtest.json with deterministic folds for conformal PI testing."""
    folds = []
    for i in range(n_folds):
        base = 14000.0 + i * 10
        folds.append(
            {
                "fold_id": i,
                "context_end_date": f"2026-01-{(i % 28) + 1:02d}",
                "context_size": 30 + i,
                "actuals": [base + (j + 1) * 50 for j in range(5)],
                "naive": [base] * 5,
            }
        )
    return {
        "n_folds": n_folds,
        "dir_acc_5d_naive": 0.5,
        "mae_5d_avg_naive": 249.5,
        "folds": folds,
    }


def _make_probe(status: str = "success") -> dict:
    """Build chronos_probe.json fixture matching schema_version=2."""
    if status != "success":
        return {
            "status": status,
            "model_version": "amazon/chronos-bolt-tiny@a0e552de",
            "schema_version": 2,
        }
    return {
        "status": "success",
        "ibja_forecast": [
            {"day": d, "p10": 14200.0, "p50": 14500.0 + d * 20, "p90": 14900.0} for d in range(1, 6)
        ],
        "ibja_last_value": 14450.0,
        "model_version": "test",
        "majority_direction": "up",
        "direction_consensus": 1.0,
        "schema_version": 2,
        "num_samples": 5,
        "sample_directions": ["up", "up", "up", "up", "up"],
    }


# ---------------------------------------------------------------------------
# Test 1: refit -> inference -> notifications, no T5 fire
# ---------------------------------------------------------------------------


def test_pipeline_wiring_calibration_applied(tmp_path, monkeypatch):
    """Full pipeline chain: refit -> inference -> notifications.

    run_refit_if_needed() flips calibration.json valid=True, inference.main() runs on the
    updated file and writes a forecast with no retired chronos_companion block, and
    check_triggers() on that forecast fires no T5. (The companion's calibration_applied flag, the
    bit this test used to pin, left with the companion, ADR 084; the calibration fit itself is
    covered by tests/test_calibration_unlock_chain.py and tests/test_calibration.py.)
    """
    # -- Setup: 30 days of aligned IBJA + Tanishq data --
    dates_30 = _iso_dates(30)
    _write_ibja_parquet(tmp_path / "ibja_rates.parquet", dates_30)
    _write_prices_json(tmp_path / "prices.json", dates_30)

    # Stub calibration with valid=False, n_observations=21 — will be refitted
    (tmp_path / "calibration.json").write_text(
        json.dumps(
            {
                "valid": False,
                "n_observations": 21,
                "slope": None,
                "intercept": None,
                "residual_std": None,
                "r_squared": None,
                "fit_date": "2026-01-01",
                "huber_epsilon": 1.35,
                "schema_version": 1,
            }
        )
    )
    (tmp_path / "backtest.json").write_text(json.dumps(_make_backtest(35)))

    # -- Step 1: Refit calibration --
    result = cal.run_refit_if_needed(data_dir=tmp_path)
    assert result is True, "run_refit_if_needed() must return True (refit performed)"

    cal_dict = json.loads((tmp_path / "calibration.json").read_text())
    assert cal_dict["valid"] is True, "calibration.json must be valid=True after refit"
    assert cal_dict["slope"] is not None, "calibration.json slope must be set after refit"
    assert cal_dict["intercept"] is not None, "calibration.json intercept must be set after refit"

    # -- Step 2: Run inference with fresh calibration --
    monkeypatch.setattr(inf, "DATA_DIR", tmp_path)
    monkeypatch.setattr("ml.notifications.STATE_PATH", tmp_path / "notification_state.json")
    _disable_fusion(monkeypatch)  # fixture IBJA dates read as stale vs wall-clock "now"
    inf.main()

    fc = json.loads((tmp_path / "forecast.json").read_text())
    assert "chronos_companion" not in fc

    # -- Consumer field presence assertions (app.js's renderHero()/renderMethodology()) --
    assert "predicted_22k" in fc, "app.js reads fc.headline?.predicted_22k ?? fc.predicted_22k"
    assert "lower" in fc, "app.js reads fc.headline?.lower ?? fc.lower"
    assert "upper" in fc, "app.js reads fc.headline?.upper ?? fc.upper"
    assert fc["model_fallback"] is False  # notifications.py reads fc.get('model_fallback')

    # -- Step 3: check_triggers — no T5 should fire --
    prices_list = json.loads((tmp_path / "prices.json").read_text())
    backtest_dict = json.loads((tmp_path / "backtest.json").read_text())
    state = NotificationState()
    now_ist = datetime(2026, 6, 2, 14, 0, tzinfo=IST)
    alerts = check_triggers(
        forecast=fc,
        probe={},
        prices=prices_list,
        backtest=backtest_dict,
        state=state,
        now_ist=now_ist,
        calibration=cal_dict,
    )
    t5_alerts = [a for a in alerts if a.trigger_id == "T5"]
    assert len(t5_alerts) == 0, (
        f"T5 must not fire on a healthy forecast; got {len(t5_alerts)} T5 alert(s)."
    )


# ---------------------------------------------------------------------------
# Test 2: a failed (retired) Chronos probe is harmless; model_fallback still drives T5
# ---------------------------------------------------------------------------


def test_pipeline_wiring_probe_failed_triggers_t5(tmp_path, monkeypatch):
    """ADR 084: nothing reads the Chronos probe any more, so a failed one leaves model_fallback
    false and raises no T5; T5 is still raised by forecast.model_fallback=True."""
    # -- Setup: minimal prices (inference only needs 30+ folds in backtest) --
    start = datetime(2026, 1, 1, 10, 0, 0, tzinfo=UTC)
    prices = [
        {
            "timestamp": (start + timedelta(days=i)).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "22k": 14400 + (i % 7) * 20,
            "24k": 15700,
            "18k": 12500,
            "source": "integration-test",
        }
        for i in range(20)
    ]
    (tmp_path / "prices.json").write_text(json.dumps(prices))
    (tmp_path / "backtest.json").write_text(json.dumps(_make_backtest(35)))

    failed_probe = _make_probe("failed")
    (tmp_path / "chronos_probe.json").write_text(json.dumps(failed_probe))
    cal_stub = {"valid": False, "n_observations": 21, "schema_version": 1}
    (tmp_path / "calibration.json").write_text(json.dumps(cal_stub))

    # -- Step 2: Run inference next to a failed probe file --
    monkeypatch.setattr(inf, "DATA_DIR", tmp_path)
    monkeypatch.setattr("ml.notifications.STATE_PATH", tmp_path / "notification_state.json")
    _disable_fusion(monkeypatch)  # calibration invalid -> tier 3 would otherwise be attempted
    inf.main()

    fc = json.loads((tmp_path / "forecast.json").read_text())

    assert fc["model_fallback"] is False
    assert "chronos_companion" not in fc

    # PI bands are present, as before
    assert fc["predicted_22k"] > 0
    assert fc["lower"] is not None and fc["lower"] > 0
    assert fc["upper"] is not None and fc["upper"] > fc["lower"]

    # -- Step 3: check_triggers — no T5 for a failed probe; T5 for model_fallback=True --
    now_ist = datetime(2026, 6, 2, 14, 0, tzinfo=IST)

    def t5(forecast: dict, probe: dict) -> list:
        alerts = check_triggers(
            forecast=forecast,
            probe=probe,
            prices=prices,
            backtest=_make_backtest(35),
            state=NotificationState(),
            now_ist=now_ist,
            calibration=cal_stub,
        )
        return [a for a in alerts if a.trigger_id == "T5"]

    assert t5(fc, failed_probe) == []
    assert len(t5({**fc, "model_fallback": True}, {})) == 1
