"""ADR 081 P4/R4 backtest on synthetic data: causality, beta recovery, band sizing, test plumbing (no network)."""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pandas as pd
from scripts import analysis_anchored_p4_r4 as ap

DAYS = 150


def _world(prem_sd: float = 0.0, seed: int = 42, loading: float = 1.0):
    rng = np.random.default_rng(seed)
    start = datetime(2024, 1, 1, tzinfo=UTC).timestamp()
    n = 24 * (DAYS + 10)
    known = start + 3600.0 * np.arange(n)
    logp = np.cumsum(rng.normal(0, 0.002, n))
    days = pd.bdate_range("2024-01-08", periods=DAYS)
    prem = rng.normal(0, prem_sd, 2 * DAYS)
    events = []
    k = 0
    for d in days:
        for kind, hh, mm in (("am", 6, 30), ("pm", 11, 30)):
            ft = datetime(d.year, d.month, d.day, hh, mm, tzinfo=UTC)
            j = int(np.searchsorted(known, ft.timestamp(), side="right")) - 1
            events.append(
                (ft, kind, pd.Timestamp(d), 800.0 * float(np.exp(loading * logp[j] + prem[k])))
            )
            k += 1
    gvz_ts = start + 86400.0 * np.arange(DAYS + 10) + 22 * 3600
    gvz_val = np.full(DAYS + 10, 0.15)
    return events, known, logp, gvz_ts, gvz_val


def _origins(**kw):
    events, known, logp, gts, gv = _world(**kw)
    slow, fast = ap.hourly_features(known, logp)
    return events, ap.build_origins(events, known, logp, slow, fast, gts, gv)


def test_origins_decompose_y_and_carry_the_live_folds_base() -> None:
    _events, o = _origins(prem_sd=0.01)
    assert len(o) > 500
    for x in o[:200]:
        assert abs(x["wpre"] + x["wpost"] + x["r"] - x["y"]) < 1e-12
        assert x["t"] < x["ft"] and x["hours"] <= 14
    pm = [x for x in o if x["fix"] == "PM" and x["pm0_date"] is not None]
    assert pm and all(x["base"] is not None for x in pm)
    slot0 = [x for x in pm if x["slot"] == 0 and x["d"].dayofweek > 0]
    assert slot0 and all(abs(x["base"]) < 1e-12 for x in slot0)  # last fix = PM fix of d0


def test_beta_recovers_full_pass_through_when_the_fix_tracks_the_world() -> None:
    _, o = _origins(prem_sd=0.0)
    rows = ap.score(o)
    assert len(rows) > 100
    assert abs(np.median([r["beta"] for r in rows]) - 1.0) < 0.05


def test_beta_is_clipped_to_the_registered_range() -> None:
    _, o = _origins(prem_sd=0.0, loading=-2.0)  # fix moves against the world: LS beta negative
    rows = ap.score(o)
    assert rows and all(0.0 <= r["beta"] <= 1.5 for r in rows)
    assert np.median([r["beta"] for r in rows]) == 0.0


def test_walk_forward_rows_do_not_change_when_later_fixes_change() -> None:
    events, known, logp, gts, gv = _world(prem_sd=0.01)
    slow, fast = ap.hourly_features(known, logp)
    base = ap.score(ap.build_origins(events, known, logp, slow, fast, gts, gv))
    cut = len(events) - 40
    mutated = [(ft, k, d, v * (3.0 if i >= cut else 1.0)) for i, (ft, k, d, v) in enumerate(events)]
    later = ap.score(ap.build_origins(mutated, known, logp, slow, fast, gts, gv))
    first_changed_ft = events[cut][0].timestamp()
    a = {(r["ft"], r["slot"]): r for r in base if r["t"] < first_changed_ft}
    b = {(r["ft"], r["slot"]): r for r in later if r["t"] < first_changed_ft}
    assert a and a.keys() == b.keys()
    for k in a:
        assert (
            a[k]["beta"] == b[k]["beta"] and a[k]["wE"] == b[k]["wE"] and a[k]["wR"] == b[k]["wR"]
        )


def test_bands_cover_near_nominal_and_r4_adds_the_premium_term() -> None:
    _, o = _origins(prem_sd=0.01)
    rows = ap.score(o)
    cov_e = np.mean([abs(r["e"]) <= r["wE"] for r in rows])
    cov_r = np.mean([abs(r["e"]) <= r["wR"] for r in rows])
    assert 0.65 < cov_e < 0.95 and 0.65 < cov_r < 0.95
    # with a large premium, the world-only band is dominated by the premium and R4 is wider where hours are few
    near = [r for r in rows if r["bucket"] == "[1,3]"]
    far = [r for r in rows if r["bucket"] == "(10,14]"]
    assert np.mean([r["wR"] / r["wE"] for r in near]) >= np.mean([r["wR"] / r["wE"] for r in far])


def test_evaluate_end_to_end_reports_four_tests_and_gates() -> None:
    events, known, logp, gts, gv = _world(prem_sd=0.01)
    pm = [e for e in events if e[1] == "pm"]
    daily = pd.DataFrame(
        {
            "d0": [pm[i][2] for i in range(len(pm) - 1)],
            "d1": [pm[i + 1][2] for i in range(len(pm) - 1)],
            "err_P3": [abs(pm[i][3] - pm[i + 1][3]) for i in range(len(pm) - 1)],
        }
    )
    live = {str(pm[i][2])[:10]: {"half": 0.02, "pred": 0.0} for i in range(len(pm) - 1)}
    out = ap.evaluate(events, known, logp, gts, gv, daily, live)
    assert out["origins_scored"] > 100
    assert set(out["tests"]) == {
        "Q1_P4_vs_P3",
        "Q2_P4_vs_hold",
        "Q3_R4_vs_current",
        "Q4_R4_vs_E3_centered_P4",
    }
    assert set(out["bands"]["gates"]) == {"E3_centered_P4", "R4"}
    assert out["tests"]["Q2_P4_vs_hold"]["n"] > 30
    # P4 anchors on the world move, so on a world-driven series it beats holding the last fix
    assert out["tests"]["Q2_P4_vs_hold"]["mean_diff"] > 0


def test_winkler_interval_known_values() -> None:
    lo, hi = np.array([-1.0]), np.array([1.0])
    assert ap.winkler_interval(lo, hi, np.array([0.0]))[0] == 2.0
    assert abs(ap.winkler_interval(lo, hi, np.array([1.5]))[0] - (2.0 + 10 * 0.5)) < 1e-12
