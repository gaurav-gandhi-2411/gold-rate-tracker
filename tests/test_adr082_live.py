"""ml/adr082_live.py: off means nothing changes; on means exactly the scored P4, else the current model.

Synthetic data, no network. The switch constants are only ever changed with monkeypatch here."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
import pytest
from ml import adr082_live as al
from ml import hourly_live as hl
from ml import narrowing_block as nb
from ml import runtime_leak_guard as rlg
from ml import shadow_082 as sh

from tests.test_analysis_anchored_p4_r4 import _world

EVENTS, KNOWN, LOGP, GTS, GV = _world(prem_sd=0.01)
G = pd.Series(np.exp(LOGP), index=pd.to_datetime(KNOWN, unit="s", utc=True))
GVZ = {
    datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%d"): float(v) * 100.0
    for t, v in zip(GTS, GV, strict=True)
}
PMS = [  # the synthetic fixes run past the synthetic bars; keep days that have bars
    e for e in EVENTS if e[1] == "pm" and e[0].timestamp() < KNOWN[-1] - 2 * 86400
]
TARGET = next(
    e for e in PMS[-12:] if e[2].dayofweek == 2
)  # a Wednesday: Tuesday's fixes precede it
DAY = TARGET[2]
CLOSE = datetime(
    DAY.year, DAY.month, DAY.day, 0, 40, tzinfo=UTC
)  # after slot 0 (22:15 the day before)
MORNING = datetime(DAY.year, DAY.month, DAY.day, 9, 0, tzinfo=UTC)  # after slot 2 (08:30)


def _case(now: datetime):
    known = [e for e in EVENTS if e[0] <= now]
    _t, kind, d, value = known[-1]
    out = {
        "active": True,
        "mode": "after_us_close" if kind == "pm" else "after_morning_rate",
        "model_version": "incumbent",
        "base_kind": kind,
        "base_date": d.strftime("%Y-%m-%d"),
        "base": round(value, 2),
        "target_kind": "pm",
        "pred": round(value * 1.001, 2),
        "half_width": round(value * 0.01, 2),
        "p_up": 0.55,
    }
    ctx = {"failed": False, "events": known, "g": G, "entries": [], "loaded": [], "windows": {}}
    return out, ctx


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(al, "PROMOTED_P4", frozenset(al.P4_WINDOWS))


def test_off_returns_the_same_object_and_touches_nothing(monkeypatch, tmp_path) -> None:
    def boom(*_a, **_k):
        raise AssertionError("used while off")

    for name in ("evaluate", "p4_at_latest_slot", "build_folds"):
        monkeypatch.setattr(al, name, boom)
    monkeypatch.setattr(sh, "fetch_gvz", boom)
    for now in (CLOSE, MORNING):
        out, ctx = _case(now)
        assert al.apply(out, ctx, now, rlg.LeakCheck(), tmp_path) is out
        al.record_decision(tmp_path, ctx, out, now)
    assert al.narrowing_source({"entries": []}, MORNING, "2026-01-01") is None
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("now", [CLOSE, MORNING])
def test_on_publishes_exactly_the_number_the_shadow_logs(on, monkeypatch, tmp_path, now) -> None:
    monkeypatch.setattr(sh, "REGISTERED_FROM", datetime(2000, 1, 1, tzinfo=UTC))
    out, ctx = _case(now)
    got = al.apply(out, ctx, now, rlg.LeakCheck(), tmp_path, GVZ)
    assert got["p4"]["live"] is True, got["p4"]
    slot_time = datetime.fromisoformat(got["p4"]["issued_at"].replace("Z", "+00:00"))
    rec = sh.update(
        {"entries": [], "skipped": {}}, ctx["events"], G, GVZ, slot_time + timedelta(minutes=5)
    )
    entry = next(e for e in rec["entries"] if e["kind"] == "PM")
    assert got["pred"] == pytest.approx(entry["p4_value"], abs=0.006)
    assert got["half_width"] == out["half_width"]  # no band promoted: the current width, re-centred
    assert got["model_version"] == al.version(out["mode"]) and got["p_up"] is None
    assert got["p4"]["side"] == ("up" if got["pred"] > out["base"] else "down")


def test_a_promoted_band_sets_the_width_around_p4(on, monkeypatch, tmp_path) -> None:
    out, ctx = _case(MORNING)
    fc = al.p4_at_latest_slot(ctx["events"], G, GVZ, MORNING)
    for band, field in al.BAND_FIELD.items():
        monkeypatch.setattr(al, "PROMOTED_BAND", band)
        got = al.apply(out, ctx, MORNING, rlg.LeakCheck(), tmp_path, GVZ)
        assert got["half_width"] == pytest.approx(fc["p4_value"] * fc[field], abs=0.006)
        assert got["p4"]["band"] == band and got["p4"]["replaced_half_width"] == out["half_width"]


def test_a_later_fix_or_bar_does_not_change_the_number(on, tmp_path) -> None:
    out, ctx = _case(MORNING)
    one = al.apply(out, ctx, MORNING, rlg.LeakCheck(), tmp_path, GVZ)
    g2 = G.copy()
    g2[g2.index > pd.Timestamp(MORNING.replace(hour=8, minute=30))] *= 3.0
    two = al.apply(out, {**ctx, "g": g2}, MORNING, rlg.LeakCheck(), tmp_path, GVZ)
    assert one["pred"] == two["pred"]


@pytest.mark.parametrize(
    "why", ["no_gvz", "stale_bars", "other_base", "failed_ctx", "leak", "weekend", "raise"]
)
def test_every_failure_keeps_the_current_models_numbers(on, monkeypatch, tmp_path, why) -> None:
    now = MORNING
    out, ctx = _case(now)
    gvz, lg = dict(GVZ), rlg.LeakCheck()
    if why == "no_gvz":
        gvz = {}
    elif why == "stale_bars":
        ctx["g"] = G[G.index < pd.Timestamp(now) - pd.Timedelta(hours=9)]
    elif why == "other_base":
        out["base"] += 1.0
    elif why == "failed_ctx":
        ctx["failed"] = True
    elif why == "leak":
        assert not lg.check_bar_ends(now, [now + timedelta(hours=1)], "test")
    elif why == "weekend":
        now = CLOSE + timedelta(days=(5 - CLOSE.weekday()) % 7)  # Saturday
    else:
        monkeypatch.setattr(al, "p4_at_latest_slot", lambda *_a: 1 / 0)
    got = al.apply(out, ctx, now, lg, tmp_path, gvz)
    assert {k: got[k] for k in out} == out
    assert not got.get("p4", {}).get("live")


def _entry(i: int, window: str, pred: float, target: float, band: str | None = "E3c") -> dict:
    day = (datetime(2026, 1, 1, tzinfo=UTC) + timedelta(days=i)).isoformat()
    return {
        "logged_at": day,
        "window": al.record_window(window),
        "base_at": day,
        "base_date": day[:10],
        "base": 1000.0,
        "pred": pred,
        "half_width": 10.0,
        "replaced_half_width": 10.0,
        "band": band,
        "target": target,
        "target_kind": "pm",
    }


def test_a_bad_live_record_demotes_and_stays_demoted(on, tmp_path) -> None:
    rng = np.random.default_rng(42)
    bad = [
        _entry(i, "after_morning_rate", 1000.0 + 20 + rng.normal(), 1000.0 - rng.uniform(1, 3))
        for i in range(60)
    ]
    out, ctx = _case(MORNING)
    ctx["entries"] = bad
    got = al.apply(out, ctx, MORNING, rlg.LeakCheck(), tmp_path, GVZ)
    assert got["p4"] == {"live": False, "reason": "demoted"} and got["pred"] == out["pred"]
    ctx["entries"] = []  # sticky: a clean record later does not bring it back
    assert al.apply(out, ctx, MORNING, rlg.LeakCheck(), tmp_path, GVZ)["p4"]["reason"] == "demoted"


def test_an_unreadable_state_file_keeps_the_current_model(on, tmp_path) -> None:
    p = tmp_path / "model_demotion_state__adr082_p4_after_morning_rate.json"
    p.write_text("{", encoding="utf-8")
    out, ctx = _case(MORNING)
    got = al.apply(out, ctx, MORNING, rlg.LeakCheck(), tmp_path, GVZ)
    assert got["p4"]["live"] is False and p.read_text(encoding="utf-8") == "{"


@pytest.mark.parametrize(
    ("hits", "width", "breach"),
    [(24, 10.0, False), (17, 10.0, True), (18, 10.0, False), (29, 10.0, True), (24, 12.6, True)],
)
def test_the_band_rule_of_adr_082(hits, width, breach) -> None:
    folds = [
        {"pred": 100.0, "pm1": 100.0 if i < hits else 200.0, "half_width": width,
         "replaced_half_width": 10.0, "band": "E3c"}
        for i in range(30)
    ]  # fmt: skip
    assert al.band_breach(folds)["breach"] is breach
    assert al.band_breach(folds[:29])["breach"] is False  # not judged below 30 days


def test_the_decision_is_recorded_resolved_and_ignored_by_the_hourly_model(on, tmp_path) -> None:
    out, ctx = _case(MORNING)
    got = al.apply(out, ctx, MORNING, rlg.LeakCheck(), tmp_path, GVZ)
    al.record_decision(tmp_path, ctx, got, MORNING)
    entries = hl.resolve(hl.load_record(tmp_path), EVENTS)
    assert len(entries) == 1 and entries[0]["target"] == pytest.approx(TARGET[3], abs=0.01)
    fold = al.build_folds(entries, "after_morning_rate")[0]
    assert fold["pm0"] * math.exp(fold["ret"]) == pytest.approx(got["pred"])
    assert all(hl.build_folds(entries, w) == [] for w in hl.WINDOWS)


def test_the_narrowing_source_makes_a_block_the_page_accepts(monkeypatch) -> None:
    monkeypatch.setattr(sh, "REGISTERED_FROM", datetime(2000, 1, 1, tzinfo=UTC))
    monkeypatch.setattr(al, "PROMOTED_BAND", "R4c")
    rec = {"entries": [], "skipped": {}}
    prev = next(e for e in reversed(PMS) if e[0] < TARGET[0])
    for day in (prev[2], DAY):
        for spec in sh.ISSUES["PM"][:3]:
            t = datetime.fromtimestamp(sh._slot_time(day, spec), UTC) + timedelta(minutes=5)
            rec = sh.update(rec, [e for e in EVENTS if e[0] <= t], G, GVZ, t)
    src = al.narrowing_source(rec, MORNING, prev[2].strftime("%Y-%m-%d"))
    assert src is not None and len(src["slots"]) == 3 and len(src["live_days"]) == 1
    json.dumps(src)
    block = nb.build(src, MORNING)
    assert block is not None and block["band"] == "R4c" and block["live_record"]["n"] == 1
    assert src["next_issue_at"] == f"{DAY:%Y-%m-%d}T10:30:00Z"
    # days before the promotion are never counted as shown live
    assert al.narrowing_source(rec, MORNING, "2099-01-01")["live_days"] == []
