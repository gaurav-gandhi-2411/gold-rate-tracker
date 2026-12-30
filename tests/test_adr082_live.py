"""ml/adr082_live.py: off means nothing changes; on means exactly the scored P4, else the current model.

Synthetic data, no network. The switch constants are only ever changed with monkeypatch here."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml
from ml import adr082_live as al
from ml import hourly_live as hl
from ml import narrowing_block as nb
from ml import runtime_leak_guard as rlg
from ml import shadow_082 as sh

from tests.test_analysis_anchored_p4_r4 import _world

pytestmark = pytest.mark.usefixtures("own_side_files")

ROOT = Path(__file__).resolve().parent.parent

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


@pytest.fixture(autouse=True)
def off(monkeypatch):
    """Every test starts from the switches off, also after a look has turned one on for real."""
    monkeypatch.setattr(al, "PROMOTED_P4", frozenset())
    monkeypatch.setattr(al, "PROMOTED_BAND", None)
    monkeypatch.setattr(al, "PROMOTED_BAND_ON", None)


@pytest.fixture
def on(off, monkeypatch):
    monkeypatch.setattr(al, "PROMOTED_P4", frozenset(al.P4_WINDOWS))


def test_off_returns_the_same_object_and_touches_nothing(monkeypatch, tmp_path) -> None:
    used: list[str] = []  # recorded, not raised: apply() would swallow an exception

    def spy(name):
        return lambda *_a, **_k: used.append(name)

    for name in ("_apply", "evaluate", "p4_at_latest_slot", "build_folds"):
        monkeypatch.setattr(al, name, spy(name))
    monkeypatch.setattr(sh, "fetch_gvz", spy("fetch_gvz"))
    for now in (CLOSE, MORNING):
        out, ctx = _case(now)
        assert al.apply(out, ctx, now, rlg.LeakCheck(), tmp_path) is out
        al.record_decision(tmp_path, ctx, out, now)
    assert al.narrowing_source({"entries": []}, MORNING, "2026-01-01", tmp_path, []) is None
    assert not list(tmp_path.iterdir()) and used == []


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
    "why",
    [
        "no_gvz",
        "stale_bars",
        "other_base",
        "other_day",
        "am_target",
        "failed_ctx",
        "leak",
        "weekend",
        "after_the_fix",
        "raise",
    ],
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
    elif why == "other_day":
        out["base_date"] = "2020-01-01"
    elif why == "am_target":
        out["target_kind"] = "am"
    elif why == "after_the_fix":
        now = TARGET[0] + timedelta(minutes=5)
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
        "target_day": day[:10],
        "target_date": day[:10],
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


def test_a_fix_on_another_day_than_forecast_is_void_not_scored() -> None:
    ok = _entry(0, "after_us_close", 1001.0, 1002.0)
    holiday = {**_entry(1, "after_us_close", 1001.0, 1050.0), "target_date": "2026-01-05"}
    folds = al.build_folds([ok, holiday], "after_us_close")
    assert [f["d0"] for f in folds] == ["2026-01-01"]


def test_folds_are_per_window_and_the_last_decision_for_a_fix_counts() -> None:
    first = _entry(0, "after_us_close", 1001.0, 1002.0)
    last = {**first, "logged_at": "2026-01-01T09:00:00Z", "pred": 1005.0}
    assert [f["pred"] for f in al.build_folds([last, first], "after_us_close")] == [1005.0]
    assert al.build_folds([first, last], "after_morning_rate") == []


def test_a_demoted_band_gives_the_old_width_back_and_leaves_p4_live(on, monkeypatch, tmp_path):
    monkeypatch.setattr(al, "PROMOTED_BAND", "E3c")
    out, ctx = _case(MORNING)
    good_point = [  # P4 is right each day, but the band is 1.5x as wide as the one it replaced
        {**_entry(i, "after_morning_rate", 1005.0, 1005.0 + (60 if i % 5 == 0 else 1)),
         "half_width": 15.0}
        for i in range(30)
    ]  # fmt: skip
    ctx["entries"] = good_point
    got = al.apply(out, ctx, MORNING, rlg.LeakCheck(), tmp_path, GVZ)
    assert got["p4"]["live"] is True and got["p4"]["band"] is None
    assert got["half_width"] == out["half_width"]
    # the other window has its own state
    other = al.evaluate(tmp_path, "after_us_close", [], MORNING)
    assert other["checked"] and not other["demoted"] and not other["band_demoted"]


def test_a_fallback_run_records_nothing(on, tmp_path) -> None:
    out, ctx = _case(MORNING)
    al.record_decision(tmp_path, ctx, {**out, "p4": {"live": False, "reason": "x"}}, MORNING)
    assert not (tmp_path / hl.RECORD_FILE).exists()


def test_a_full_run_is_wired_off_unchanged_on_live_and_recorded_once(monkeypatch, tmp_path) -> None:
    from ml import inference, nextfix

    from tests.test_hourly_live import _run_world

    monkeypatch.setattr(nextfix, "MIN_TRAIN", 40)
    monkeypatch.setattr(sh, "fetch_gvz", lambda _c: {f"2026-{m:02d}-01": 15.0 for m in range(1, 8)})
    now = datetime(2026, 7, 27, 8, 45, tzinfo=UTC)
    (tmp_path / "off").mkdir()
    (tmp_path / "on").mkdir()
    off = _run_world(tmp_path / "off", now, blank_pm_of_last=True)["forecast"]
    assert off["active"] is True and "p4" not in off
    monkeypatch.setattr(al, "PROMOTED_P4", frozenset(al.P4_WINDOWS))
    out = _run_world(tmp_path / "on", now, blank_pm_of_last=True)
    fc = out["forecast"]
    assert fc["p4"]["live"] is True, fc["p4"]
    assert fc["pred"] != off["pred"] and fc["half_width"] == off["half_width"]
    rec = hl.load_record(tmp_path / "on")
    assert [e["window"] for e in rec] == ["p4_after_morning_rate"]  # the hourly model logs nothing

    monkeypatch.setattr(nextfix, "run", lambda **_k: out)
    block = inference._next_fix_block(now, 14000, {"slope": 1.0, "valid": True})
    assert block["active"] is True and block["predicted_ibja"] == fc["pred"]
    assert block["direction"] == {"show": False, "side": fc["p4"]["side"], "probability": None}
    assert block["range_record"] == {"coverage": None, "n": None}
    assert block["hourly_live"]["live"] is False


def test_inference_after_the_us_close_needs_no_probability_from_p4(monkeypatch) -> None:
    from ml import inference, nextfix

    from tests.test_nextfix import _run_with

    out, _ctx = _case(CLOSE)
    fc = {**out, "p_up": None, "p4": {"live": True, "side": "down", "issued_at": "x", "band": None}}
    monkeypatch.setattr(nextfix, "run", _run_with(fc))
    block = inference._next_fix_block(datetime.now(UTC), 13725, {"slope": 1.0})
    assert block["active"] is True and block["direction"]["show"] is False
    assert block["direction"]["side"] == "down" and "p_up" not in block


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
def test_the_band_rule_of_adr_082(monkeypatch, hits, width, breach) -> None:
    monkeypatch.setattr(al, "PROMOTED_BAND", "E3c")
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


def _narrow_days(misses: int, n: int = 12) -> list[dict]:
    return [
        {"err": 0.03 if i < misses else 0.001, "half": 0.01, "replaced_half": 0.02}
        for i in range(n)
    ]


def test_a_band_that_misses_too_often_is_demoted_long_before_day_30(on, monkeypatch, tmp_path):
    monkeypatch.setattr(al, "PROMOTED_BAND", "E3c")
    out, ctx = _case(MORNING)
    ctx["entries"] = [  # P4 beats holding every day, but its band misses 9 days of 12
        _entry(i, "after_morning_rate", 1030.0, 1030.0 + (12 if i % 4 else 1)) for i in range(12)
    ]
    got = al.apply(out, ctx, MORNING, rlg.LeakCheck(), tmp_path, GVZ)
    assert got["p4"]["live"] is True and got["p4"]["band"] is None
    state = json.loads(
        (tmp_path / "model_demotion_state__adr082_band_after_morning_rate.json").read_text()
    )
    assert state["demoted"] is True and state["reasons"][0]["rule"] == "band_live"
    # sticky: a clean record afterwards does not bring it back
    good = [_entry(i, "after_morning_rate", 1030.0, 1031.0) for i in range(12)]
    ctx["entries"] = good
    again = al.apply(out, ctx, MORNING, rlg.LeakCheck(), tmp_path, GVZ)
    assert again["p4"]["band"] is None


def test_the_monitor_uses_the_registered_width_limit() -> None:
    from ml import band_monitor as bm

    assert bm.BAND_LIVE_RULE["width_ratio_max"] == al.BAND_WIDTH_RATIO
    assert "1.25" in json.dumps(sh.RULE["promotion"]["demotion"])


def test_the_card_has_its_own_sticky_state_and_fails_closed(tmp_path) -> None:
    assert al.evaluate_card(tmp_path, _narrow_days(9, 9), MORNING) is True  # below the first look
    assert al.evaluate_card(tmp_path, _narrow_days(2), MORNING) is True
    assert al.evaluate_card(tmp_path, _narrow_days(9), MORNING) is False
    assert al.evaluate_card(tmp_path, _narrow_days(0), MORNING) is False  # sticky
    bad = tmp_path / "other"
    bad.mkdir()
    assert (
        al.evaluate_card(bad, [{"err": math.nan, "half": 1.0, "replaced_half": 1.0}], MORNING)
        is False
    )


def test_the_replaced_width_is_the_one_the_look_compares_with() -> None:
    from scripts import look_adr082 as look

    rng = np.random.default_rng(42)
    folds = []
    for i in range(80):
        day = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(days=i)
        folds.append(
            {
                "d0": f"{day:%Y-%m-%d}",
                "d1": f"{day + timedelta(days=1):%Y-%m-%d}",
                "pm0": 1000.0,
                "pm1": 1000.0 * math.exp(rng.normal(0, 0.01)),
                "ret": rng.normal(0, 0.002),
                "vol": 0.01 + 0.001 * (i % 5),
                "retro": i < 70,
            }
        )
    ours = al.replaced_half_by_target(folds)
    theirs = look.live_band_by_target(folds)
    assert set(ours) == set(theirs) and len(ours) == 10
    for day, h in ours.items():
        assert h == pytest.approx((theirs[day]["hi"] - theirs[day]["lo"]) / 2, abs=1e-12)


def test_the_narrowing_source_makes_a_block_the_page_accepts(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(sh, "REGISTERED_FROM", datetime(2000, 1, 1, tzinfo=UTC))
    monkeypatch.setattr(al, "PROMOTED_BAND", "R4c")
    rec = {"entries": [], "skipped": {}}
    prev = next(e for e in reversed(PMS) if e[0] < TARGET[0])
    for day in (prev[2], DAY):
        for spec in sh.ISSUES["PM"][:3]:
            t = datetime.fromtimestamp(sh._slot_time(day, spec), UTC) + timedelta(minutes=5)
            rec = sh.update(rec, [e for e in EVENTS if e[0] <= t], G, GVZ, t)
    since = prev[2].strftime("%Y-%m-%d")
    monkeypatch.setattr(al, "replaced_half_by_target", lambda _f: {since: 0.05})
    monkeypatch.setattr(al, "PROMOTED_P4", frozenset({"after_us_close"}))
    only_range = al.narrowing_source(rec, MORNING, since, tmp_path, [])
    # until P4 is promoted in both windows its value is nowhere in the card's data (GG, 2026-12-26)
    assert only_range is not None and "centre" not in json.dumps(only_range)
    block = nb.build(only_range, MORNING)
    assert block is not None and "centre" not in json.dumps(block)
    monkeypatch.setattr(al, "PROMOTED_P4", frozenset(al.P4_WINDOWS))
    src = al.narrowing_source(rec, MORNING, since, tmp_path, [])
    assert src is not None and len(src["slots"]) == 3 and len(src["live_days"]) == 1
    json.dumps(src)
    last = max((e for e in rec["entries"] if e["target"] is None), key=lambda e: e["issued_for"])
    assert src["slots"][-1]["centre"] == last["p4_value"]
    assert src["slots"][-1]["hi"] == pytest.approx(last["p4_value"] * math.exp(last["half_r4c"]))
    block = nb.build(src, MORNING)
    assert block is not None and block["band"] == "R4c" and block["live_record"]["n"] == 1
    assert src["next_issue_at"] == f"{DAY:%Y-%m-%d}T10:30:00Z"
    # days before the promotion are never counted as shown live
    assert al.narrowing_source(rec, MORNING, "2099-01-01", tmp_path, [])["live_days"] == []
    # a demoted band is not shown at all
    monkeypatch.setattr(
        al, "band_status", lambda _d: {"demote": {"band_live": True}, "demote_any": True}
    )
    assert al.narrowing_source(rec, MORNING, since, tmp_path, []) is None


FLAG_ON = "narrowing_range: true,"


def _card_world(tmp_path: Path, monkeypatch) -> str:
    """A shadow record with two PM fixes' slots, and a forecast, written where the step reads them."""
    monkeypatch.setattr(sh, "REGISTERED_FROM", datetime(2000, 1, 1, tzinfo=UTC))
    prev = next(e for e in reversed(PMS) if e[0] < TARGET[0])
    rec = sh.load_record(tmp_path / "absent.json")
    for day in (prev[2], DAY):
        for spec in sh.ISSUES["PM"][:3]:
            t = datetime.fromtimestamp(sh._slot_time(day, spec), UTC) + timedelta(minutes=5)
            rec = sh.update(rec, [e for e in EVENTS if e[0] <= t], G, GVZ, t)
    (tmp_path / sh.SHADOW_PATH.name).write_text(json.dumps(rec), "utf-8")
    since = prev[2].strftime("%Y-%m-%d")
    monkeypatch.setattr(al, "replaced_half_by_target", lambda _f: {since: 0.05})
    text = json.dumps({"current_22k": 13000, "next_fix": {"pred": 1.5}}, indent=2) + "\n"
    (tmp_path / "forecast.json").write_text(text, "utf-8")
    return since


