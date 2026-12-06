"""ADR 080 range backtest: no look-ahead, embargo, and the metrics are correct (synthetic data, no network)."""

from __future__ import annotations

import math

import numpy as np
import pytest
from scripts import analysis_range_methods as arm


@pytest.fixture(autouse=True)
def _small_e5(monkeypatch: pytest.MonkeyPatch) -> None:
    # keep the quantile-regression window small so the tests stay fast; the real values are the frozen ones
    monkeypatch.setattr(arm, "E5_WINDOW", 120)
    monkeypatch.setattr(arm, "E5_MIN", 60)


def _series(n: int = 650, seed: int = 42) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    r = rng.normal(0, 0.008, n)
    logp = np.cumsum(r)
    gvz = np.full(n, 0.15 / math.sqrt(252)) * (1 + 0.1 * rng.normal(size=n))
    return logp, np.abs(gvz)


def test_ewma_volatility_has_no_look_ahead() -> None:
    r = np.random.default_rng(42).normal(0, 0.01, 200)
    a = arm.ewma_vol(r, 10)
    r2 = r.copy()
    r2[120:] *= 50  # change only the future
    b = arm.ewma_vol(r2, 10)
    assert np.allclose(a[:120], b[:120])
    assert not np.allclose(a[120:], b[120:])


def test_conformal_quantile_uses_only_resolved_origins_and_the_right_order_statistic() -> None:
    z = np.arange(1, 101, dtype=float)
    # t = 100, h = 1: resolved origins are 0..99, the last 60 are z[40:100] = 41..100; k = ceil(0.8 x 61) = 49 -> 89
    assert arm.conformal_q(z, 100, 1) == 89.0
    # the embargo: origins t-h+1..t are unresolved, so changing them cannot move q
    h = 3
    changed = z.copy()
    changed[100 - h + 1 : 101] = 1e9
    assert arm.conformal_q(changed, 100, h) == arm.conformal_q(z, 100, h)
    assert math.isnan(arm.conformal_q(z, 10, 1))  # fewer than 20 resolved origins


@pytest.mark.parametrize("h", [1, 3, 5])
def test_a_band_at_an_origin_does_not_change_when_later_data_is_removed(h: int) -> None:
    logp, gvz = _series()
    t = 420
    full = arm.bands_for_horizon(logp, gvz, h)
    cut = arm.bands_for_horizon(logp[: t + h + 1], gvz[: t + h + 1], h)
    for m in arm.METHODS:
        assert np.isfinite(full[m][t])
        assert full[m][t] == pytest.approx(cut[m][t], rel=1e-9), m


def test_wilson_and_winkler_known_values() -> None:
    lo, hi = arm.wilson(10, 20)
    assert lo + hi == pytest.approx(1.0)
    assert arm.wilson(0, 20)[0] == pytest.approx(0.0, abs=1e-12)
    assert arm.wilson(20, 20)[1] == pytest.approx(1.0, abs=1e-12)
    w = np.array([1.0, 1.0, 1.0])
    y = np.array([0.0, 1.5, -3.0])
    assert arm.winkler_sym(w, y).tolist() == pytest.approx([2.0, 2.0 + 10 * 0.5, 2.0 + 10 * 2.0])


def test_dm_test_direction_lag_and_a_null() -> None:
    rng = np.random.default_rng(42)
    better = 0.2 + rng.normal(0, 1, 400)  # challenger better on average
    worse = -0.2 + rng.normal(0, 1, 400)
    null = rng.normal(0, 1, 400)
    rb, rw, rn = arm.hac_dm(better, 5), arm.hac_dm(worse, 5), arm.hac_dm(null, 5)
    assert rb["p"] < 0.05 and rw["p"] > 0.95
    assert 0.02 < rn["p"] < 0.98
    assert rb["lag"] == math.floor(4 * (400 / 100) ** (2 / 9)) == 5
    assert math.isnan(arm.hac_dm(np.ones(10), 5)["p"])  # too few


def test_regime_flag_uses_only_data_strictly_before() -> None:
    slow = np.abs(np.random.default_rng(42).normal(0.01, 0.003, 700))
    a = arm.volatile_flag(slow)
    s2 = slow.copy()
    s2[600:] *= 10
    b = arm.volatile_flag(s2)
    assert np.array_equal(a[:600], b[:600], equal_nan=True)
    assert np.isnan(a[:250]).all()


def test_evaluate_on_a_constant_volatility_walk_covers_about_80_percent_and_reports_the_gates() -> (
    None
):
    logp, gvz = _series()
    res = arm.evaluate(logp, gvz)
    assert res["common_origins"] > 100
    for m in arm.METHODS:
        pooled = res["tables"][m]["pooled_all"]
        assert 0.70 < pooled["coverage"] < 0.90, (m, pooled["coverage"])
    for c in arm.CHALLENGERS:
        t = res["tests_vs_current"][c]
        assert set(t["gates"]) == {
            "coverage_in_0.72_0.88",
            "wilson_contains_0.80",
            "width_le_1.10x_current",
        }
        assert 0.0 <= t["p"] <= 1.0
    # derived numbers only: nothing in the report is a price level
    flat = str(res)
    assert "1e+" not in flat
