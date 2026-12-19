"""ADR 085 writer (ml/shadow_085.py): slots, known-at, staleness, formulas, walk-forward bands, idempotence, void
handling, rule hash and counts-only logs. Synthetic data; no network."""

from __future__ import annotations

import json
import logging
import math
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from ml import shadow_085 as sh

MON = date(2026, 12, 21)  # the first registered weekday


def _utc(d: date, h: int, m: int = 0) -> datetime:
    return datetime(d.year, d.month, d.day, h, m, tzinfo=UTC)


def _events(days: list[date], am: float = 6000.0, pm: float = 6100.0) -> list:
    """IBJA fixes (publish time, kind, date, value in Rs/g) for each day, oldest first."""
    out = []
    for d in days:
        ts = pd.Timestamp(d)
        out.append((_utc(d, 6, 30), "am", ts, am))
        out.append((_utc(d, 11, 30), "pm", ts, pm))
    return out


def _series(start: datetime, end: datetime, minutes: int, fn) -> pd.Series:
    idx = pd.date_range(start, end, freq=f"{minutes}min", tz="UTC", inclusive="left")
    return pd.Series([fn(t) for t in idx], index=idx, dtype=float)


def _flat_bars(value: float = 1000.0) -> dict[str, pd.Series]:
    lo, hi = _utc(MON - timedelta(days=20), 0), _utc(MON + timedelta(days=6), 0)
    return {
        "fine": _series(lo, hi, 5, lambda _t: value),
        "hourly": _series(lo, hi, 60, lambda _t: value),
    }


def _frame(g: pd.Series) -> pd.DataFrame:
    return pd.DataFrame({"gold_usd": g.to_numpy() / 80.0, "usd_inr": 80.0}, index=g.index)


# -- the registered parameters ---------------------------------------------------------------------


def test_slots_and_minutes_to_fix_equal_the_adr() -> None:
    assert sh.SLOTS["AM"] == [(3, 30), (4, 0), (4, 30), (5, 0), (5, 30), (6, 0)]
    assert sh.SLOTS["PM"] == [(8, 30), (9, 0), (9, 30), (10, 0), (10, 30), (11, 0)]
    assert sh.MINUTES_TO_FIX == [180, 150, 120, 90, 60, 30]
    assert sh.PUBLISH == {"AM": (6, 30), "PM": (11, 30)}
    ev = _events([MON - timedelta(days=3), MON])
    for kind, slots in sh.SLOTS.items():
        got = [
            sh.build_entry(
                kind,
                MON,
                s,
                ev,
                {r: pd.Series(dtype=float) for r in sh.RESOLUTIONS},
                [],
                _utc(MON, 13, 10),
                (sh.publish_time(MON, kind), 6000.0),
            )["minutes_to_fix"]
            for s in slots
        ]
        assert got == [180, 150, 120, 90, 60, 30]


def test_resolutions_and_staleness_limits_are_the_adr_values() -> None:
    assert sh.RESOLUTIONS["fine"]["interval"] == "5m"
    assert sh.RESOLUTIONS["fine"]["max_stale_minutes"] == 30
    assert sh.RESOLUTIONS["hourly"]["interval"] == "1h"
    assert sh.RESOLUTIONS["hourly"]["max_stale_minutes"] == 180
    assert sh.BETA == 0.5 and sh.BAND_QUANTILE == 0.8
    assert (sh.BAND_WINDOW, sh.BAND_MIN, sh.LOOKBACK_WEEKDAYS) == (40, 20, 7)
    assert timedelta(days=5) == sh.VOID_AFTER


# -- bars ------------------------------------------------------------------------------------------


def test_g_uses_only_common_bar_starts_and_never_fills() -> None:
    t = pd.date_range("2026-12-21 05:00", periods=4, freq="1h", tz="UTC")
    df = pd.DataFrame(
        {
            "gold_usd": [10.0, 11.0, 12.0, np.nan],
            "usd_inr": [np.nan, 80.0, 81.0, 82.0],
        },
        index=t,
    )
    g = sh.build_g(df)
    assert list(g.index) == [t[1], t[2]]
    assert g.iloc[0] == pytest.approx(11.0 * 80.0) and g.iloc[1] == pytest.approx(12.0 * 81.0)