def test_the_card_step_does_nothing_while_no_band_is_promoted(monkeypatch, tmp_path) -> None:
    def boom(*_a, **_k):
        raise AssertionError("read")

    monkeypatch.setattr(sh, "load_record", boom)
    assert al.PROMOTED_BAND is None and al.PROMOTED_BAND_ON is None
    assert al.publish_card(tmp_path, MORNING, FLAG_ON) is False  # no file exists: none was opened
    # a band without its first day is not live either
    monkeypatch.setattr(al, "PROMOTED_BAND", "R4c")
    assert al.publish_card(tmp_path, MORNING, FLAG_ON) is False
    assert list(tmp_path.iterdir()) == []


def test_the_card_step_publishes_ranges_only_and_takes_them_out_again(
    monkeypatch, tmp_path
) -> None:
    since = _card_world(tmp_path, monkeypatch)
    before = json.loads((tmp_path / "forecast.json").read_text("utf-8"))
    monkeypatch.setattr(al, "PROMOTED_BAND", "R4c")
    monkeypatch.setattr(al, "PROMOTED_BAND_ON", since)
    assert al.publish_card(tmp_path, MORNING, "narrowing_range: false,") is False
    assert json.loads((tmp_path / "forecast.json").read_text("utf-8")) == before
    assert al.publish_card(tmp_path, MORNING, FLAG_ON) is True
    after = json.loads((tmp_path / "forecast.json").read_text("utf-8"))
    block = after.pop("narrowing")
    assert after == before  # nothing else in the forecast moved
    assert nb.is_valid(block, MORNING) and len(block["slots"]) == 3
    assert block["live_record"]["n"] == 1 and "centre" not in json.dumps(block)
    # no file with raw rates is left behind
    assert not (tmp_path / nb.SOURCE_NAME).exists()
    # an unreadable record, or a demoted band: the block already there is removed
    good = (tmp_path / sh.SHADOW_PATH.name).read_text("utf-8")
    (tmp_path / sh.SHADOW_PATH.name).write_text("{}", "utf-8")
    assert al.publish_card(tmp_path, MORNING, FLAG_ON) is False
    assert json.loads((tmp_path / "forecast.json").read_text("utf-8")) == before
    (tmp_path / sh.SHADOW_PATH.name).write_text(good, "utf-8")
    assert al.publish_card(tmp_path, MORNING, FLAG_ON) is True
    monkeypatch.setattr(al, "evaluate_card", lambda *_a: False)
    assert al.publish_card(tmp_path, MORNING, FLAG_ON) is False
    assert json.loads((tmp_path / "forecast.json").read_text("utf-8")) == before


