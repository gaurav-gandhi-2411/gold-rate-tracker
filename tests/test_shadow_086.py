"""ADR 086 writer (ml/shadow_086.py): known-at strictness, the pair rule, the markup EWMA, M0 / M1, the stale
boundary, targets, idempotence, bands, the record and counts-only logs. Synthetic data; no network."""

from __future__ import annotations

import importlib.util
import json
import logging
import math
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from ml import shadow_086 as sh

ROOT = Path(__file__).resolve().parent.parent
LIVE = "https://www.tanishq.co.in/gold-rate.html?lang=en_IN"
FIRST = date(2026, 12, 14)


def _utc(d: date, h: int, m: int = 0, s: int = 0) -> datetime:
    return datetime(d.year, d.month, d.day, h, m, s, tzinfo=UTC)


def _days(n: int, start: date = FIRST) -> list[date]:
    return [start + timedelta(days=i) for i in range(n)]


def _events(days: list[date], am: float = 7000.0, pm: float = 7100.0) -> list:
    """IBJA fixes (publish time, kind, date, value in Rs/g) for each day, oldest first."""
    out = []
    for d in days:
        ts = pd.Timestamp(d)
        out.append((_utc(d, 6, 30), "am", ts, am))
        out.append((_utc(d, 11, 30), "pm", ts, pm))
    return out


def _readings(
    days: list[date], markup: float = 1.03, am: float = 7000.0, pm: float = 7100.0
) -> list[tuple[datetime, float]]:
    """Five pair readings a day (3 after the AM fix, 2 after the PM fix), each at exactly ``markup`` x its fix."""
    out = []
    for d in days:
        out += [(_utc(d, h), am * markup) for h in (8, 9, 10)]
        out += [(_utc(d, h), pm * markup) for h in (13, 14)]
    return out


def _g(spike_start: datetime | None = None, spike: float = 1210.0) -> pd.Series:
    idx = pd.date_range(_utc(FIRST, 0), _utc(FIRST + timedelta(days=12), 0), freq="60min", tz="UTC")
    vals = [spike if spike_start is not None and t == spike_start else 1000.0 for t in idx]
    return pd.Series(vals, index=idx, dtype=float)


def _rec() -> dict:
    return sh.load_record(Path("does-not-exist.json"))


# the standard world: readings and fixes 12-14 .. 12-21, the run at 12-22 00:00 (10 h after the last reading)
WORLD_DAYS = _days(8)
R_STALE = _utc(date(2026, 12, 22), 0, 0)


# -- the registered parameters ---------------------------------------------------------------------


def test_registered_parameters_are_the_adr_values() -> None:
    assert sh.STALE_H == 8 and timedelta(hours=72) == sh.TARGET_MAX_WAIT
    assert sh.HALF_LIFE == 10 and sh.MIN_PAIRS == 10 and timedelta(minutes=30) == sh.PAIR_LAG
    assert sh.BETA == 0.5 and sh.BAR_MAX_STALE == 180 and sh.BAR_INTERVAL == "1h"
    assert (sh.BAND_QUANTILE, sh.BAND_WINDOW, sh.BAND_MIN) == (0.8, 40, 20)
    assert sh.TICKERS == {"gold_usd": "GC=F", "usd_inr": "INR=X"}


def test_ibja_publish_times_are_the_adr_062_known_at_clock() -> None:
    """The writer's fix times (ml.nextfix 06:30 / 11:30 UTC) equal ADR 062's ``ibja_known_at``; its
    availability rule is strictly-before, as the writer's."""
    name = "audit_kalman_leak"
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    audit = importlib.util.module_from_spec(spec)
    sys.modules[name] = audit
    spec.loader.exec_module(audit)
    ev = sh.nextfix.fix_events(
        pd.DataFrame({"date": [pd.Timestamp("2026-12-21")], "am": [1.0], "pm": [2.0]})
    )
    got = {kind: pd.Timestamp(pub).tz_localize(None) for pub, kind, _d, _v in ev}
    assert got["am"] == audit.ibja_known_at("2026-12-21", "am")
    assert got["pm"] == audit.ibja_known_at("2026-12-21", "pm")
    t = pd.Timestamp("2026-12-21 06:30")
    assert audit.is_available(t, t) is False  # known exactly at R is not known before R


