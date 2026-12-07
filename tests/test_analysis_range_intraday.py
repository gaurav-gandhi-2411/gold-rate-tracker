"""ADR 080 intraday arm: hours-to-fix buckets, no look-ahead, resolved-only quantiles (synthetic, no network)."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest
from scripts import analysis_range_intraday as ari


@pytest.fixture(autouse=True)
def _small_e5(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ari, "E5_WINDOW", 100)
    monkeypatch.setattr(ari, "E5_MIN", 50)


def _hourly(
    days: int = 140, seed: int = 42
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Weekday-only hourly bars (24 h Mon-Fri), known 1 h after their stamp; a daily GVZ at 22:00Z."""
    rng = np.random.default_rng(seed)
    start = datetime(2026, 1, 5, tzinfo=UTC)  # a Monday
    stamps = [
        start + timedelta(days=d, hours=h)
        for d in range(days)
        for h in range(24)
        if (start + timedelta(days=d)).weekday() < 5
    ]
    known = np.array([(s + timedelta(hours=1)).timestamp() for s in stamps])
    logp = np.cumsum(rng.normal(0, 0.002, len(stamps)))
    gvz_ts = np.array([(start + timedelta(days=d, hours=22)).timestamp() for d in range(days)])
    gvz = np.full(days, 0.15)
    return known, logp, gvz_ts, gvz


def _origins(
    known: np.ndarray, logp: np.ndarray, gvz_ts: np.ndarray, gvz: np.ndarray
) -> list[dict]:
    r = np.diff(logp, prepend=logp[0])
    dt = np.diff(known, prepend=known[0]) / 3600
    valid = (dt > 0) & (dt <= ari.MAX_STALE_H)
    valid[0] = False
    return ari.build_origins(
        known,
        logp,
        ari.ewma_valid(r, valid, ari.HL_SLOW),
        ari.ewma_valid(r, valid, ari.HL_FAST),
        gvz_ts,
        gvz,
    )


@pytest.mark.parametrize(
    "h, expected",
    [
        (1.0, "[1,3]"),
        (3.0, "[1,3]"),
        (3.01, "(3,6]"),
        (6.0, "(3,6]"),
        (10.0, "(6,10]"),
        (14.0, "(10,14]"),
    ],
)
def test_bucket_boundaries(h: float, expected: str) -> None:
    assert ari.bucket_of(h) == expected


@pytest.mark.parametrize("unit", ["s", "ms", "us", "ns"])
def test_epoch_seconds_is_right_in_every_pandas_unit(unit: str) -> None:
    import pandas as pd

    idx = pd.date_range("2026-01-01", periods=3, freq="h", tz="UTC").as_unit(unit)
    got = ari.epoch_seconds(idx)
    assert got[0] == 1767225600.0
    assert np.diff(got).tolist() == [3600.0, 3600.0]


def test_epoch_seconds_fails_closed_on_an_implausible_value() -> None:
    import pandas as pd

    with pytest.raises(ValueError):
        ari.epoch_seconds(pd.DatetimeIndex(["1971-01-01"], tz="UTC"))


def test_bucket_outside_range_is_none() -> None:
    assert ari.bucket_of(0.99) is None
    assert ari.bucket_of(14.01) is None


def test_issue_times_map_to_the_registered_hours_and_buckets() -> None:
    o = _origins(*_hourly())
    by = {(x["fix"], round(x["hours"], 2)): x["bucket"] for x in o}
    assert by[("AM", 8.25)] == "(6,10]"  # after the US close for the AM fix
    assert by[("AM", 1.0)] == "[1,3]"  # 05:30Z
    assert by[("PM", 13.25)] == "(10,14]"  # after the US close for the PM fix
    assert by[("PM", 1.0)] == "[1,3]"  # 10:30Z


def test_origins_over_14_hours_and_weekend_gaps_are_dropped() -> None:
    o = _origins(*_hourly())
    assert max(x["hours"] for x in o) <= 14.0
    for x in o:
        issue = datetime.fromtimestamp(x["t"], UTC)
        fix = datetime.fromtimestamp(x["fix_t"], UTC)
        assert (fix - issue).total_seconds() / 3600 <= 14.0
        assert (
            issue.weekday() != 4 or issue.hour < 22
        )  # a Friday 22:15 issue targets Monday: 56 h, dropped


def test_features_at_an_origin_do_not_change_when_later_bars_are_removed() -> None:
    known, logp, gts, gvz = _hourly()
    full = _origins(known, logp, gts, gvz)
    target = full[len(full) // 2]
    cut = known <= target["fix_t"] + 3600  # keep only what is known up to the fix
    part = _origins(known[cut], logp[cut], gts, gvz)
    match = [p for p in part if p["t"] == target["t"] and p["fix_t"] == target["fix_t"]]
    assert len(match) == 1
    for k in ("slow", "fast", "gvz", "y", "hours"):
        assert match[0][k] == pytest.approx(target[k], rel=1e-12)


def test_conformal_quantile_ignores_origins_whose_fix_is_after_the_issue_time() -> None:
    origins = _origins(*_hourly())
    base = ari.widths(origins)
    i = len(origins) - 5
    changed = [dict(o) for o in origins]
    for j, o in enumerate(changed):
        if j != i and o["fix_t"] > origins[i]["t"] and o["t"] <= origins[i]["t"]:
            o["y"] = 1e3  # unresolved at the issue time: must not move the band at i
    again = ari.widths(changed)
    for m in ari.METHODS:
        assert again[m][i] == pytest.approx(base[m][i], rel=1e-12, nan_ok=True)


def test_evaluate_reports_every_bucket_and_covers_about_80_percent() -> None:
    res = ari.evaluate(*_hourly())
    assert res["origins_scored"] > 150
    for m in ari.METHODS:
        for b, _, _ in ari.BUCKETS:
            row = res["tables"][m].get(b)
            assert row is not None
        assert 0.65 < res["tables"][m]["all"]["coverage"] < 0.92, m
    assert set(res["gates_by_bucket"]) == {"B1", "E3", "E5"}
    assert math.isfinite(res["tables"]["current"]["all"]["winkler"])