def test_a_bar_is_known_at_its_end_not_its_start() -> None:
    g = pd.Series(
        [100.0, 200.0],
        index=pd.DatetimeIndex([_utc(MON, 5), _utc(MON, 6)]),
    )
    # the 06:00 bar ends at 07:00: at 06:59 only the 05:00 bar is known; at 07:00 exactly it is
    before = sh.usable_bar(g, 60, _utc(MON, 6, 59), 180)
    at_end = sh.usable_bar(g, 60, _utc(MON, 7, 0), 180)
    assert before == (_utc(MON, 6), 100.0)
    assert at_end == (_utc(MON, 7), 200.0)
    assert sh.usable_bar(g, 60, _utc(MON, 5, 59), 180) is None  # nothing has ended yet


@pytest.mark.parametrize(
    ("minutes", "limit", "age", "usable"),
    [(5, 30, 30, True), (5, 30, 31, False), (60, 180, 180, True), (60, 180, 181, False)],
)
def test_staleness_limits_for_fine_and_hourly_bars(
    minutes: int, limit: int, age: int, usable: bool
) -> None:
    start = _utc(MON, 4)
    g = pd.Series([100.0], index=pd.DatetimeIndex([start]))
    end = start + timedelta(minutes=minutes)
    got = sh.usable_bar(g, minutes, end + timedelta(minutes=age), limit)
    assert (got is not None) is usable


# -- the forecasts (hand-computed) -----------------------------------------------------------------


def _hand_bars() -> dict[str, pd.Series]:
    """PM target of MON; last fix = that day's AM fix at 06:30. G(fix) = 1000, G(S=11:00) = 1210 hourly and
    1440 fine, so L1 = 6000 x 1.21 ** 0.5 = 6600 and L5 = 6000 x 1.44 ** 0.5 = 7200."""
    hourly = pd.Series(
        {
            _utc(MON, 5): 1000.0,
            _utc(MON, 10): 1210.0,
        },  # end 06:00 (fix side), end 11:00 (slot side)
    )
    fine = pd.Series({_utc(MON, 6, 20): 1000.0, _utc(MON, 10, 55): 1440.0})
    for s in (hourly, fine):
        s.index = pd.DatetimeIndex(s.index)
    return {"hourly": hourly, "fine": fine}


def test_h_l1_and_l5_follow_the_formula_on_a_hand_computed_example() -> None:
    ev = _events([MON], am=6000.0, pm=6500.0)
    e = sh.build_entry(
        "PM",
        MON,
        (11, 0),
        ev,
        _hand_bars(),
        [],
        _utc(MON, 13, 10),
        (_utc(MON, 11, 30), 6500.0),
    )
    assert e["H"] == 6000.0
    assert e["L1"] == pytest.approx(6600.0)
    assert e["L5"] == pytest.approx(7200.0)
    assert e["last_fix"] == 6000.0 and e["last_fix_at"] == "2026-12-21T06:30:00Z"
    assert e["hourly"] == {
        "s_bar_end": "2026-12-21T11:00:00Z",
        "fix_bar_end": "2026-12-21T06:00:00Z",
    }
    assert e["fine"] == {"s_bar_end": "2026-12-21T11:00:00Z", "fix_bar_end": "2026-12-21T06:25:00Z"}
    assert e["target"] == 6500.0 and e["target_published_at"] == "2026-12-21T11:30:00Z"
    assert e["computed_after_target"] is True and e["void"] is False and e["skip"] is None
    assert sh.pass_through(100.0, 1210.0, 1000.0) == pytest.approx(110.0)