def test_run_moment_floors_to_the_minute() -> None:
    assert sh.run_moment(_utc(FIRST, 7, 50, 59)) == _utc(FIRST, 7, 50)


# -- readings: only real Tanishq board readings -----------------------------------------------------


def test_only_real_tanishq_readings_are_loaded(tmp_path: Path) -> None:
    rows = [
        {
            "timestamp": "2026-12-01T06:30:00.000Z",
            "22k": 14000,
            "source": LIVE + " (history backfill)",
        },
        {"timestamp": "2026-12-01T07:00:00.000Z", "22k": 14100, "source": LIVE},
        {"timestamp": "2026-12-01T08:00:00.000Z", "22k": 14200, "source": "repository_dispatch"},
        {
            "timestamp": "2026-12-01T09:00:00.000Z",
            "22k": 14300,
            "source": "ibja_calibrated (estimate)",
        },
        {
            "timestamp": "2026-12-01T10:00:00.000Z",
            "22k": 14400,
            "source": "https://example.com/rates",
        },
        {"timestamp": "2026-12-01T11:00:00.000Z", "22k": 0, "source": LIVE},
        {"timestamp": "2026-12-01T11:10:00.000Z", "22k": None, "source": LIVE},
        {"timestamp": "2026-12-01T11:20:00.000Z", "22k": True, "source": LIVE},
        {"timestamp": "2026-12-01T11:30:00", "22k": 14500, "source": LIVE},  # no Z: not UTC
        {"timestamp": "garbageZ", "22k": 14500, "source": LIVE},
        {"22k": 14500, "source": LIVE},
        {"timestamp": "2026-12-01T06:45:00.000Z", "22k": 14050, "source": LIVE},  # out of order
    ]
    path = tmp_path / "prices.json"
    path.write_text(json.dumps(rows), encoding="utf-8")
    got = sh.load_readings(path)
    assert [(t.isoformat(), v) for t, v in got] == [
        ("2026-12-01T06:45:00+00:00", 14050.0),
        ("2026-12-01T07:00:00+00:00", 14100.0),
        ("2026-12-01T08:00:00+00:00", 14200.0),
    ]


# -- the pair rule ---------------------------------------------------------------------------------


def test_pair_rule_bounds() -> None:
    d = date(2026, 12, 21)
    nxt = d + timedelta(days=1)
    ev = _events([d], am=6000.0, pm=6100.0)
    rd = [
        (_utc(d, 5, 0), 6100.0),  # before any fix of the day: no pair
        (_utc(d, 6, 59, 59), 6100.0),  # 29 min 59 s after the AM fix: no pair
        (_utc(d, 7, 0, 0), 6120.0),  # exactly 30 min after the AM fix: pair with AM
        (
            _utc(d, 11, 29, 59),
            6180.0,
        ),  # last second before the PM fix: same AM window, not the first: no pair
        (_utc(d, 11, 30, 0), 6200.0),  # at the PM fix: not before it, 0 min after it: no pair
        (_utc(d, 11, 59, 59), 6200.0),  # 29 min 59 s after the PM fix: no pair
        (_utc(d, 12, 0, 0), 6283.0),  # exactly 30 min after the PM fix: pair with PM
        (_utc(d, 23, 59, 59), 6283.0),  # same PM window, not the first: no pair
        (_utc(nxt, 0, 30), 6283.0),  # next UTC day, no fix of that day yet: no pair
    ]
    got = sh.pairs(rd, ev, _utc(nxt, 3, 0))
    assert [(t.hour, t.minute, t.second) for t, _ in got] == [(7, 0, 0), (12, 0, 0)]
    assert [r for _, r in got] == pytest.approx([math.log(6120 / 6000), math.log(6283 / 6100)])


