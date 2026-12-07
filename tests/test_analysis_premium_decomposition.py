"""ADR 081 premium decomposition: W_pre + W_post + R = y exactly, R recovers a planted premium, known-at holds."""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pandas as pd
from scripts import analysis_premium_decomposition as apd


def _world(n_days: int = 60, seed: int = 42) -> tuple[list, pd.Series, np.ndarray]:
    rng = np.random.default_rng(seed)
    start = pd.Timestamp("2024-01-01", tz="UTC")
    idx = pd.date_range(start, periods=24 * (n_days + 6), freq="h")
    g = pd.Series(1000 * np.exp(np.cumsum(rng.normal(0, 0.002, len(idx)))), index=idx)
    days = pd.bdate_range("2024-01-08", periods=n_days)
    prem = rng.normal(0, 0.01, 2 * n_days)  # planted premium level at each fix
    events: list = []
    k = 0
    for d in days:
        for kind, hh, mm in (("am", 6, 30), ("pm", 11, 30)):
            ft = datetime(d.year, d.month, d.day, hh, mm, tzinfo=UTC)
            gv = float(g[g.index <= pd.Timestamp(ft)].iloc[-1])
            events.append((ft, kind, pd.Timestamp(d), gv * 0.8 * float(np.exp(prem[k]))))
            k += 1
    return events, g, prem


def test_the_three_parts_sum_to_y_and_r_recovers_the_planted_premium_change() -> None:
    events, g, prem = _world()
    rows = apd.origin_rows(events, g)
    assert len(rows) > 100
    assert np.allclose(rows["w_pre"] + rows["w_post"] + rows["r"], rows["y"])
    # R is the change of the planted premium between the last fix PUBLISHED at the issue time and the
    # target fix (for the after-close PM slot that is the previous PM fix: the next AM is not out yet)
    times = [e[0] for e in events]
    for _, r in rows.iterrows():
        i = next(
            k for k, e in enumerate(events) if e[2] == r["fix_date"] and e[1].upper() == r["fix"]
        )
        last = max(k for k, tm in enumerate(times) if tm <= r["t"])
        assert abs(r["r"] - (prem[i] - prem[last])) < 1e-9


def test_no_input_after_the_issue_time_is_used_for_w_pre() -> None:
    events, g, _ = _world()
    rows = apd.origin_rows(events, g)
    t = rows["t"].iloc[10]
    g2 = g.copy()
    g2[g2.index > pd.Timestamp(t)] *= 3.0  # a shock after the issue time
    rows2 = apd.origin_rows(events, g2)
    a = rows.iloc[10]
    b = rows2[
        (rows2["fix_date"] == a["fix_date"])
        & (rows2["fix"] == a["fix"])
        & (rows2["slot"] == a["slot"])
    ].iloc[0]
    assert a["w_pre"] == b["w_pre"]  # known at the issue time


def test_a_stale_bar_drops_the_origin() -> None:
    events, g, _ = _world()
    full = len(apd.origin_rows(events, g))
    holes = g[~((g.index.hour >= 22) | (g.index.hour <= 4))]  # a 7-hour overnight closure every day
    assert len(apd.origin_rows(events, holes)) < full


def test_shares_sum_to_one_and_split_correctly() -> None:
    w = np.array([0.01, -0.02, 0.015, 0.0])
    r = np.array([0.0, 0.0, 0.0, 0.0])
    s = apd.shares(w, r)
    assert abs(s["share_world_post"] - 1.0) < 1e-12 and s["share_premium_residual"] == 0.0
    r2 = np.array([0.02, -0.01, 0.005, 0.01])
    s2 = apd.shares(w, r2)
    total = s2["share_world_post"] + s2["share_premium_residual"] + s2["share_cross_term"]
    assert abs(total - 1.0) < 1e-12


def test_miss_attribution_classifies_each_miss() -> None:
    fc = pd.DataFrame(
        {
            "regime": ["calm"] * 5,
            "hit": [True, False, False, False, False],
            "half": [0.01] * 5,
            "w_post": [0.0, 0.02, 0.0, 0.02, 0.0],
            "r": [0.0, 0.0, 0.02, 0.02, 0.0],
            "y_matches_fold": [True] * 5,
        }
    )
    a = apd.miss_attribution(fc)["all"]
    assert (a["misses"], a["world_post_alone"], a["premium_alone"], a["both"], a["neither"]) == (
        4,
        1,
        1,
        1,
        1,
    )


def test_regime_flag_uses_only_earlier_volatility() -> None:
    ts = np.arange(300, dtype="int64") * 3_600_000_000_000
    vol = np.full(300, 0.001)
    vol[250:] = 0.01
    flags = apd.regime_flags(ts, vol, np.array([ts[200], ts[260]]))
    assert (
        flags[0] == "calm" or flags[0] == ""
    )  # equal to every prior value: not above the 67th percentile
    assert flags[1] == "volatile"