def test_a_bar_that_ends_after_the_slot_is_never_used() -> None:
    bars = _hand_bars()
    # a wild bar starting 10:30 ends 11:30, after S = 11:00: it must not move L1 (the 10:00 bar is the one)
    bars["hourly"].loc[_utc(MON, 10, 30)] = 9999.0
    bars["hourly"] = bars["hourly"].sort_index()
    e = sh.build_entry(
        "PM", MON, (11, 0), _events([MON]), bars, [], _utc(MON, 13, 10), (_utc(MON, 11, 30), 6500.0)
    )
    assert e["L1"] == pytest.approx(6600.0)


def test_a_stale_resolution_is_skipped_by_reason_and_never_filled() -> None:
    bars = _hand_bars()
    bars["fine"] = bars["fine"].iloc[:1]  # nothing newer than 06:25: stale at 11:00
    e = sh.build_entry(
        "PM", MON, (11, 0), _events([MON]), bars, [], _utc(MON, 13, 10), (_utc(MON, 11, 30), 6500.0)
    )
    assert e["L5"] is None and e["fine"] == {"skip": "stale_fine"} and e["band_L5"] is None
    assert e["L1"] == pytest.approx(6600.0) and e["H"] == 6000.0
    rec = {"entries": [e]}
    assert sh.count_summary(rec)["skipped"] == {"stale_fine": 1}


def test_no_last_fix_is_recorded_with_its_reason() -> None:
    e = sh.build_entry(
        "AM", MON, (3, 30), [], _hand_bars(), [], _utc(MON, 13, 10), (_utc(MON, 6, 30), 6000.0)
    )
    assert e["skip"] == "no_last_fix" and e["H"] is None and e["L1"] is None


def test_a_leaking_bar_skips_the_entry(monkeypatch: pytest.MonkeyPatch) -> None:
    real = sh.usable_bar

    def late(g, minutes, t, stale):  # a bug that returns a bar ending after the slot
        got = real(g, minutes, t, stale)
        return None if got is None else (got[0] + timedelta(hours=2), got[1])

    monkeypatch.setattr(sh, "usable_bar", late)
    e = sh.build_entry(
        "PM",
        MON,
        (11, 0),
        _events([MON]),
        _hand_bars(),
        [],
        _utc(MON, 13, 10),
        (_utc(MON, 11, 30), 1.0),
    )
    assert e["skip"] == "leak_guard"
    assert e["H"] is None and e["L1"] is None and e["L5"] is None


# -- the band --------------------------------------------------------------------------------------


def _hist(n: int, step: float = 0.001, published: str = "2026-12-01T11:30:00Z") -> list[dict]:
    """n resolved PM 10:00 entries with L1 = 100 and |ln(target / L1)| = k x step."""
    out = []
    for k in range(1, n + 1):
        d = date(2026, 11, 1) + timedelta(days=k)
        out.append(
            {
                "id": f"seed|{k}",
                "kind": "PM",
                "slot_utc": f"{d.isoformat()}T10:00:00Z",
                "L1": 100.0,
                "target": 100.0 * math.exp(k * step),
                "target_published_at": published,
                "void": False,
            }
        )
    return out


S = _utc(MON, 10)


def test_band_needs_at_least_20_resolved_entries() -> None:
    assert sh.band_for(_hist(19), "L1", "PM", "1000", S, 100.0) is None
    assert sh.band_for(_hist(20), "L1", "PM", "1000", S, 100.0) is not None


def test_band_is_the_rank_quantile_of_the_log_errors() -> None:
    # n = 20: ceil(0.8 x 21) = 17, the 17th smallest of k x 0.001 is 0.017
    lo, hi = sh.band_for(_hist(20), "L1", "PM", "1000", S, 100.0)
    assert lo == pytest.approx(100 * math.exp(-0.017), abs=0.006)
    assert hi == pytest.approx(100 * math.exp(0.017), abs=0.006)
    assert sh.rank_quantile(np.arange(1, 21) * 0.001) == pytest.approx(0.017)
    assert sh.rank_quantile(np.arange(1, 6) * 0.001) == pytest.approx(0.005)  # k capped at n