def test_a_reading_after_midnight_never_pairs_with_the_previous_days_pm_fix() -> None:
    """The same-UTC-day rule on its own: no reading follows the PM fix on its day, so the first
    reading of the next UTC day (before that day's AM fix) is the PM window's first reading in
    time order, yet it must not pair: the fix is from another UTC day."""
    d = date(2026, 12, 21)
    nxt = d + timedelta(days=1)
    ev = _events([d], am=6000.0, pm=6100.0)
    rd = [(_utc(d, 7, 0), 6120.0), (_utc(nxt, 1, 0), 6150.0)]
    got = sh.pairs(rd, ev, _utc(nxt, 3, 0))
    assert [(t.day, t.hour) for t, _ in got] == [(21, 7)]


def test_two_readings_in_one_window_give_one_pair_the_first() -> None:
    d = date(2026, 12, 21)
    ev = _events([d], am=6000.0, pm=6100.0)
    rd = [(_utc(d, 8, 0), 6120.0), (_utc(d, 9, 0), 9999.0), (_utc(d, 10, 0), 1.0)]
    got = sh.pairs(rd, ev, _utc(d, 11, 0))
    assert [(t.hour, r) for t, r in got] == [(8, pytest.approx(math.log(6120 / 6000)))]


def test_markup_from_fixes_hand_example() -> None:
    """Three fixes, several readings per window: only each window's first reading counts, and the EWMA is over
    those three ln ratios with weights 0.5 ** (2/10), 0.5 ** (1/10), 1."""
    d, nxt = date(2026, 12, 21), date(2026, 12, 22)
    ev = [*_events([d], am=6000.0, pm=6100.0), *_events([nxt], am=6200.0, pm=6300.0)][:3]
    rd = [
        (_utc(d, 7, 0), 6060.0),
        (_utc(d, 8, 0), 7000.0),
        (_utc(d, 12, 0), 6161.0),
        (_utc(d, 13, 0), 7000.0),
        (_utc(nxt, 7, 0), 6262.0),
        (_utc(nxt, 8, 0), 7000.0),
    ]
    got = sh.pairs(rd, ev, _utc(nxt, 9, 0))
    lr = [math.log(6060 / 6000), math.log(6161 / 6100), math.log(6262 / 6200)]
    assert [r for _, r in got] == pytest.approx(lr)
    w = [0.5**0.2, 0.5**0.1, 1.0]
    expected = math.exp(sum(a * b for a, b in zip(w, lr, strict=True)) / sum(w))
    assert sh.ewma_markup([r for _, r in got]) == pytest.approx(expected)


def test_pairs_use_only_readings_and_fixes_strictly_before_the_run() -> None:
    d = date(2026, 12, 21)
    ev = _events([d], am=6000.0, pm=6100.0)
    rd = [(_utc(d, 8, 0), 6180.0), (_utc(d, 13, 0), 6283.0)]
    # a reading stamped exactly at R is not known; a PM fix published exactly at R is not known either
    assert len(sh.pairs(rd, ev, _utc(d, 13, 0))) == 1
    assert len(sh.pairs(rd, ev, _utc(d, 13, 1))) == 2
    at_pm = [(_utc(d, 12, 0), 6283.0)]
    assert sh.pairs(at_pm, ev, _utc(d, 12, 0)) == []
    # R = 11:30 exactly: the PM fix is not yet known, so a reading at 11:00 pairs with the AM fix only
    only_am = sh.pairs([(_utc(d, 11, 0), 6180.0)], ev, _utc(d, 11, 30))
    assert only_am[0][1] == pytest.approx(math.log(6180 / 6000))


# -- the markup ------------------------------------------------------------------------------------