def test_the_card_step_runs_right_after_the_shadow_writer_and_cannot_stop_the_run() -> None:
    wf = yaml.safe_load((ROOT / ".github/workflows/check-price.yml").read_text("utf-8"))
    steps = wf["jobs"]["check"]["steps"]
    runs = [str(s.get("run", "")).strip() for s in steps]
    i = runs.index("python -m ml.adr082_live")
    assert runs[i - 1] == "python -m ml.shadow_082"
    assert steps[i]["continue-on-error"] is True
    assert i < next(n for n, s in enumerate(steps) if s.get("name") == "Commit updated data files")


def _fold(band: str | None, pm1: float = 101.0) -> dict:
    return {
        "pred": 100.0,
        "pm1": pm1,
        "half_width": 2.0,
        "replaced_half_width": 4.0,
        "band": band,
    }


def test_only_days_that_showed_the_band_promoted_now_are_scored(monkeypatch) -> None:
    folds = [_fold("E3c"), _fold(None), _fold("R4c")]
    assert al.band_days(folds) == []  # nothing promoted
    monkeypatch.setattr(al, "PROMOTED_BAND", "E3c")
    (day,) = al.band_days(folds)
    assert day == pytest.approx({"err": 0.01, "half": 0.02, "replaced_half": 0.04})


