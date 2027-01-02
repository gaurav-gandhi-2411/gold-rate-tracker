"""ADR 082 shadow (ml/shadow_082.py): same numbers as the ADR 081 backtest for the same origin, no look-ahead,
idempotent entries, void and late handling. Synthetic data; no network."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
import pytest
from ml import shadow_082 as sh
from scripts import analysis_anchored_p4_r4 as ap
from scripts import analysis_range_intraday as ari

from tests.test_analysis_anchored_p4_r4 import _world


def test_parameters_equal_the_adr_081_backtest_constants() -> None:
    assert {k: [tuple(s) for s in v] for k, v in ari.ISSUES.items()} == sh.ISSUES
    assert [list(b) for b in sh.BUCKETS] == [list(b) for b in ari.BUCKETS]
    assert (sh.MAX_HOURS, sh.MAX_STALE_H, sh.HL_SLOW, sh.HL_FAST) == (
        ari.MAX_HOURS,
        ari.MAX_STALE_H,
        ari.HL_SLOW,
        ari.HL_FAST,
    )
    assert (sh.BETA_WINDOW, sh.BETA_MIN, sh.BETA_MAX) == (ap.BETA_WINDOW, ap.BETA_MIN, ap.BETA_MAX)
    assert (sh.CONF_WINDOW, sh.CONF_MIN) == (ap.CONF_WINDOW, ap.CONF_MIN)
    assert (sh.SR_HALF_LIFE, sh.MIN_SR_FIXES, sh.NOMINAL) == (
        ap.SR_HALF_LIFE,
        ap.MIN_SR_FIXES,
        ap.NOMINAL,
    )
    assert pytest.approx(ari.GVZ_HOURLY_DIV) == sh.GVZ_HOURLY_DIV


def _setup(prem_sd: float = 0.01):
    events, known, logp, gts, gv = _world(prem_sd=prem_sd)
    slow, fast = ap.hourly_features(known, logp)
    rows = ap.score(ap.build_origins(events, known, logp, slow, fast, gts, gv))
    return events, known, logp, slow, fast, gts, gv, rows


def test_the_shadow_reproduces_the_backtest_for_the_same_origin() -> None:
    events, known, logp, slow, fast, gts, gv, rows = _setup()
    late = rows[len(rows) // 2 :: max(1, len(rows) // 24)]
    assert len(late) >= 10
    for r in late:
        s = r["t"]
        trunc = [e for e in events if e[0].timestamp() <= s]
        hist = sh.resolved_origins(trunc, known, logp, slow, fast, gts, gv)
        o, _inputs, why = sh.open_origin(
            trunc, known, logp, slow, fast, gts, gv, r["fix"], r["d"], r["slot"]
        )
        assert o is not None, why
        fc = sh.forecast_open(hist, o)
        assert fc is not None
        assert fc["beta"] == pytest.approx(r["beta"], abs=1e-12)
        assert fc["half_e3c"] == pytest.approx(r["wE"], abs=1e-12)
        assert fc["half_r4"] == pytest.approx(r["wR"], abs=1e-12)
        assert fc["half_r4c"] == pytest.approx(sh.K_R4C[r["fix"]] * r["wR"], abs=1e-12)
        assert fc["centre_logret"] == pytest.approx(r["beta"] * r["wpre"], abs=1e-12)
        assert fc["p4_value"] == pytest.approx(r["pl"] * np.exp(r["beta"] * r["wpre"]))


def test_an_entry_does_not_change_when_later_data_changes() -> None:
    events, known, logp, slow, fast, gts, gv, rows = _setup()
    r = rows[-40]
    s = r["t"]
    trunc = [e for e in events if e[0].timestamp() <= s]
    hist = sh.resolved_origins(trunc, known, logp, slow, fast, gts, gv)
    o, _, _ = sh.open_origin(trunc, known, logp, slow, fast, gts, gv, r["fix"], r["d"], r["slot"])
    base = sh.forecast_open(hist, o)
    # fixes published after the slot are not part of the open origin's inputs (the target itself included)
    later = [(ft, k, d, v * 5.0) for ft, k, d, v in events if ft.timestamp() > s]
    t2 = [e for e in later + trunc if e[0].timestamp() <= s]
    hist2 = sh.resolved_origins(t2, known, logp, slow, fast, gts, gv)
    o2, _, _ = sh.open_origin(t2, known, logp, slow, fast, gts, gv, r["fix"], r["d"], r["slot"])
    assert sh.forecast_open(hist2, o2) == base


def test_candidate_slots_follow_the_adr_081_calendar() -> None:
    # Sunday 22:15Z is slot 0 of Monday's AM and PM fixes; Friday 22:15Z targets a Saturday: none.
    sun = datetime(2026, 12, 13, 22, 40, tzinfo=UTC)
    got = sh.candidate_slots(sun)
    assert {(k, d.strftime("%Y-%m-%d"), s) for k, d, s in got} == {
        ("AM", "2026-12-14", 0),
        ("PM", "2026-12-14", 0),
    }
    fri = datetime(2026, 12, 11, 22, 40, tzinfo=UTC)
    assert sh.candidate_slots(fri) == []
    tue = datetime(2026, 12, 15, 6, 40, tzinfo=UTC)  # PM slot 1 is 06:30 on the fix day
    assert {(k, s) for k, _d, s in sh.candidate_slots(tue)} == {("AM", 3), ("PM", 1)}
    assert sh.candidate_slots(datetime(2026, 12, 15, 13, 0, tzinfo=UTC)) == []  # past the 90 min


def _bars(known, logp) -> pd.Series:
    idx = pd.to_datetime(known, unit="s", utc=True)
    return pd.Series(np.exp(logp), index=idx)


def test_p4_look_comparators_equal_the_live_models_at_each_entry_slot() -> None:
    """ADR 082 Interpretation 2: scripts/look_adr082.py takes an entry's window from last_fix_at and
    the hourly model's forecast as last_fix x exp(0.5 x w_pre). Both must equal what the live code
    (ml.nextfix_intraday.forecast_at, the function ADR 083 serves) says at the same slot."""
    from ml import nextfix_intraday as ni
    from scripts import look_adr082 as lk

    events, known, logp, slow, fast, gts, gv, rows = _setup()
    g = _bars(known, logp)
    seen: set[str] = set()
    for r in [r for r in rows if r["fix"] == "PM"][-80:]:
        s = datetime.fromtimestamp(r["t"], UTC)
        trunc = [e for e in events if e[0].timestamp() <= r["t"]]
        o, _, why = sh.open_origin(trunc, known, logp, slow, fast, gts, gv, "PM", r["d"], r["slot"])
        assert o is not None, why
        live = ni.forecast_at(trunc, g, s)
        assert live is not None
        entry = {"last_fix_at": sh._iso(o["last_fix_at"]), "issued_for": sh._iso(s)}
        assert lk.window_of(entry) == live["window"]
        seen.add(live["window"])
        assert o["pl"] == pytest.approx(live["base"], abs=0.01)
        if live["window"] == "after_morning_rate":
            mine = o["pl"] * np.exp(0.5 * o["wpre"])
            assert mine == pytest.approx(live["pred"]["beta_0.5"], abs=0.01)
    assert seen == {"after_us_close", "after_morning_rate"}  # both windows were exercised


def test_p4_look_constants_match_ml_nextfix() -> None:
    from ml import nextfix
    from scripts import look_adr082 as lk

    assert lk.US_CLOSE_UTC == nextfix.US_CLOSE_UTC
    assert "{:02d}:{:02d}".format(*nextfix.IBJA_AM_PUBLISH_UTC) == lk.AM_PUBLISH_HHMM


def _run_at(monkeypatch, now: datetime, rec=None, events=None, world=None):
    monkeypatch.setattr(sh, "REGISTERED_FROM", datetime(2000, 1, 1, tzinfo=UTC))
    ev, known, logp, gts, gv = world
    g = _bars(known, logp)
    gvz = {
        (datetime.fromtimestamp(t, UTC)).strftime("%Y-%m-%d"): float(v) * 100.0
        for t, v in zip(gts, gv, strict=True)
    }
    rec = rec or {"entries": [], "skipped": {}, "gvz": {}}
    return sh.update(rec, events if events is not None else ev, g, gvz, now)


def test_update_logs_each_slot_once_and_resolves_the_target(monkeypatch) -> None:
    world = _world(prem_sd=0.01)
    events = world[0]
    pm = [e for e in events if e[1] == "pm"][100]
    d = pm[2]
    slot0 = datetime(d.year, d.month, d.day, 6, 30, tzinfo=UTC)  # PM slot 1
    now = slot0 + timedelta(minutes=20)
    pub = [e for e in events if e[0] < now]
    rec = _run_at(monkeypatch, now, events=pub, world=world)
    ids = {e["id"] for e in rec["entries"]}
    assert f"PM|{d.strftime('%Y-%m-%d')}|1" in ids
    again = _run_at(monkeypatch, now, rec=rec, events=pub, world=world)
    assert [e["id"] for e in again["entries"]] == [e["id"] for e in rec["entries"]]
    assert all(e["target"] is None for e in again["entries"])
    full = _run_at(monkeypatch, pm[0] + timedelta(hours=1), rec=again, events=events, world=world)
    got = {e["id"]: e for e in full["entries"]}[f"PM|{d.strftime('%Y-%m-%d')}|1"]
    assert got["target"] == round(pm[3], 2)


def test_a_slot_missed_by_more_than_the_lateness_is_not_logged(monkeypatch) -> None:
    world = _world(prem_sd=0.01)
    events = world[0]
    pm = [e for e in events if e[1] == "pm"][100]
    d = pm[2]
    now = datetime(d.year, d.month, d.day, 6, 30, tzinfo=UTC) + timedelta(minutes=95)
    rec = _run_at(monkeypatch, now, events=[e for e in events if e[0] < now], world=world)
    assert all(not e["id"].endswith("|1") or not e["id"].startswith("PM") for e in rec["entries"])


def test_nothing_is_logged_once_the_target_fix_is_published(monkeypatch) -> None:
    world = _world(prem_sd=0.01)
    events = world[0]
    am = [e for e in events if e[1] == "am"][100]
    d = am[2]
    # AM slot 3 is 05:30; a run at 06:40 is late and after the 06:30 publication
    now = datetime(d.year, d.month, d.day, 6, 40, tzinfo=UTC)
    rec = _run_at(monkeypatch, now, events=events, world=world)
    assert not [e for e in rec["entries"] if e["kind"] == "AM" and e["target_date"] == str(d)[:10]]


def test_an_unpublished_target_becomes_void_after_five_days(monkeypatch) -> None:
    world = _world(prem_sd=0.01)
    events = world[0]
    pm = [e for e in events if e[1] == "pm"][100]
    d = pm[2]
    now = datetime(d.year, d.month, d.day, 6, 30, tzinfo=UTC) + timedelta(minutes=10)
    pub = [e for e in events if e[0] < now]
    rec = _run_at(monkeypatch, now, events=pub, world=world)
    assert rec["entries"] and not any(e["void"] for e in rec["entries"])
    no_fix = [e for e in events if e[0] < now]  # the fix is never published
    later = _run_at(monkeypatch, now + timedelta(days=6), rec=rec, events=no_fix, world=world)
    assert all(e["void"] for e in later["entries"] if e["target"] is None)


def test_run_refuses_a_rule_that_no_longer_matches_its_hash(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(sh, "rule_hash", lambda: "0" * 64)
    with pytest.raises(RuntimeError):
        sh.run(datetime(2027, 1, 4, 12, 0, tzinfo=UTC), tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_load_record_refuses_a_record_for_another_hash(tmp_path) -> None:
    p = tmp_path / "adr082_shadow.json"
    p.write_text('{"rule_sha256": "deadbeef", "entries": []}', encoding="utf-8")
    with pytest.raises(ValueError):
        sh.load_record(p)
    p.write_text("not json", encoding="utf-8")
    with pytest.raises(ValueError):  # an unreadable record is never overwritten
        sh.load_record(p)


def test_gvz_close_is_known_from_2200z_of_its_own_day() -> None:
    """ADR 081's convention; a slot before 22:00Z must never see the same day's close."""
    assert sh.gvz_known_at("2026-12-11") == datetime(2026, 12, 11, 22, 0, tzinfo=UTC).timestamp()
    assert sh.gvz_known_at("2026-12-11") > datetime(2026, 12, 11, 10, 30, tzinfo=UTC).timestamp()


def test_a_fix_published_after_the_issue_time_never_enters_beta_or_the_band_window() -> None:
    """Planted-defect guard: an origin whose target fix is published after S (extreme values) must
    leave P4, E3c and R4c for the open origin unchanged."""
    events, known, logp, slow, fast, gts, gv, rows = _setup()
    r = rows[len(rows) // 2]
    trunc = [e for e in events if e[0].timestamp() <= r["t"]]
    hist = sh.resolved_origins(trunc, known, logp, slow, fast, gts, gv)
    o, _, _ = sh.open_origin(trunc, known, logp, slow, fast, gts, gv, r["fix"], r["d"], r["slot"])
    base = sh.forecast_open(hist, o)
    assert base is not None
    poison = [
        dict(
            x,
            ft=o["t"] + 1800.0,
            y=9.0,
            wpre=0.5,
            r=9.0,
            bucket=o["bucket"],
            fix=o["fix"],
            hours=o["hours"],
        )
        for x in hist[-3:]
    ]
    assert sh.forecast_open(hist + poison, o) == base


def test_a_full_run_writes_only_its_own_file_and_leaves_the_live_files_untouched(
    monkeypatch, tmp_path
) -> None:
    """The live-forecast-unchanged proof: a sentinel forecast.json and prices.json are byte-identical
    after a real run() on a data directory, and the only new file is the shadow record."""
    monkeypatch.setattr(sh, "REGISTERED_FROM", datetime(2000, 1, 1, tzinfo=UTC))
    events, known, logp, gts, gv = _world(prem_sd=0.01)
    ibja = pd.DataFrame(
        {
            "date": [e[2] for e in events if e[1] == "pm"],
            "am_916": [e[3] * 10.0 for e in events if e[1] == "am"],
            "pm_916": [e[3] * 10.0 for e in events if e[1] == "pm"],
        }
    )
    ibja.to_parquet(tmp_path / "ibja_rates.parquet")
    start = pd.to_datetime(known - 3600.0, unit="s", utc=True)  # bars are labelled by their START
    pd.DataFrame({"gold_usd": np.exp(logp), "usd_inr": np.ones(len(logp))}, index=start).to_parquet(
        tmp_path / "macro_intraday.parquet"
    )
    live = {"forecast.json": b'{"next_fix": {"active": true}}\n', "prices.json": b"[1, 2, 3]\n"}
    for name, body in live.items():
        (tmp_path / name).write_bytes(body)
    gvz = {
        datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%d"): float(v) * 100.0
        for t, v in zip(gts, gv, strict=True)
    }
    monkeypatch.setattr(sh, "fetch_gvz", lambda cache: gvz)
    monkeypatch.setattr(sh.nextfix, "IBJA_PATH", tmp_path / "ibja_rates.parquet")
    pm = [e for e in events if e[1] == "pm"][100]
    d = pm[2]
    now = datetime(d.year, d.month, d.day, 6, 30, tzinfo=UTC) + timedelta(minutes=15)
    before = {p.name for p in tmp_path.iterdir()}
    sh.run(now, tmp_path)
    after = {p.name for p in tmp_path.iterdir()}
    assert after - before == {"adr082_shadow.json"}
    for name, body in live.items():
        assert (tmp_path / name).read_bytes() == body


def _entry(kind: str, day: str, slot: int, target: float | None = 1.0, void: bool = False) -> dict:
    return {"kind": kind, "target_date": day, "slot": slot, "target": target, "void": void}


def test_paired_days_need_a_published_pm_target_and_a_live_p3_fold() -> None:
    rec = {
        "entries": [
            _entry("PM", "2026-12-15", 0),
            _entry("PM", "2026-12-15", 1),  # same fix twice: one day
            _entry("PM", "2026-12-16", 2),  # no after-close slot: a band day, not a P4 day
            _entry("PM", "2026-12-17", 0, target=None),  # not yet published
            _entry("PM", "2026-12-18", 0, void=True),  # a holiday
            _entry("PM", "2026-12-19", 0),  # P3 fold is retro
            _entry("PM", "2026-12-22", 0),  # no P3 fold at all
            _entry("AM", "2026-12-15", 0),  # AM never pairs
        ]
    }
    folds = [
        {"d1": "2026-12-15", "retro": False},
        {"d1": "2026-12-16"},
        {"d1": "2026-12-17", "retro": False},
        {"d1": "2026-12-18", "retro": False},
        {"d1": "2026-12-19", "retro": True},
    ]
    c = sh.paired_day_counts(rec, folds)
    assert c["band_days"] == ["2026-12-15", "2026-12-16"]
    assert c["p4_days"] == ["2026-12-15"]
    assert c["entries_by_kind"] == {"AM": 1, "PM": 6}


def test_paired_day_counts_read_no_price_or_error() -> None:
    """The count must not depend on the forecast or the target's value (nothing is scored)."""
    base = {"entries": [_entry("PM", "2026-12-15", 0, target=100.0)]}
    other = {"entries": [{**_entry("PM", "2026-12-15", 0, target=999.0), "p4_value": 5.0}]}
    folds = [{"d1": "2026-12-15", "retro": False}]
    assert sh.paired_day_counts(base, folds) == sh.paired_day_counts(other, folds)


