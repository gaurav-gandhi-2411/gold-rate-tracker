"""ADR 091: from 2027-01-04 the live record scores the first forecast visitors saw. Synthetic prices only."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from ml import live_accuracy, live_monitor, nextfix, promotion
from ml import published_record as pr

V = nextfix.MODEL_VERSION


def _at(s: str) -> datetime:
    return datetime.fromisoformat(s).replace(tzinfo=UTC)


def _fc(day: str, pred: float, half: float = 50.0, **kw) -> dict:
    base = {"active": True, "mode": "after_us_close", "model_version": V, "base_date": day}
    return {**base, "base": 13000.0, "pred": pred, "half_width": half, "p_up": 0.6, **kw}


def _fold(day: str, ret: float, pm1: float, retro: bool = False) -> dict:
    y = math.log(pm1 / 13000.0)
    f = {"d0": day, "d1": day, "pm0": 13000.0, "pm1": pm1, "y": y, "ret": ret, "p_up": 0.4}
    return {**f, "vol": 0.01, "retro": retro}


def test_the_window_opens_when_the_model_says_so_and_the_start_is_the_stated_date() -> None:
    assert pr.WINDOW_OPENS == nextfix.US_CLOSE_UTC
    assert pr.PUBLISHED_FROM == "2027-01-04"


@pytest.mark.parametrize(
    ("now", "want"),
    [
        ("2027-01-02T03:00", "2027-01-04"),
        ("2027-01-04T22:14", "2027-01-04"),
        ("2027-01-04T22:15", "2027-01-05"),  # merged late: that evening may have been shown already
        ("2027-01-20T09:00", "2027-01-20"),
    ],
)
def test_the_first_day_is_fixed_once_and_never_covers_an_evening_already_begun(now, want) -> None:
    pub = pr.start({"from": None, "entries": []}, _at(now))
    assert pub["from"] == want
    assert pr.start(pub, _at("2027-03-01T00:00")) == pub


def test_only_the_first_forecast_of_an_evening_is_kept() -> None:
    pub: dict = {"from": "2027-01-04", "entries": []}
    pub = pr.record(pub, _fc("2027-01-04", 13100.0), V, _at("2027-01-04T22:40"))
    again = pr.record(pub, _fc("2027-01-04", 12900.0), V, _at("2027-01-05T02:00"))
    assert again == pub and [e["pred"] for e in pub["entries"]] == [13100.0]


@pytest.mark.parametrize(
    "fc",
    [
        _fc("2027-01-01", 13100.0),  # before the start
        _fc("2027-01-04", 13100.0, mode="after_afternoon_rate"),
        _fc("2027-01-04", 13100.0, model_version="hold_latest_fix_pm_to_am"),
        _fc("2027-01-04", 13100.0, active=False),
        _fc("2027-01-04", 13100.0, p4={"live": True}),  # P4 was shown, not P3
    ],
)
def test_what_visitors_did_not_see_from_p3_is_not_recorded(fc) -> None:
    pub = {"from": "2027-01-04", "entries": []}
    assert pr.record(pub, fc, V, _at("2027-01-04T22:40")) == pub


def test_the_live_series_changes_only_days_from_the_start() -> None:
    folds = [_fold("2027-01-01", 0.01, 13000.0), _fold("2027-01-04", 0.01, 13120.0)]
    folds.append(_fold("2027-01-05", 0.01, 13000.0))
    entry = {"d0": "2027-01-04", "base": 13000.0, "pred": 13100.0, "half_width": 15.0, "p_up": 0.6}
    seen = pr.live_series(folds, {"from": "2027-01-04", "entries": [entry]})
    assert seen[0] is folds[0]
    assert live_monitor.loss_diff(seen[1]) == pytest.approx(20.0 - 120.0)  # the shown forecast
    assert seen[1]["p_up"] == 0.6 and seen[1]["pm1"] == 13120.0 and seen[1]["retro"] is False
    assert seen[2] == {**folds[2], "retro": True}  # not shown = not live
    assert folds[1]["ret"] == 0.01  # the re-computed record itself is untouched
    assert [f["d0"] for f in live_monitor.live_days(seen)] == ["2027-01-01", "2027-01-04"]
    assert pr.missing(folds, {"from": "2027-01-04", "entries": [entry]}) == ["2027-01-05"]


def test_the_range_is_judged_on_the_one_that_was_shown() -> None:
    days = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2026-10-07", periods=45)]
    rng = np.random.default_rng(42)
    folds = [_fold(d, 0.0, 13000.0 + float(rng.normal(0, 60))) for d in days]
    last = folds[-1]
    for half, want in ((1e-6, False), (1e6, True)):
        e = {"d0": last["d0"], "base": 13000.0, "pred": 13000.5, "half_width": half, "p_up": 0.6}
        seen = pr.live_series(folds, {"from": last["d0"], "entries": [e]})
        plain = live_monitor.live_range_hits(folds)
        assert live_monitor.live_range_hits(seen) == [*plain[:-1], want]
        ev = nextfix.evaluate(folds)["range_hits"]
        assert pr.window_hits(seen, ev) == [*ev[:-1], want]
        assert pr.window_hits(folds, ev) == ev
    assert pr.window_hits(folds, None) is None


@pytest.mark.parametrize(
    "bad",
    [{"from": "x", "entries": []}, {"entries": []}, {"from": "2027-01-04", "entries": [{"d0": 1}]}],
)
def test_a_malformed_record_raises(tmp_path: Path, bad) -> None:
    p = tmp_path / "r.json"
    p.write_text(json.dumps({"folds": [], "published": bad}), encoding="utf-8")
    with pytest.raises((KeyError, TypeError, ValueError)):
        pr.load(p)


def test_other_writers_of_the_file_keep_the_published_block(tmp_path: Path) -> None:
    p = tmp_path / "r.json"
    pub = {"from": "2027-01-04", "entries": []}
    nextfix.save_oos([_fold("2027-01-04", 0.0, 13000.0)], p, V, pub)
    nextfix.save_oos([_fold("2027-01-04", 0.0, 13000.0)], p, V)
    assert pr.load(p) == pub


def test_the_past_days_chart_scores_what_was_shown() -> None:
    days = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2026-10-07", periods=45)]
    folds = [_fold(d, 0.002, 13000.0 + (i % 7) * 20) for i, d in enumerate(days)]
    e = {"d0": days[-1], "base": 13000.0, "pred": 13500.0, "half_width": 1.0, "p_up": 0.6}
    seen = pr.live_series(folds, {"from": days[-1], "entries": [e]})
    a = nextfix.past_error_series(folds, 1.0)
    b = nextfix.past_error_series(folds, 1.0, seen=seen)
    assert a and b and a["rows"][:-1] == b["rows"][:-1]
    assert b["rows"][-1]["err"] == pytest.approx(13500.0 - folds[-1]["pm1"], abs=0.1)
    assert b["rows"][-1]["in_range"] is False


# -- the whole run -----------------------------------------------------------------------------------------


@pytest.fixture
def world(monkeypatch, tmp_path):
    rng = np.random.default_rng(3)
    days = pd.bdate_range("2026-08-03", periods=125)
    close = 125000 * np.exp(np.cumsum(rng.normal(0, 0.01, len(days))))
    pm = 13000 * np.sqrt(close / close[0])
    pm[1:] = 13000 * np.sqrt(np.sqrt(close[:-1] * close[1:]) / close[0])
    full = pd.DataFrame({"date": days, "pm": pm, "am": np.nan})
    glob = pd.Series(close, index=days)
    glob = glob.reindex(pd.date_range(days.min(), days.max(), freq="D")).ffill()
    monkeypatch.setattr(nextfix, "MIN_TRAIN", 40)
    monkeypatch.setattr(nextfix, "predict", nextfix.predict_p3)
    monkeypatch.setattr(nextfix, "unpublished_days", lambda path=None: set())
    monkeypatch.setattr(live_accuracy, "flag_on", lambda path=None: True)
    (tmp_path / nextfix.IBJA_PATH.name).write_bytes(b"x")

    def run(now: str, bump: float = 1.0) -> dict:
        upto = pd.Timestamp(now[:10])
        g = glob[glob.index <= upto].copy()
        g.iloc[-1] *= (
            bump  # the gold price on the page that evening, before the settlement replaces it
        )
        seen = full[full["date"] <= upto].reset_index(drop=True)
        monkeypatch.setattr(nextfix, "load_ibja_full", lambda path=None: seen)
        monkeypatch.setattr(nextfix, "global_series", lambda *a, **k: g)
        return nextfix.run(now=_at(now), data_dir=tmp_path)

    return run, tmp_path / nextfix.P3_OOS_PATH.name


def test_the_run_records_the_first_forecast_and_the_monitors_read_it(world) -> None:
    run, path = world
    run("2027-01-01T23:00")
    assert pr.load(path) == {"from": "2027-01-04", "entries": []}
    first = run("2027-01-04T22:40", bump=1.02)
    later = run("2027-01-04T23:50")
    assert first["forecast"]["pred"] != later["forecast"]["pred"]
    got = pr.load(path)["entries"]
    assert [(e["d0"], e["pred"]) for e in got] == [("2027-01-04", first["forecast"]["pred"])]
    out = run("2027-01-05T23:00")
    fold = next(f for f in nextfix.load_oos(path) if f["d0"] == "2027-01-04")
    shown_miss = abs(fold["pm1"] - first["forecast"]["pred"])
    redone = abs(fold["pm1"] - fold["pm0"] * math.exp(fold["ret"]))
    assert abs(shown_miss - redone) > 1
    live = live_monitor.live_days(nextfix.load_oos(path))
    hold = [abs(f["pm1"] - f["pm0"]) for f in live]
    misses = [abs(f["pm1"] - f["pm0"] * math.exp(f["ret"])) for f in live[:-1]] + [shown_miss]
    err = out["demotion"]["live_monitor"]["error"]
    assert err["n_live"] == len(live) and out["demotion"]["checked"] is True
    assert err["mae_model"] == pytest.approx(np.mean(misses), abs=0.02)
    assert err["mae_hold"] == pytest.approx(np.mean(hold), abs=0.02)
    acc = out["accuracy"]
    assert acc["windows"]["after_us_close"]["miss"] == round(np.mean(misses))
    assert acc["recomputed_series"]["miss"] == round(np.mean([*misses[:-1], redone]))


def test_the_forecast_and_the_other_rules_do_not_read_the_published_series(world) -> None:
    run, path = world
    run("2027-01-01T23:00")
    run("2027-01-04T22:40", bump=1.02)
    a = run("2027-01-05T23:00")
    data = json.loads(path.read_text())
    recomputed = data["folds"]
    for e in data["published"]["entries"]:
        e["pred"] *= 1.1
    path.write_text(json.dumps(data))
    b = run("2027-01-05T23:00")
    assert a["forecast"] == b["forecast"] and a["eval"]["mae_model"] == b["eval"]["mae_model"]
    assert json.loads(path.read_text())["folds"] == recomputed
    assert a["champion"] == b["champion"]
    assert promotion.forward_days(recomputed, "2027-01-04").keys() == {"2027-01-04"}


def test_an_unreadable_published_record_holds_and_writes_no_sticky_state(world) -> None:
    run, path = world
    run("2027-01-01T23:00")
    data = json.loads(path.read_text())
    data["published"] = {"from": "2027-01-04", "entries": [{"d0": "2027-01-04", "pred": "x"}]}
    path.write_text(json.dumps(data))
    out = run("2027-01-05T23:00")
    assert out["demotion"]["demoted"] is True and out["demotion"]["checked"] is False
    assert out["forecast"].get("mode") != "after_us_close" and out["accuracy"] is None
    assert json.loads(path.read_text())["published"] == data["published"]  # the evidence is kept