def _day(hit: bool, half: float = 0.01) -> dict:
    return {"err": 0.0 if hit else -0.05, "half": half, "replaced_half": 0.01}


# Records where the 30-day check is over a limit and the live monitor is not.
OVER_30D = {
    "covers too much": [_day(True)] * 30,
    "covers too little lately": [_day(True)] * 60 + [_day(i >= 13) for i in range(30)],
    "too wide lately": [_day(True)] * 60 + [_day(True, 0.013)] * 30,
}


@pytest.mark.parametrize("days", OVER_30D.values(), ids=OVER_30D)
def test_the_30_day_check_never_demotes_and_its_alert_reaches_the_daily_summary(
    days, tmp_path
) -> None:
    from scripts import gg_digest as gd

    (tmp_path / "data").mkdir()
    s = al.band_status(days)
    assert s["band_30d"]["breach"] is True and s["band_live"]["breach"] is False
    assert s["demote"] == {"band_live": False} and s["demote_any"] is False
    # the card, and a window's headline band: both stay on, day after day
    for later in (0, 1, 40):
        now = MORNING + timedelta(days=later)
        assert al.evaluate_card(tmp_path / "data", days, now) is True
    state = json.loads(
        (tmp_path / "data/model_demotion_state__adr082_band_card.json").read_text("utf-8")
    )
    assert state["demoted"] is False and state["history"] == []
    alert = state["alert_30d"]
    assert alert["since"] == MORNING.isoformat()  # when it began, not the latest look
    (line,) = gd.band_alert_lines(tmp_path, now)
    assert f"on {alert['held']} of the last 30 days, against about 24 expected" in line
    assert ("wider" in line) == alert["too_wide"] == (days is OVER_30D["too wide lately"])
    assert line in gd.daily(tmp_path, now).splitlines()  # the note GG gets
    # a range that is no longer shown is no longer checked: the old alert stops by itself
    assert gd.band_alert_lines(tmp_path, now + timedelta(hours=25)) == []
    # back within the limits: the alert clears by itself
    ok = [_day(i % 5 != 0) for i in range(30)]
    assert al.evaluate_card(tmp_path / "data", ok, MORNING) is True
    assert gd.band_alert_lines(tmp_path, MORNING) == []