def test_markup_ewma_hand_example() -> None:
    w = 0.5**0.1  # the older of two pairs is one pair back: weight 0.5 ** (1 / 10)
    expected = math.exp((0.02 * w + 0.04) / (w + 1.0))
    assert sh.ewma_markup([0.02, 0.04]) == pytest.approx(expected)
    assert sh.ewma_markup([0.05] * 7) == pytest.approx(math.exp(0.05))


def test_markup_weight_halves_every_ten_pairs() -> None:
    # eleven pairs: the oldest is ten pairs back and weighs 0.5; the other ten weigh 0.5 ** (j / 10), j = 0..9
    rest = sum(0.5 ** (j / 10) for j in range(10))
    expected = math.exp(math.log(2.0) * 0.5 / (0.5 + rest))
    assert sh.ewma_markup([math.log(2.0)] + [0.0] * 10) == pytest.approx(expected)


# -- the entry: M0, M1 -----------------------------------------------------------------------------


def _entry(
    g: pd.Series | None,
    run: datetime = R_STALE,
    readings: list | None = None,
    entries: list | None = None,
    failed: bool = False,
) -> dict:
    return sh.build_entry(
        run,
        _readings(WORLD_DAYS) if readings is None else readings,
        _events(WORLD_DAYS),
        g,
        entries or [],
        failed,
    )


def test_m0_and_m1_formulas() -> None:
    # latest fix = PM of 12-21 (7100), published 11:30; its bar is the last one ending <= 11:30 (start 10:00);
    # the run's bar is the one starting 23:00 (ends 00:00 = R) with G 1210 against 1000
    g = _g(spike_start=_utc(date(2026, 12, 21), 23, 0))
    e = _entry(g)
    k = 1.03
    assert e["stale"] is True and e["n_pairs"] == 16 and e["k"] == pytest.approx(k, rel=1e-8)
    assert e["fix"] == {
        "kind": "PM",
        "date": "2026-12-21",
        "published_at": "2026-12-21T11:30:00Z",
        "value": 7100.0,
    }
    assert e["last_reading"] == pytest.approx(7100.0 * k, abs=0.005)
    assert e["M0"] == pytest.approx(7100.0 * k, abs=0.005)
    assert e["m1_flag"] == "ok"
    assert e["M1"] == pytest.approx(7100.0 * k * (1210.0 / 1000.0) ** 0.5, abs=0.005)
    assert e["bar_ends"] == {"run": "2026-12-22T00:00:00Z", "fix": "2026-12-21T11:00:00Z"}
    assert e["target_status"] == "pending" and e["target"] is None


def test_missing_bars_make_m1_equal_m0_and_say_so() -> None:
    g = _g(spike_start=_utc(date(2026, 12, 21), 23, 0))
    # no bar at the fix: the series starts after it
    late = g[g.index >= _utc(date(2026, 12, 21), 20, 0)]
    e = _entry(late)
    assert e["M1"] == e["M0"] and e["m1_flag"] == "no_bar_at_fix"
    # no bar at the run: the newest bar ended more than 3 h before R
    stale_bars = g[g.index <= _utc(date(2026, 12, 21), 19, 0)]
    e = _entry(stale_bars)
    assert e["M1"] == e["M0"] and e["m1_flag"] == "no_bar_at_run"
    # a failed fetch is told apart from a missing bar
    e = _entry(None, failed=True)
    assert e["M1"] == e["M0"] and e["m1_flag"] == "fetch_failed"
    assert e["bar_ends"] == {"run": None, "fix": None}