def test_band_uses_the_last_40_entries_only() -> None:
    # 45 entries with steps 1..45 (x 0.001): the last 40 are steps 6..45, n = 40, ceil(32.8) = 33 -> step 38
    _lo, hi = sh.band_for(_hist(45), "L1", "PM", "1000", S, 100.0)
    assert hi == pytest.approx(100 * math.exp(0.038), abs=0.006)


def test_band_ignores_targets_published_at_or_after_the_slot() -> None:
    base = sh.band_for(_hist(25), "L1", "PM", "1000", S, 100.0)
    late = _hist(5, step=0.5, published="2026-12-21T11:30:00Z")  # published after S, huge errors
    for e in late:
        e["slot_utc"] = e["slot_utc"].replace("2026-11", "2026-12")
    assert sh.band_for(_hist(25) + late, "L1", "PM", "1000", S, 100.0) == base


def test_band_is_per_kind_slot_and_forecast() -> None:
    h = _hist(25)
    assert sh.band_for(h, "L1", "AM", "1000", S, 100.0) is None
    assert sh.band_for(h, "L1", "PM", "0930", S, 100.0) is None
    assert sh.band_for(h, "L5", "PM", "1000", S, 100.0) is None


# -- the run: idempotence, publication, void -------------------------------------------------------


@pytest.fixture(autouse=True)
def _registered_in_the_past(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sh, "REGISTERED_FROM", datetime(2000, 1, 1, tzinfo=UTC))


def _week() -> list[date]:
    return [MON + timedelta(days=i) for i in range(5)]


def test_recent_weekdays_are_the_last_seven() -> None:
    fri = sh.recent_weekdays(_utc(date(2026, 12, 25), 13, 10))
    assert fri == [date(2026, 12, 17), date(2026, 12, 18), *_week()]
    sun = _utc(date(2026, 12, 27), 13, 10)  # a Sunday: back to the same Fri, Thu and Mon-Fri
    assert sh.recent_weekdays(sun) == fri


def test_a_monday_holiday_is_voided_and_counted_on_the_next_monday() -> None:
    """The 5-weekday window dropped such a target before its 5 days had passed (the 7-weekday one does not)."""
    nxt = _utc(date(2026, 12, 28), 13, 10)  # the Monday after: 7 d 6 h after Monday 21 Dec 06:30
    assert MON in sh.recent_weekdays(nxt)
    ev = [e for e in _events(sh.recent_weekdays(nxt)) if e[2] != pd.Timestamp(MON)]  # no fix at all
    rec = sh.update({"entries": []}, ev, _flat_bars(), nxt)
    mon = [e for e in rec["entries"] if e["id"].split("|")[1] == "2026-12-21"]
    assert len(mon) == 12 and all(e["void"] for e in mon)
    assert sh.count_summary(rec)["void"] == 12


# -- provisional entries (a skip) are recomputed while young ---------------------------------------


def _partial_bars() -> dict[str, pd.Series]:
    bars = _flat_bars()
    bars["fine"] = bars["fine"].iloc[:0]  # a bad 5-minute fetch: no bars at all
    return bars


def test_a_stale_skip_is_replaced_by_a_later_full_fetch_within_three_days() -> None:
    day1 = _utc(MON, 13, 10)
    ev = _events(sh.recent_weekdays(day1))
    first = sh.update({"entries": []}, ev, _partial_bars(), day1)
    mon_pm = next(e for e in first["entries"] if e["id"] == "PM|2026-12-21|1000")
    assert mon_pm["fine"] == {"skip": "stale_fine"} and mon_pm["L5"] is None
    assert sh.is_provisional(mon_pm)
    day2 = day1 + timedelta(days=1)  # Tuesday, 3 h short of 3 days after the slot (10:00 Monday)
    second = sh.update(first, ev, _flat_bars(), day2)
    again = next(e for e in second["entries"] if e["id"] == "PM|2026-12-21|1000")
    assert again["L5"] is not None and "skip" not in again["fine"]
    assert [e["id"] for e in second["entries"]][: len(first["entries"])] == [
        e["id"] for e in first["entries"]
    ]  # replaced in place, nothing duplicated