def test_the_headline_band_is_not_demoted_by_the_30_day_check_either(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(al, "PROMOTED_BAND", "E3c")
    folds = [
        {**_fold("E3c", 100.0), "d0": f"2026-01-{i + 1:02d}", "pm0": 99.0, "p_up": 1.0,
         "ret": math.log(100.0 / 99.0), "retro": False}
        for i in range(30)
    ]  # fmt: skip
    assert al.band_breach(folds)["breach"] is True  # 30 of 30 inside: above 0.95
    st = al.evaluate(tmp_path, "after_us_close", folds, MORNING)
    assert st["checked"] is True and st["band_demoted"] is False
    state = json.loads(
        (tmp_path / "model_demotion_state__adr082_band_after_us_close.json").read_text("utf-8")
    )
    assert state["demoted"] is False and state["alert_30d"]["held"] == 30
    # once P4 is off in this window its band is not shown there, so the alert goes too
    p4 = tmp_path / "model_demotion_state__adr082_p4_after_us_close.json"
    off = {**json.loads(p4.read_text("utf-8")), "demoted": True}
    p4.write_text(json.dumps(off), "utf-8")
    assert al.evaluate(tmp_path, "after_us_close", folds, MORNING)["demoted"] is True
    state = json.loads(
        (tmp_path / "model_demotion_state__adr082_band_after_us_close.json").read_text("utf-8")
    )
    assert state["demoted"] is False and state["alert_30d"] is None


def test_the_live_monitor_alone_demotes_and_a_demoted_band_raises_no_alert(tmp_path) -> None:
    from scripts import gg_digest as gd

    (tmp_path / "data").mkdir()
    days = [_day(i % 2 == 0) for i in range(40)]
    s = al.band_status(days)
    assert s["demote"] == {"band_live": True} and s["band_30d"]["breach"] is True
    assert al.evaluate_card(tmp_path / "data", days, MORNING) is False
    assert gd.band_alert_lines(tmp_path, MORNING) == []  # already gone: nothing to warn about


def test_the_alert_only_decision_is_frozen_in_the_adr() -> None:
    adr = (ROOT / "docs/adr/082-forward-shadow-of-p4-and-premium-aware-bands.md").read_text("utf-8")
    assert (
        al.band_30d_sha256() == "a6efa4f25eafb0b2c45b4fc31518c1bd8f7c25541d2bfdd5f1d9a77e86b128f9"
    )
    assert al.band_30d_sha256() in adr
    assert al.BAND_30D_RULE["demotes"] == [] and al.BAND_30D_RULE["action"] == "alert"
    assert al.band_30d_sha256({**al.BAND_30D_RULE, "action": "demote"}) != al.band_30d_sha256()


def test_the_30_day_rule_reads_the_last_30_days_only() -> None:
    # 29 inside + 1 outside in the last 30 = 0.967; the miss before them must not count
    old = {"err": 0.05, "half": 0.01, "replaced_half": 0.01}
    hit = {**old, "err": 0.0}
    assert al.window_breach([old, old, *[hit] * 29])["coverage"] == pytest.approx(29 / 30)


def _shadow_entry(day: str, issued: str, value: float, **over) -> dict:
    return {
        "kind": "PM",
        "void": False,
        "target": 1010.0,
        "target_date": day,
        "target_fix_at": f"{day}T11:30:00Z",
        "issued_for": f"{day}T{issued}:00Z",
        "p4_value": value,
        "half_e3c": 0.02,
        "half_r4c": 0.01,
        **over,
    }


def test_the_card_scores_the_last_number_shown_before_each_fix(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(al, "PROMOTED_BAND", "E3c")
    seen: list = []
    monkeypatch.setattr(al, "evaluate_card", lambda _d, days, _n: seen.append(days) or True)
    monkeypatch.setattr(al, "replaced_half_by_target", lambda _f: {"2026-12-01": 0.03})
    rec = {
        "entries": [
            _shadow_entry("2026-12-01", "10:30", 1000.0),
            _shadow_entry("2026-12-01", "06:30", 900.0),
            _shadow_entry("2026-12-01", "10:45", 800.0, void=True),
            _shadow_entry("2026-12-01", "10:50", 700.0, kind="AM"),
            _shadow_entry("2026-11-30", "10:30", 600.0),  # before the promotion
        ]
    }
    assert al.narrowing_source(rec, MORNING, "2026-12-01", tmp_path, []) is not None
    ((day,),) = seen
    want = {"err": math.log(1010 / 1000), "half": 0.02, "replaced_half": 0.03}
    assert day == pytest.approx(want, abs=1e-12)


def test_the_card_is_hidden_when_its_record_cannot_be_checked(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(al, "PROMOTED_BAND", "E3c")
    good = _shadow_entry("2026-12-01", "10:30", 1000.0)
    # no P3 record: the width could not be checked, so nothing is shown
    assert al.narrowing_source({"entries": [good]}, MORNING, "2026-12-01", tmp_path, []) is None
    monkeypatch.setattr(al, "replaced_half_by_target", lambda _f: {"2026-12-01": 0.03})
    assert al.narrowing_source({"entries": [good]}, MORNING, "2026-12-01", tmp_path, []) is not None
    for bad in ({"p4_value": 0.0}, {"half_e3c": None}):
        rec = {"entries": [{**good, **bad}]}
        assert al.narrowing_source(rec, MORNING, "2026-12-01", tmp_path, []) is None


def test_the_card_and_the_headline_have_separate_states(tmp_path) -> None:
    assert al.evaluate_card(tmp_path, _narrow_days(9), MORNING) is False
    assert [p.name for p in tmp_path.iterdir()] == ["model_demotion_state__adr082_band_card.json"]


def test_a_p3_fold_without_a_target_day_has_no_replaced_width() -> None:
    rows = [
        {"d0": f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}", "d1": None, "pm0": 1000.0,
         "pm1": 1001.0 + i % 7, "ret": 0.0, "vol": 0.01, "retro": False}
        for i in range(80)
    ]  # fmt: skip
    assert al.replaced_half_by_target(rows) == {}