def test_a_bar_is_known_at_its_end_not_its_start() -> None:
    g = pd.Series([100.0, 200.0], index=pd.DatetimeIndex([_utc(FIRST, 5), _utc(FIRST, 6)]))
    assert sh.usable_bar(g, _utc(FIRST, 6, 59)) == (_utc(FIRST, 6), 100.0)
    assert sh.usable_bar(g, _utc(FIRST, 7, 0)) == (_utc(FIRST, 7), 200.0)
    assert sh.usable_bar(g, _utc(FIRST, 5, 59)) is None
    # the 3 hour limit: usable 180 min after its end, not 181
    assert sh.usable_bar(g, _utc(FIRST, 10, 0)) is not None
    assert sh.usable_bar(g, _utc(FIRST, 10, 1)) is None


def test_g_uses_only_common_bar_starts_and_never_fills() -> None:
    t = pd.date_range("2026-12-21 05:00", periods=4, freq="1h", tz="UTC")
    df = pd.DataFrame(
        {"gold_usd": [10.0, 11.0, 12.0, np.nan], "usd_inr": [np.nan, 80.0, 81.0, 82.0]}, index=t
    )
    g = sh.build_g(df)
    assert list(g.index) == [t[1], t[2]]
    assert g.iloc[0] == pytest.approx(880.0) and g.iloc[1] == pytest.approx(972.0)


# -- known-at strictness of every input ------------------------------------------------------------


def test_a_reading_stamped_at_r_is_not_the_last_reading_and_is_never_a_pair() -> None:
    rd = [*_readings(WORLD_DAYS), (R_STALE, 99999.0)]
    e = _entry(None, readings=rd, failed=True)
    assert e["last_reading_at"] == "2026-12-21T14:00:00Z" and e["last_reading"] < 9000
    assert e["n_pairs"] == 16  # the reading at R (and its 99999) is in no pair


def test_ibja_fixes_are_known_only_after_their_publish_time() -> None:
    d = date(2026, 12, 22)
    rd = _readings(WORLD_DAYS)
    ev = _events(WORLD_DAYS) + _events([d], am=7200.0, pm=7300.0)
    # the AM fix of 12-22 is published 06:30; the last reading (12-21 14:00) is then 16.5 h old
    for r, expected in (
        (_utc(d, 6, 30), 7100.0),  # at 06:30 exactly: not yet known
        (_utc(d, 6, 31), 7200.0),
        (_utc(d, 11, 30), 7200.0),
        (_utc(d, 11, 31), 7300.0),
    ):
        e = sh.build_entry(r, rd, ev, None, [], True)
        assert e["fix"]["value"] == expected, r


def test_a_fix_never_published_before_r_gives_a_counted_skip_and_no_reading_too() -> None:
    e = sh.build_entry(R_STALE, _readings(WORLD_DAYS), [], None, [], True)
    assert e["skip"] == "no_fix" and "M0" not in e
    e = sh.build_entry(R_STALE, [], _events(WORLD_DAYS), None, [], True)
    assert e["skip"] == "no_reading"


def test_fewer_than_ten_pairs_give_no_estimate_and_ten_give_one() -> None:
    nine = _readings(_days(5))[:21]  # 9 pairs (one per fix)
    e = sh.build_entry(_utc(date(2026, 12, 19), 0), nine, _events(_days(5)), None, [], True)
    assert e == {
        "id": "2026-12-19T00:00:00Z",
        "run_utc": "2026-12-19T00:00:00Z",
        "skip": "pairs_lt_min",
    }
    ten = _readings(_days(5))[:24]  # 10 pairs
    e = sh.build_entry(_utc(date(2026, 12, 19), 0), ten, _events(_days(5)), None, [], True)
    assert e["n_pairs"] == 10 and "skip" not in e


# -- stale boundary --------------------------------------------------------------------------------


def test_stale_means_strictly_over_eight_hours() -> None:
    base = _readings(WORLD_DAYS)[:-1]  # drop the 14:00 reading of 12-21
    ev = _events(WORLD_DAYS)
    last = _utc(date(2026, 12, 21), 14, 0)
    rd = [*base, (last, 7313.0)]
    at = sh.build_entry(last + timedelta(hours=8), rd, ev, None, [], True)
    assert at["stale"] is False and at["age_h"] == 8.0 and "M0" not in at
    over = sh.build_entry(last + timedelta(hours=8, minutes=1), rd, ev, None, [], True)
    assert over["stale"] is True