def test_after_three_days_a_skip_is_final() -> None:
    day1 = _utc(MON, 13, 10)
    ev = _events(sh.recent_weekdays(_utc(date(2026, 12, 25), 13, 10)))
    first = sh.update({"entries": []}, ev, _partial_bars(), day1)
    late = _utc(date(2026, 12, 25), 13, 10)  # 4 days after the Monday slots
    second = sh.update(first, ev, _flat_bars(), late)
    old = next(e for e in second["entries"] if e["id"] == "PM|2026-12-21|1000")
    assert old["fine"] == {"skip": "stale_fine"} and old["L5"] is None  # final: unchanged
    new = next(e for e in second["entries"] if e["id"] == "PM|2026-12-25|1000")
    assert new["L5"] is not None  # a new slot is computed normally


def test_an_unchanged_result_keeps_the_old_entry_and_a_clean_entry_is_final_at_once() -> None:
    day1 = _utc(MON, 13, 10)
    ev = _events(sh.recent_weekdays(day1))
    first = sh.update({"entries": []}, ev, _flat_bars(), day1)
    clean = next(e for e in first["entries"] if e["id"] == "PM|2026-12-21|1000")
    assert not sh.is_provisional(clean)
    second = sh.update(first, ev, _partial_bars(), day1 + timedelta(days=1))
    kept = next(e for e in second["entries"] if e["id"] == "PM|2026-12-21|1000")
    assert kept == clean  # a later bad fetch never overwrites a clean entry
    third = sh.update(second, ev, _flat_bars(), day1 + timedelta(days=1, hours=1))
    assert third["entries"] == second["entries"]


def test_update_is_idempotent_and_adds_every_slot_of_a_published_target() -> None:
    now = _utc(MON, 13, 10)  # Monday afternoon: both fixes of every recent weekday are published
    ev = _events(sh.recent_weekdays(now))
    first = sh.update({"entries": []}, ev, _flat_bars(), now)
    ids = [e["id"] for e in first["entries"]]
    assert len(ids) == 84 and len(set(ids)) == 84  # 7 weekdays x 2 kinds x 6 slots
    assert "AM|2026-12-21|0330" in ids and "PM|2026-12-21|1100" in ids
    second = sh.update(first, ev, _flat_bars(), now)
    assert [e["id"] for e in second["entries"]] == ids
    assert all(e["fetched_at"] == "2026-12-21T13:10:00Z" for e in second["entries"])


def test_an_unpublished_target_is_left_for_a_later_run_not_logged() -> None:
    now = _utc(MON, 13, 10)
    ev = [
        e
        for e in _events(sh.recent_weekdays(now))
        if not (e[1] == "pm" and e[2] == pd.Timestamp(MON))
    ]
    rec = sh.update({"entries": []}, ev, _flat_bars(), now)
    assert not any(e["id"].startswith("PM|2026-12-21") for e in rec["entries"])
    assert sum(e["id"].startswith("AM|2026-12-21") for e in rec["entries"]) == 6
    assert not any(e["void"] for e in rec["entries"])  # 5 days have not passed


def test_an_unpublished_target_is_void_after_five_days() -> None:
    sat = _utc(date(2026, 12, 26), 13, 10)  # 5 d 6 h 40 min after Monday 06:30 -> Monday AM is void
    ev = [
        e
        for e in _events(sh.recent_weekdays(sat))
        if not (e[1] == "am" and e[2] == pd.Timestamp(MON))
    ]
    rec = sh.update({"entries": []}, ev, _flat_bars(), sat)
    mon_am = [e for e in rec["entries"] if e["id"].startswith("AM|2026-12-21")]
    assert len(mon_am) == 6 and all(e["void"] for e in mon_am)
    assert sh.count_summary(rec)["void"] == 6
    # Monday PM was published: real entries; and a void entry has no forecast fields to measure
    assert not any(e["void"] for e in rec["entries"] if e["id"].startswith("PM|2026-12-21"))
    assert all(e["target"] is None for e in mon_am)
    again = sh.update(rec, ev, _flat_bars(), sat)
    assert len(again["entries"]) == len(rec["entries"])  # a void slot is counted once


