"""End-to-end chain test for the calibration unlock path.

The calibration unlock (~2026-06-12) will be the first time this code path
has ever run in production.  This test walks the surviving links in a single
sequence, with one assertion per link, to catch silent no-ops before they
hit production.

Chain under test:
  Link 1: run_refit_if_needed() fires when overlap >= 30 -> calibration.json
           written with valid=True, real slope/intercept
  Link 4: inference.main() with the refit-produced calibration.json writes forecast.json
           (it used to carry a chronos_companion block; that was retired, ADR 084, so the old
           Links 2, 3 and 5 -- the companion applying the calibration to its horizon -- are gone)
  Link 6: check_triggers() with the valid calibration fires T6 (once-ever
           "calibration unlocked" notification) when state is fresh

Also tested:
  - T6 is permanently suppressed after first send (lifetime dedup)
  - Quiet-hours edge: T6 queued during quiet hours → stamped (won't re-queue)
"""

from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import ml.calibration as cal
import ml.inference as inf
import ml.sources.grt as grt_mod
import ml.sources.malabar as malabar_mod
import pandas as pd
import pytest
from ml.notifications import (
    NotificationState,
    _stamp_ist_dedup,
    check_triggers,
    queue_for_quiet_hours,
    send_pending,
)
from ml.sources.base import SourceNetworkError

IST = ZoneInfo("Asia/Kolkata")


def _raise_network(*_a, **_k) -> None:
    raise SourceNetworkError("test: network disabled")


def _disable_fusion(monkeypatch) -> None:
    """Never let a unit test hit the real network via the tier-3 fusion fallback."""
    monkeypatch.setattr(grt_mod, "fetch_grt", _raise_network)
    monkeypatch.setattr(malabar_mod, "fetch_malabar", _raise_network)


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------


def _iso_dates(n: int, start: str = "2026-01-02") -> list[str]:
    base = pd.Timestamp(start)
    return [(base + pd.Timedelta(days=i)).strftime("%Y-%m-%d") for i in range(n)]


def _write_ibja_parquet(path, dates: list[str]) -> None:
    """Write ibja_rates.parquet with pm_916 in Rs/10g.

    ibja_per_g = 14000 + i*10 → pm_916 stored as (ibja_per_g * 10).
    """
    ibja_per_g = [14000.0 + i * 10 for i in range(len(dates))]
    df = pd.DataFrame({"date": dates, "pm_916": [v * 10 for v in ibja_per_g]})
    df.to_parquet(path, index=False)


def _write_prices_json(path, dates: list[str]) -> None:
    """Write prices.json with tanishq_22k ≈ 1.02 * ibja_per_g + 100.

    Using a non-trivial linear relationship ensures slope≠1 and intercept≠0
    after fitting, so the horizon transform produces values that differ from
    the raw IBJA forecast (Link 3 can assert the math ran).
    """
    readings = [
        {
            "timestamp": f"{d}T12:00:00.000Z",
            "22k": round(1.02 * (14000.0 + i * 10) + 100.0, 2),
            "24k": 15500.0,
            "18k": 12500.0,
            "source": "chain-test",
        }
        for i, d in enumerate(dates)
    ]
    path.write_text(json.dumps(readings))