def test_a_fresh_entry_is_minimal() -> None:
    e = sh.build_entry(
        _utc(date(2026, 12, 21), 15, 0), _readings(WORLD_DAYS), _events(WORLD_DAYS), None, [], True
    )
    assert e == {
        "id": "2026-12-21T15:00:00Z",
        "run_utc": "2026-12-21T15:00:00Z",
        "stale": False,
        "last_reading_at": "2026-12-21T14:00:00Z",
        "age_h": 1.0,
    }


# -- targets ---------------------------------------------------------------------------------------


def _stale_stub(run: datetime) -> dict:
    return {
        "id": sh._iso(run),
        "run_utc": sh._iso(run),
        "stale": True,
        "M0": 7000.0,
        "M1": 7000.0,
        "target_status": "pending",
        "target_at": None,
        "target": None,
    }


def test_target_is_the_first_reading_strictly_after_r() -> None:
    r = _utc(date(2026, 12, 22), 0, 0)
    rd = [(r, 1.0), (r + timedelta(seconds=1), 7300.0), (r + timedelta(hours=1), 7400.0)]
    (e,) = sh.resolve_targets([_stale_stub(r)], rd, r + timedelta(hours=2))
    assert e["target_status"] == "resolved" and e["target"] == 7300.0
    assert e["target_at"] == "2026-12-22T00:00:01Z"


def test_target_must_be_known_before_the_resolving_run() -> None:
    r = _utc(date(2026, 12, 22), 0, 0)
    rd = [(r + timedelta(hours=5), 7300.0)]
    (e,) = sh.resolve_targets([_stale_stub(r)], rd, r + timedelta(hours=5))  # stamped at 'now'
    assert e["target_status"] == "pending"
    (e,) = sh.resolve_targets([_stale_stub(r)], rd, r + timedelta(hours=5, seconds=1))
    assert e["target_status"] == "resolved"


def test_target_72_hour_limit() -> None:
    r = _utc(date(2026, 12, 22), 0, 0)
    now = r + timedelta(days=10)
    (e,) = sh.resolve_targets([_stale_stub(r)], [(r + timedelta(hours=72), 7300.0)], now)
    assert e["target_status"] == "resolved"  # exactly 72 h is within the limit
    (e,) = sh.resolve_targets([_stale_stub(r)], [(r + timedelta(hours=72, seconds=1), 7300.0)], now)
    assert e["target_status"] == "no_target_72h" and e["target"] is None
    # no reading at all: pending until 72 h have passed, then 'no_target_72h'
    (e,) = sh.resolve_targets([_stale_stub(r)], [], r + timedelta(hours=72))
    assert e["target_status"] == "pending"
    (e,) = sh.resolve_targets([_stale_stub(r)], [], r + timedelta(hours=72, seconds=1))
    assert e["target_status"] == "no_target_72h"


def test_a_resolved_target_is_never_changed_and_fresh_and_skip_entries_have_none() -> None:
    r = _utc(date(2026, 12, 22), 0, 0)
    done = {**_stale_stub(r), "target_status": "resolved", "target_at": "x", "target": 1.0}
    fresh = {"id": "a", "run_utc": sh._iso(r), "stale": False}
    skip = {"id": "b", "run_utc": sh._iso(r), "skip": "no_fix"}
    out = sh.resolve_targets(
        [done, fresh, skip], [(r + timedelta(hours=1), 7300.0)], r + timedelta(days=1)
    )
    assert out == [done, fresh, skip]


# -- idempotence, registration, record --------------------------------------------------------------