def test_a_slot_in_the_future_is_not_computed() -> None:
    now = _utc(MON, 9, 45)  # AM fix published; PM fix (11:30) not
    ev = [
        e
        for e in _events(sh.recent_weekdays(now))
        if not (e[1] == "pm" and e[2] == pd.Timestamp(MON))
    ]
    rec = sh.update({"entries": []}, ev, _flat_bars(), now)
    assert not any(e["id"].startswith("PM|2026-12-21") for e in rec["entries"])
    assert sum(e["id"].startswith("AM|2026-12-21") for e in rec["entries"]) == 6
    # even if the PM fix were (wrongly) in the record at 09:45, its later slots are not computed yet
    rec2 = sh.update({"entries": []}, _events(sh.recent_weekdays(now)), _flat_bars(), now)
    assert not any(e["id"].startswith("PM|2026-12-21") for e in rec2["entries"])


def test_entries_before_registered_from_are_not_created(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sh, "REGISTERED_FROM", datetime(2026, 12, 22, tzinfo=UTC))
    now = _utc(date(2026, 12, 23), 13, 10)
    rec = sh.update({"entries": []}, _events(_week()), _flat_bars(), now)
    assert rec["entries"] and all(e["slot_utc"] >= "2026-12-22" for e in rec["entries"])


def test_walk_forward_a_band_appears_only_after_20_prior_resolved_entries() -> None:
    now = _utc(MON, 13, 10)
    rec = {"entries": _hist(25)}  # 25 resolved PM 10:00 entries of L1 before the week
    out = sh.update(rec, _events(sh.recent_weekdays(now)), _flat_bars(), now)
    e = next(x for x in out["entries"] if x["id"] == "PM|2026-12-21|1000")
    assert e["band_L1"] is not None and e["band_L5"] is None  # no L5 history in the seed
    # a 09:00 slot has no earlier resolved entries of its own
    e9 = next(x for x in out["entries"] if x["id"] == "PM|2026-12-21|0900")
    assert e9["band_L1"] is None


# -- the files -------------------------------------------------------------------------------------


def test_load_record_refuses_a_record_for_another_hash(tmp_path: Path) -> None:
    p = tmp_path / "adr085_shadow.json"
    p.write_text('{"rule_sha256": "deadbeef", "entries": []}', encoding="utf-8")
    with pytest.raises(ValueError):
        sh.load_record(p)
    p.write_text("not json", encoding="utf-8")
    with pytest.raises(ValueError):  # an unreadable record is never overwritten
        sh.load_record(p)
    assert p.read_text(encoding="utf-8") == "not json"


