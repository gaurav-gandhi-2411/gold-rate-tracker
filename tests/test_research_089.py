"""ADR 089's frozen rule and its two-stage analysis, on synthetic data only (no network, no real rate)."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from ml import experiment_family_089 as ef
from scripts import analysis_anchored_p4_r4 as ap
from scripts import analysis_research_089 as rs
from scripts.analysis_range_methods import hac_dm

ROOT = Path(__file__).resolve().parent.parent
DAYS = 130


def world(
    seed: int = 42, days: int = DAYS, lag_h: int = 0, revert: float = 0.0, prem_sd: float = 0.002
) -> rs.World:
    rng = np.random.default_rng(seed)
    start = datetime(2025, 1, 1, tzinfo=UTC).timestamp()
    n = 24 * (int(days * 1.45) + 10)
    known = start + 3600.0 * np.arange(n)
    lg = np.cumsum(rng.normal(0, 0.002, n))
    lr = np.cumsum(rng.normal(0, 0.0004, n))
    logp = lg + lr
    events = []
    prem = 0.0
    for d in pd.bdate_range("2025-01-08", periods=days):
        for kind, hh, mm in (("am", 6, 30), ("pm", 11, 30)):
            ft = datetime(d.year, d.month, d.day, hh, mm, tzinfo=UTC)
            j = int(np.searchsorted(known, ft.timestamp() - 3600.0 * lag_h, side="right")) - 1
            prem = (1 - revert) * prem + float(rng.normal(0, prem_sd)) if revert else 0.0
            events.append((ft, kind, pd.Timestamp(d), 800.0 * float(np.exp(logp[j] + prem))))
    g_ts = start + 86400.0 * np.arange(n // 24) + 22 * 3600
    pax = (known, lg + rng.normal(0, 0.0002, n))
    return rs.World(events, known, lg, lr, g_ts, np.full(n // 24, 0.15), pax)


@pytest.fixture(scope="module")
def plain() -> rs.Origins:
    return rs.Origins(world(prem_sd=0.003, revert=0.5))


CHOSEN = {
    "fix_time": {"am": 1, "pm": "mid"},
    "premium_pull": {"half_life_fixes": 10, "window": 120},
    "robust_beta": {"loss": "lad", "window": 120, "group": "fix"},
}


def test_the_rule_is_frozen_and_the_adr_carries_its_hash() -> None:
    assert ef.rule_hash() == ef.RULE_SHA256
    adr = next((ROOT / "docs" / "adr").glob("089-*.md")).read_text(encoding="utf-8")
    assert ef.RULE_SHA256 in adr


def test_the_family_is_as_large_as_registered() -> None:
    assert len(rs.POINTS) == 9 and len(rs.RANGES) == 2
    assert "all 31 tests" in ef.RULE["family"]["control"]
    assert 9 + 4 + 18 == 31


def test_the_split_is_in_the_past_of_every_forward_record() -> None:
    assert rs.DESIGN_END < rs.HOLDOUT_FROM < rs.CUTOFF == rs.epoch("2026-12-14T00:00:00Z")


def test_no_forward_record_is_named_in_the_code() -> None:
    src = (ROOT / "scripts" / "analysis_research_089.py").read_text(encoding="utf-8")
    assert not re.search(r"adr08[2-8]_shadow|shadow_08|nextfix_intraday_shadow|shadow-data", src)


def test_p4_here_is_adr_081s_p4_and_offset_zero_is_p4(plain: rs.Origins) -> None:
    b = rs.baselines(plain)  # raises if the two P4 differ
    assert b["scored"].sum() > 100
    x = rs.x_fix_time(plain, {"am": 0, "pm": 0})
    assert np.allclose(x, plain.wpre)
    assert np.allclose(plain.xg + plain.xr, plain.wpre)
    same = rs.c_slope(plain, b["P4"], rs.P4_SLOPE)
    ok = np.isfinite(b["P4"])
    assert np.allclose(same[ok], b["P4"][ok])


def every_centre(o: rs.Origins) -> dict[str, np.ndarray]:
    p4 = rs.p4_centre(o)
    out = {}
    for name in rs.POINTS:
        grid = rs.grid_of(name, "points")
        for spec in (grid[0], grid[-1]) if o.n < 900 else (grid[-1],):
            out[f"{name} {json.dumps(spec)}"] = rs.centre(o, p4, name, spec, CHOSEN)
    b = rs.baselines(o)
    for name in rs.RANGES:
        spec = {**rs.grid_of(name, "ranges")[-1], "window": 150}
        out[name] = rs.half_width(o, b, name, spec)
    return out


def test_nothing_changes_when_only_the_future_changes() -> None:
    """The leak check: rates and prices after a moment are replaced; no forecast issued before it may move."""
    w = world(days=100, prem_sd=0.003, revert=0.5)
    a = rs.Origins(w)
    moment = float(np.quantile(a.t, 0.8))
    later = w.known > moment
    rng = np.random.default_rng(7)
    lg = w.lg + later * rng.normal(0, 0.05, len(w.lg))
    lr = w.lr + later * rng.normal(0, 0.05, len(w.lr))
    ev = [(t, k, d, v * (1.3 if t.timestamp() > moment else 1.0)) for t, k, d, v in w.events]
    pax = (w.paxg[0], w.paxg[1] + later * 0.2)
    b = rs.Origins(rs.World(ev, w.known, lg, lr, w.gvz_ts, w.gvz, pax))
    ia, ib = np.flatnonzero(a.t <= moment), np.flatnonzero(b.t <= moment)
    # an origin whose target lies in the changed part can drop out of neither list: same keys
    assert [(a.t[i], a.ft[i]) for i in ia] == [(b.t[i], b.ft[i]) for i in ib]
    ca, cb = every_centre(a), every_centre(b)
    for k in ca:
        assert np.array_equal(ca[k][ia], cb[k][ib], equal_nan=True), k


def test_the_design_stage_sees_nothing_from_the_split_on() -> None:
    w = world()
    before = float(w.known[len(w.known) // 2])
    c = w.cut(before)
    assert c.known.max() < before and max(c.times) < before and c.gvz_ts.max() < before
    assert c.paxg[0].max() < before


def test_an_older_effective_time_is_found_when_the_rate_is_set_from_one() -> None:
    o = rs.Origins(world(lag_h=2, prem_sd=0.0))
    p4 = rs.p4_centre(o)
    m = np.isfinite(p4)
    err = {
        k: rs.per_fix(
            o, np.abs(o.y - rs.p4_centre(o, rs.x_fix_time(o, {"am": k, "pm": k}))), m
        ).mean()
        for k in (0, 1, 2, 3)
    }
    assert min(err, key=lambda k: err[k]) == 2
    scan = rs.fix_scan(o.w.events, o.w.known, o.w.logp, [30 + 60 * k for k in range(5)], 1e4)
    assert scan["am"]["best_minutes_before"] == scan["pm"]["best_minutes_before"] == 150


def test_the_pull_helps_when_the_premium_reverts() -> None:
    o = rs.Origins(world(prem_sd=0.01, revert=0.8))
    p4 = rs.p4_centre(o)
    m = np.isfinite(p4)
    c = rs.c_premium(o, p4, {"half_life_fixes": 20, "window": 120})
    e0, e1 = np.abs(o.y - p4), np.abs(o.y - c)
    assert rs.per_fix(o, e1, m).mean() < 0.95 * rs.per_fix(o, e0, m).mean()


def test_a_duty_change_restarts_the_premium_history() -> None:
    w = world(prem_sd=0.003, revert=0.5)
    day = ap.pd_ts_key(w.events[150][2])
    o = rs.Origins(w)
    before = rs.pull_feature(o, 10)
    w.duty = [day]
    after = rs.pull_feature(o, 10)
    ld = np.array([ap.pd_ts_key(d) for d in o.ldate])
    assert np.array_equal(before[ld < day], after[ld < day])
    first = np.flatnonzero(ld >= day)[0]
    assert after[first] == 0.0 != before[first]


def test_slopes() -> None:
    x = np.array([1.0, 2.0, -1.0, 3.0, 1.0])
    assert rs.slope(x, 0.8 * x, "ols") == pytest.approx(0.8) == rs.slope(x, 0.8 * x, "lad")
    y = 0.8 * x
    y[4] = 50.0  # one outlier moves least squares, not least absolute deviations
    assert rs.slope(x, y, "lad") == pytest.approx(0.8) and rs.slope(x, y, "ols") == 1.5
    assert rs.slope(x, -x, "ols") == rs.slope(x, -x, "lad") == 0.0


def test_adaptive_conformal_widens_after_misses(plain: rs.Origins) -> None:
    b = rs.baselines(plain)
    spec = {"scale": "E3c", "window": 60, "gamma": 0.05}
    scale = plain.sig * np.sqrt(plain.hours)
    calm = rs.h_adaptive(plain, b["e"], scale, {**spec, "gamma": 0.0})
    # gamma 0 is plain conformal: ADR 081's E3c
    ok = b["scored"].astype(bool)
    assert np.allclose(calm[ok], b["E3c"][ok])
    e = b["e"].copy()
    late = np.flatnonzero(np.isfinite(e))[-200:]
    e[late] *= 6  # a wild spell
    fixed = rs.h_adaptive(plain, e, scale, {**spec, "gamma": 0.0})
    moving = rs.h_adaptive(plain, e, scale, spec)
    tail = late[60:]
    tail = tail[np.isfinite(fixed[tail])]
    assert (np.abs(e[tail]) <= moving[tail]).mean() >= (np.abs(e[tail]) <= fixed[tail]).mean()
    assert moving[tail].mean() > fixed[tail].mean()


def test_the_test_statistic_is_the_one_of_adr_080() -> None:
    d = np.random.default_rng(1).normal(0.2, 1, 90)
    ref = hac_dm(d, 1)
    got = rs.dm_one_sided(d)
    assert got["p"] == pytest.approx(ref["p"]) and got["stat"] == pytest.approx(ref["stat"])
    assert rs.dm_one_sided(d[:19])["p"] == 1.0 and rs.dm_one_sided(np.zeros(50))["p"] == 1.0
    lo, hi = rs.boot_ci(d)
    assert lo < d.mean() < hi


def test_design_then_holdout_end_to_end(plain: rs.Origins, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(ef.RULE["points"]["fix_time"], "grid", {"am": [0, 1], "pm": ["mid", 0]})
    monkeypatch.setitem(
        ef.RULE["points"]["state_beta"], "grid", {"states": [["size"]], "lambda": [3.0]}
    )
    monkeypatch.setitem(
        ef.RULE["ranges"]["quantile_regression"], "grid", {"window": [150], "recentre": [True]}
    )
    d = rs.design(plain)
    sel = json.loads(json.dumps(d["selection"]))
    sel["rule_sha256"] = ef.RULE_SHA256
    assert set(sel["points"]) == set(rs.POINTS) and set(sel["ranges"]) == set(rs.RANGES)
    monkeypatch.setattr(rs, "HOLDOUT_FROM", float(np.quantile(plain.t, 0.6)))
    monkeypatch.setattr(rs, "CUTOFF", float(plain.ft.max()) + 1)
    sel["points"]["rupee"]["dropped"] = True
    r = rs.holdout(plain, sel)
    assert len(r["family"]) == 31
    assert sum(v["reject_primary_13"] is not None for v in r["family"].values()) == 13
    assert r["family"]["rupee vs P4"]["p"] == 1.0 and "vs_P4" not in r["points"]["rupee"]
    assert set(r["winners"]) <= set(rs.POINTS) | set(rs.RANGES)
    assert json.dumps(r)
    sel["rule_sha256"] = "x"
    with pytest.raises(SystemExit):
        rs.holdout(plain, sel)


def test_a_stage_runs_only_when_it_may(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rs, "shard", lambda stage: {"stage": stage})
    monkeypatch.setattr(rs, "SELECTION", tmp_path / "selection.json")
    monkeypatch.setattr(rs, "HOLDOUT", tmp_path / "holdout.json")
    with pytest.raises(SystemExit):
        rs.main(["--shard", "holdout", "--out", str(tmp_path / "o")])
    assert rs.main(["--shard", "design", "--out", str(tmp_path / "o")]) == 0
    (tmp_path / "selection.json").write_text("{}", encoding="utf-8")
    with pytest.raises(SystemExit):
        rs.main(["--shard", "design", "--out", str(tmp_path / "o")])
    (tmp_path / "holdout.json").write_text("{}", encoding="utf-8")
    with pytest.raises(SystemExit):
        rs.main(["--shard", "holdout", "--out", str(tmp_path / "o")])