def test_a_second_run_in_the_same_minute_adds_nothing() -> None:
    rd, ev = _readings(WORLD_DAYS), _events(WORLD_DAYS)
    once = sh.update(_rec(), rd, ev, None, R_STALE + timedelta(seconds=5), True)
    twice = sh.update(once, rd, ev, None, R_STALE + timedelta(seconds=50), True)
    assert len(once["entries"]) == 1 and twice == once
    later = sh.update(twice, rd, ev, None, R_STALE + timedelta(minutes=1), True)
    assert len(later["entries"]) == 2


def test_nothing_is_recorded_before_the_registration() -> None:
    rd, ev = _readings(_days(2)), _events(_days(2))
    out = sh.update(_rec(), rd, ev, None, _utc(date(2026, 12, 20), 23, 59), True)
    assert out["entries"] == []


def test_a_foreign_record_is_refused_and_an_unreadable_one_never_overwritten(
    tmp_path: Path,
) -> None:
    p = tmp_path / "adr086_shadow.json"
    p.write_text(json.dumps({"rule_sha256": "e" * 64, "entries": []}), encoding="utf-8")
    with pytest.raises(ValueError, match="not an ADR 086 record"):
        sh.load_record(p)
    p.write_text("{not json", encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        sh.load_record(p)
    assert p.read_text(encoding="utf-8") == "{not json"


# -- bands -----------------------------------------------------------------------------------------


def _resolved(i: int, err: float) -> dict:
    run = _utc(date(2026, 12, 1), 0) + timedelta(hours=i)
    return {
        **_stale_stub(run),
        "M0": 1000.0,
        "M1": 1000.0,
        "target_status": "resolved",
        "target_at": sh._iso(run + timedelta(minutes=30)),
        "target": 1000.0 * math.exp(err),
    }


def test_band_is_the_rank_quantile_of_the_last_forty_and_needs_twenty() -> None:
    run = _utc(date(2026, 12, 20), 0)
    errs = [0.001 * (i + 1) for i in range(20)]
    past = [_resolved(i, e) for i, e in enumerate(errs)]
    # ceil(0.8 * 21) = 17: the 17th smallest |ln(T / M0)| is 0.017
    lo, hi = sh.band_for(past, "M0", run, 2000.0)
    assert hi == pytest.approx(2000.0 * math.exp(0.017), abs=0.006)
    assert lo == pytest.approx(2000.0 * math.exp(-0.017), abs=0.006)
    assert sh.band_for(past[:19], "M0", run, 2000.0) is None
    # a target stamped at or after the run is not used: only 19 remain
    late = [*past[:19], {**past[19], "target_at": sh._iso(run)}]
    assert sh.band_for(late, "M0", run, 2000.0) is None
    # only the last 40 count: 40 tiny errors after 10 huge ones
    many = [_resolved(i, 0.5) for i in range(10)] + [_resolved(i + 10, 0.001) for i in range(40)]
    assert sh.band_for(many, "M0", run, 1000.0) == [
        round(1000 * math.exp(-0.001), 2),
        round(1000 * math.exp(0.001), 2),
    ]


def test_the_entry_carries_a_band_once_enough_targets_are_resolved() -> None:
    past = [_resolved(i, 0.001 * (i % 5 + 1)) for i in range(25)]
    e = _entry(None, entries=past, failed=True)
    assert e["band_M0"] is not None and e["band_M1"] is not None
    assert _entry(None, entries=past[:5], failed=True)["band_M0"] is None


# -- run(): end to end, counts-only logs ------------------------------------------------------------


def _write_world(data_dir: Path) -> None:
    days = WORLD_DAYS
    ibja = pd.DataFrame(
        {
            "date": [pd.Timestamp(d) for d in days],
            "am_916": [7351.0 * 10] * len(days),
            "pm_916": [7351.0 * 10] * len(days),
        }
    )
    ibja.to_parquet(data_dir / "ibja_rates.parquet")
    rows = [
        {
            "timestamp": t.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "22k": v,
            "source": LIVE,
            "24k": 1,
            "18k": 1,
        }
        for t, v in _readings(days, am=7351.0, pm=7351.0)
    ]
    rows.insert(
        0,
        {
            "timestamp": "2026-12-01T06:30:00.000Z",
            "22k": 1.0,
            "source": LIVE + " (history backfill)",
        },
    )
    (data_dir / "prices.json").write_text(json.dumps(rows), encoding="utf-8")


def _bars_frame() -> pd.DataFrame:
    g = _g(spike_start=_utc(date(2026, 12, 21), 23, 0))
    return pd.DataFrame({"gold_usd": g.to_numpy() / 80.0, "usd_inr": 80.0}, index=g.index)


def test_run_writes_one_entry_and_logs_counts_only(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    _write_world(tmp_path)
    caplog.set_level(logging.INFO, logger="ml.shadow_086")
    n = sh.run(R_STALE + timedelta(seconds=20), tmp_path, lambda _i: _bars_frame())
    assert n == 1
    rec = json.loads((tmp_path / "adr086_shadow.json").read_text(encoding="utf-8"))
    (e,) = rec["entries"]
    assert e["fix"]["value"] == 7351.0 and e["m1_flag"] == "ok"
    assert e["M0"] == pytest.approx(7351.0 * 1.03, abs=0.005)
    seen = capsys.readouterr()
    text = caplog.text + seen.out + seen.err
    assert "entries" in text and "stale" in text
    for price in ("7351", "7571", "7572", "7573", "7574", "7575", "7576", "7577", "7578", "7579"):
        assert price not in text, price
    # the second run in the same minute changes nothing
    before = (tmp_path / "adr086_shadow.json").read_text(encoding="utf-8")
    assert sh.run(R_STALE + timedelta(seconds=40), tmp_path, lambda _i: _bars_frame()) == 1
    assert (tmp_path / "adr086_shadow.json").read_text(encoding="utf-8") == before


def test_run_warns_without_data_when_the_fetch_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write_world(tmp_path)

    def boom(_interval: str) -> pd.DataFrame:
        raise ConnectionError("https://example.invalid/v8?symbol=GC=F 7351")

    assert sh.run(R_STALE, tmp_path, boom) == 1
    out = capsys.readouterr().out
    assert out.startswith("::warning title=ADR 086 shadow::") and "ConnectionError" in out
    assert "7351" not in out and "example" not in out
    (e,) = json.loads((tmp_path / "adr086_shadow.json").read_text(encoding="utf-8"))["entries"]
    assert e["m1_flag"] == "fetch_failed" and e["M1"] == e["M0"]


def test_run_checks_the_rule_hash_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write_world(tmp_path)
    monkeypatch.setattr(sh, "RULE_SHA256", "f" * 64)
    with pytest.raises(RuntimeError, match="no longer hashes"):
        sh.run(R_STALE, tmp_path, lambda _i: _bars_frame())
    assert not (tmp_path / "adr086_shadow.json").exists()


def test_run_resolves_an_earlier_entry_on_a_later_run(tmp_path: Path) -> None:
    _write_world(tmp_path)
    sh.run(R_STALE, tmp_path, lambda _i: _bars_frame())
    rows = json.loads((tmp_path / "prices.json").read_text(encoding="utf-8"))
    rows.append({"timestamp": "2026-12-22T09:15:00.000Z", "22k": 7600.0, "source": LIVE})
    (tmp_path / "prices.json").write_text(json.dumps(rows), encoding="utf-8")
    sh.run(_utc(date(2026, 12, 22), 10, 0), tmp_path, lambda _i: _bars_frame())
    first, second = json.loads((tmp_path / "adr086_shadow.json").read_text(encoding="utf-8"))[
        "entries"
    ]
    assert first["target_status"] == "resolved" and first["target"] == 7600.0
    assert first["target_at"] == "2026-12-22T09:15:00Z"
    assert second["stale"] is False  # the 09:15 reading is fresh at 10:00