def test_run_refuses_a_rule_that_no_longer_matches_its_hash(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(sh, "rule_hash", lambda: "0" * 64)
    with pytest.raises(RuntimeError):
        sh.run(_utc(MON, 13, 10), tmp_path, fetch=lambda _i: None)
    assert list(tmp_path.iterdir()) == []


def _write_ibja(data_dir: Path, days: list[date]) -> None:
    rows = [
        {"date": pd.Timestamp(d), "am_916": 60000.0 + 100 * i, "pm_916": 61000.0 + 100 * i}
        for i, d in enumerate(days)
    ]
    pd.DataFrame(rows).to_parquet(data_dir / "ibja_rates.parquet")


def _fetch(interval: str) -> pd.DataFrame:
    g = _flat_bars(1000.0 + 0.37)["fine" if interval == "5m" else "hourly"]
    return _frame(g)


def test_run_writes_the_record_once_and_logs_counts_only(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    now = _utc(MON, 13, 10)
    _write_ibja(tmp_path, sh.recent_weekdays(now))
    with caplog.at_level(logging.INFO):
        n = sh.run(now, tmp_path, fetch=_fetch)
        n2 = sh.run(now, tmp_path, fetch=_fetch)
    assert n == n2 == 84  # 7 weekdays x 2 kinds x 6 slots, the second run adds nothing
    rec = json.loads((tmp_path / "adr085_shadow.json").read_text(encoding="utf-8"))
    assert rec["rule_sha256"] == sh.RULE_SHA256 and len(rec["entries"]) == 84
    log = "\n".join(r.getMessage() for r in caplog.records)
    assert "ADR 085 shadow" in log
    # no price: no number with 3 or more digits other than counts, and none of the values written
    prices = {
        str(v)
        for e in rec["entries"]
        for k in ("H", "L1", "L5", "last_fix", "target")
        if (v := e.get(k)) is not None
    }
    assert prices and not any(p in log for p in prices)
    assert not re.search(r"\d{3,}", log.replace("ADR 085", "")), log


def test_a_failed_fetch_changes_nothing_and_logs_no_error_text(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    _write_ibja(tmp_path, [MON])

    def boom(_interval: str) -> pd.DataFrame:
        raise RuntimeError("secret-looking https://example.invalid/?token=abc123456")

    with caplog.at_level(logging.INFO):
        assert sh.run(_utc(MON, 13, 10), tmp_path, fetch=boom) == 0
    assert not (tmp_path / "adr085_shadow.json").exists()
    log = "\n".join(r.getMessage() for r in caplog.records)
    assert "RuntimeError" in log and "token" not in log and "abc123456" not in log
    out = capsys.readouterr().out
    assert out.startswith("::warning title=ADR 085 shadow::") and "RuntimeError" in out
    assert "token" not in out and "abc123456" not in out and "\n" not in out.strip()


def test_an_empty_frame_gives_a_warning_annotation_and_exit_zero_semantics(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    now = _utc(MON, 13, 10)
    _write_ibja(tmp_path, sh.recent_weekdays(now))
    assert sh.run(now, tmp_path, fetch=lambda _i: pd.DataFrame()) == 0  # returns, never raises
    out = capsys.readouterr().out.strip()
    assert (
        out
        == "::warning title=ADR 085 shadow::fine bars unavailable (empty); nothing computed this run"
    )
    assert not re.search(r"\d{3,}", out.replace("ADR 085", ""))


def test_a_run_that_adds_nothing_while_targets_are_published_prints_a_notice(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    now = _utc(MON, 13, 10)
    _write_ibja(tmp_path, sh.recent_weekdays(now))
    sh.run(now, tmp_path, fetch=_fetch)
    first = capsys.readouterr().out
    assert "::notice" not in first  # the first run added entries
    sh.run(now, tmp_path, fetch=_fetch)
    out = capsys.readouterr().out.strip()
    assert out.startswith("::notice title=ADR 085 shadow::no entry added or replaced;")
    assert "14 target fix(es) published in the window, 84 entries stored" in out
    prices = {"6000.0", "6100.0", "6100", "6000"}
    assert not any(p in out for p in prices)


def test_count_summary_counts_kinds_skips_and_voids() -> None:
    rec = {
        "entries": [
            {
                "kind": "AM",
                "void": False,
                "fine": {"skip": "stale_fine"},
                "hourly": {"s_bar_end": "x"},
            },
            {"kind": "AM", "void": False, "skip": "no_last_fix", "fine": None, "hourly": None},
            {"kind": "PM", "void": False, "fine": None, "hourly": {"skip": "stale_hourly"}},
            {"kind": "PM", "void": True},
        ]
    }
    assert sh.count_summary(rec) == {
        "entries": {"AM": 2, "PM": 1},
        "skipped": {"no_last_fix": 1, "stale_fine": 1, "stale_hourly": 1},
        "void": 1,
    }