def _write_stub_calibration(path, valid: bool = False, n_observations: int = 21) -> None:
    path.write_text(
        json.dumps(
            {
                "valid": valid,
                "n_observations": n_observations,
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


def _make_backtest(n_folds: int = 35) -> dict:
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
    return {"n_folds": n_folds, "mae_5d_avg_naive": 249.5, "folds": folds}


def _ist(year: int, month: int, day: int, hour: int = 14, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=IST)


# ---------------------------------------------------------------------------
# CHAIN TEST — the surviving links in one sequence
# ---------------------------------------------------------------------------


def test_calibration_unlock_chain_end_to_end(tmp_path, monkeypatch):
    """Walk the surviving links of the calibration unlock chain in a single test.

    Uses data flowing from one link to the next (refit output → inference input)
    rather than independent mock dicts per link.  Any format mismatch between
    what run_refit_if_needed() writes and what inference.py reads will surface here.
    """
    dates_30 = _iso_dates(30)
    _write_ibja_parquet(tmp_path / "ibja_rates.parquet", dates_30)
    _write_prices_json(tmp_path / "prices.json", dates_30)
    _write_stub_calibration(tmp_path / "calibration.json", valid=False, n_observations=21)
    (tmp_path / "backtest.json").write_text(json.dumps(_make_backtest(35)))
    # No notification_state.json → load_state returns fresh NotificationState
    # (last_t6_fired_date_ist == "")

    # -- LINK 1: run_refit_if_needed writes calibration.json valid=True --
    result = cal.run_refit_if_needed(data_dir=tmp_path)
    assert result is True, "Link 1 FAIL: run_refit_if_needed() did not report a refit"

    cal_dict = json.loads((tmp_path / "calibration.json").read_text())
    assert cal_dict["valid"] is True, "Link 1 FAIL: calibration.json valid is not True"
    assert cal_dict["slope"] is not None, "Link 1 FAIL: calibration.json slope is None"
    assert cal_dict["intercept"] is not None, "Link 1 FAIL: calibration.json intercept is None"
    assert cal_dict["n_observations"] == 30, "Link 1 FAIL: wrong n_observations"
    backtest = json.loads((tmp_path / "backtest.json").read_text())

    # -- LINK 4: inference.main() with the refit calibration.json writes forecast.json --
    monkeypatch.setattr(inf, "DATA_DIR", tmp_path)
    monkeypatch.setattr("ml.notifications.STATE_PATH", tmp_path / "notification_state.json")
    _disable_fusion(monkeypatch)  # fixture IBJA dates read as stale vs wall-clock "now"

    inf.main()

    fc = json.loads((tmp_path / "forecast.json").read_text())
    assert "chronos_companion" not in fc, "Link 4 FAIL: the retired companion block is back"
    assert fc["headline"]["method"] == "naive_flat_hold", "Link 4 FAIL: wrong headline"
    assert isinstance(fc["predicted_22k"], int), "Link 4 FAIL: forecast.json has no prediction"

    # -- LINK 6: T6 fires when check_triggers() sees the valid calibration --
    prices_raw = json.loads((tmp_path / "prices.json").read_text())
    state = NotificationState()  # fresh: last_t6_fired_date_ist == ""
    now_ist = _ist(2026, 6, 12, 10, 0)  # daytime IST, not quiet hours
    alerts = check_triggers(
        forecast={},
        probe={},
        prices=prices_raw,
        backtest=backtest,
        state=state,
        now_ist=now_ist,
        calibration=cal_dict,
    )
    t6_alerts = [a for a in alerts if a.trigger_id == "T6"]
    assert len(t6_alerts) == 1, (
        f"Link 6 FAIL: expected exactly 1 T6 alert, got {len(t6_alerts)}. "
        "T6 has never fired in production; if this fails the notification will be silently dropped."
    )
    assert t6_alerts[0].priority == 3, "Link 6 FAIL: T6 priority wrong"
    assert "30" in t6_alerts[0].body, "Link 6 FAIL: n_observations not in T6 body"
    assert "₹" not in t6_alerts[0].body, "Link 6 FAIL: rupee symbol in T6 body (not ASCII-safe)"


# ---------------------------------------------------------------------------
# Link 6 detail: T6 lifetime dedup — does not fire again after send
# ---------------------------------------------------------------------------


def test_t6_lifetime_dedup_after_unlock(monkeypatch):
    """T6 must not fire again on any subsequent run after first send.

    This is the once-ever constraint. If state is persisted correctly, the
    production CI will never send a second T6 — even months later.
    """
    mock_resp = __import__("unittest.mock", fromlist=["MagicMock"]).MagicMock()
    mock_resp.status = 200
    mock_resp.__enter__ = lambda s: mock_resp
    mock_resp.__exit__ = lambda s, *a: False
    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout=None: mock_resp)
    monkeypatch.setenv("NTFY_TOPIC", "chain-test-topic")

    cal_valid = {"valid": True, "n_observations": 30, "slope": 1.02, "intercept": 50.0}
    probe = {"status": "success"}
    prices = [{"timestamp": "2026-06-12T10:00:00.000Z", "22k": 14500, "24k": 15000, "18k": 12000}]
    backtest = {"n_folds": 30, "folds": [], "mae_5d_avg_naive": 249.5}
    state = NotificationState()
    now_ist = _ist(2026, 6, 12)

    # First run: T6 fires
    alerts = check_triggers({}, probe, prices, backtest, state, now_ist, calibration=cal_valid)
    t6 = [a for a in alerts if a.trigger_id == "T6"]
    assert len(t6) == 1, "T6 must fire on first-ever unlock"

    send_pending(t6, state, now_ist)
    assert state.last_t6_fired_date_ist == "2026-06-12"

    # Second run: same day — must not fire
    alerts2 = check_triggers({}, probe, prices, backtest, state, now_ist, calibration=cal_valid)
    assert not any(a.trigger_id == "T6" for a in alerts2), (
        "T6 fired twice same day — lifetime dedup broken"
    )

    # Third run: next day — must still not fire (lifetime, not daily dedup)
    next_day = _ist(2026, 6, 13)
    alerts3 = check_triggers({}, probe, prices, backtest, state, next_day, calibration=cal_valid)
    assert not any(a.trigger_id == "T6" for a in alerts3), (
        "T6 fired on day 2 after initial send — lifetime dedup broken"
    )


# ---------------------------------------------------------------------------
# Link 6 edge: T6 during quiet hours → queued + stamped → does not re-queue
# ---------------------------------------------------------------------------


def test_t6_queued_during_quiet_hours_not_requeued():
    """If the unlock happens during quiet hours, T6 is queued exactly once.

    The stamp-on-queue fix from PR #55 applies to T6 (via _stamp_ist_dedup).
    A second quiet-hours CI run must see the stamp and NOT append another T6.

    Failure here means the once-ever T6 could send twice: once from the queue
    and once from a re-generated alert if the stamp was not set at queue time.
    """
    cal_valid = {"valid": True, "n_observations": 30, "slope": 1.02, "intercept": 50.0}
    probe = {"status": "success"}
    prices = [{"timestamp": "2026-06-12T10:00:00.000Z", "22k": 14500, "24k": 15000, "18k": 12000}]
    backtest = {"n_folds": 30, "folds": [], "mae_5d_avg_naive": 249.5}
    state = NotificationState()
    quiet_ist = _ist(2026, 6, 12, 23, 30)  # 23:30 IST — quiet hours

    # Run 1: quiet hours, T6 eligible
    alerts_r1 = check_triggers({}, probe, prices, backtest, state, quiet_ist, calibration=cal_valid)
    t6_r1 = [a for a in alerts_r1 if a.trigger_id == "T6"]
    assert len(t6_r1) == 1, "T6 must fire on first eligible run (even in quiet hours)"
    assert t6_r1[0].bypass_quiet is False, "T6 must have bypass_quiet=False (queued, not sent)"

    # Simulate what main() does: queue + stamp
    state = queue_for_quiet_hours(t6_r1, state)
    _stamp_ist_dedup("T6", state, quiet_ist)

    assert state.last_t6_fired_date_ist == "2026-06-12", (
        "T6 stamp not set after queue — subsequent quiet-hours run will re-generate T6"
    )
    assert len(state.queued) == 1, "Queue must hold exactly 1 T6"

    # Run 2: still quiet hours — T6 must NOT re-fire (stamp already set)
    quiet_ist_r2 = _ist(2026, 6, 13, 4, 30)  # 04:30 IST next calendar day — still quiet
    alerts_r2 = check_triggers(
        {}, probe, prices, backtest, state, quiet_ist_r2, calibration=cal_valid
    )
    assert not any(a.trigger_id == "T6" for a in alerts_r2), (
        "T6 re-queued on second quiet-hours run — stamp-on-queue not applied to T6"
    )
    assert len(state.queued) == 1, "Queue must still hold exactly 1 T6 (no duplicate)"


# ---------------------------------------------------------------------------
# Calibration fit: the refit-produced params are not the identity
# ---------------------------------------------------------------------------


def test_refit_produces_a_non_identity_calibration(tmp_path):
    """run_refit_if_needed() fits real (mock) data to a transform that is not the identity.

    (This was Link 3 of the chain: the companion's horizon values were calibrated with it. The
    companion is gone, ADR 084; the fit itself still feeds the calibrated band, so it stays pinned.)
    """
    dates_30 = _iso_dates(30)
    _write_ibja_parquet(tmp_path / "ibja_rates.parquet", dates_30)
    _write_prices_json(tmp_path / "prices.json", dates_30)
    _write_stub_calibration(tmp_path / "calibration.json", valid=False)

    cal.run_refit_if_needed(data_dir=tmp_path)
    cal_dict = json.loads((tmp_path / "calibration.json").read_text())

    slope = cal_dict["slope"]
    intercept = cal_dict["intercept"]

    # The test data has tanishq ≈ 1.02*ibja_per_g + 100 → slope≈1.02, intercept≈100
    # These must be non-identity: if slope=1.0 AND intercept=0.0, calibration is a no-op
    assert not (
        pytest.approx(slope, abs=0.001) == 1.0 and pytest.approx(intercept, abs=0.1) == 0.0
    ), (
        "Link 3 data setup error: refit produced identity transform (slope=1, intercept=0). "
        "tanishq and ibja prices are identical in test fixtures — adjust _write_prices_json."
    )