@pytest.mark.parametrize(
    ("have", "need", "today", "want"),
    [
        (15, 15, datetime(2026, 12, 19, 20, tzinfo=UTC), "2026-12-19"),  # already met: today
        (0, 1, datetime(2026, 12, 19, 20, tzinfo=UTC), "2026-12-21"),  # Sat -> Mon
        (4, 15, datetime(2026, 12, 19, 20, tzinfo=UTC), "2027-01-04"),  # 11 weekdays later
        (4, 20, datetime(2026, 12, 19, 20, tzinfo=UTC), "2027-01-11"),
    ],
)
def test_projected_look_day_counts_weekdays_only(have, need, today, want) -> None:
    assert sh.projected_look_day(have, need, today) == want


@pytest.mark.parametrize(
    ("days", "need"), [(9, 60), (59, 60), (60, 100), (99, 100), (100, 150), (150, 150), (151, 150)]
)
def test_the_log_counts_p4s_days_towards_its_next_look(
    monkeypatch, tmp_path, caplog, days, need
) -> None:
    """Interpretation 6 has looks at 60, 100 and 150 days; the old 20-day look must not show up again."""
    (tmp_path / sh.nextfix.IBJA_PATH.name).write_bytes(b"")
    rec = {"entries": [], "skipped": {}, "gvz": {}}
    monkeypatch.setattr(sh.nextfix, "load_ibja_full", lambda path: None)
    monkeypatch.setattr(sh.nextfix, "fix_events", lambda ibja: [])
    monkeypatch.setattr(sh.nextfix, "load_oos", lambda path: [])
    monkeypatch.setattr(sh.nextfix_intraday, "load_bars", lambda data_dir: None)
    monkeypatch.setattr(sh, "load_record", lambda path: rec)
    monkeypatch.setattr(sh, "fetch_gvz", lambda cache: cache)
    monkeypatch.setattr(sh, "update", lambda *a: rec)
    counts = {"band_days": [], "p4_days": ["d"] * days, "entries_by_kind": {"AM": 0, "PM": 0}}
    monkeypatch.setattr(sh, "paired_day_counts", lambda rec, folds: counts)
    with caplog.at_level("INFO"):
        sh.run(datetime(2027, 1, 4, 12, 0, tzinfo=UTC), tmp_path)
    assert f"P4 {days}/{need};" in caplog.text
