"""ml.hourly_live (ADR 083): the hourly beta 0.5 model live in the two hold windows.

Covers: the forecast equals the ADR 077 predictor on every past origin (replay); the after-US-close
forecast is untouched; every failure path holds; the live record, its per-window demotion and the
public block."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from ml import hourly_live as hl
from ml import nextfix
from ml import nextfix_intraday as nfi
from ml import runtime_leak_guard as rlg

pytestmark = pytest.mark.usefixtures("own_side_files")


def _bars(start: str, hours: int, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.date_range(start, periods=hours, freq="h", tz=UTC)  # bar START times
    gold = 4200 * np.exp(np.cumsum(rng.normal(0, 0.002, hours)))
    return pd.DataFrame({"gold_usd": gold, "usd_inr": 96.0}, index=idx)


def _ibja_following(bars: pd.DataFrame, days: pd.DatetimeIndex, k: float = 0.0323) -> pd.DataFrame:
    end = bars.index + pd.Timedelta(hours=1)
    gv = pd.Series((bars["gold_usd"] * bars["usd_inr"]).to_numpy(), index=end)
    rows = []
    for d in days:
        vals = {}
        for kind, hm in (("am", nextfix.IBJA_AM_PUBLISH_UTC), ("pm", nextfix.IBJA_PM_PUBLISH_UTC)):
            t = pd.Timestamp(datetime(d.year, d.month, d.day, hm[0], hm[1], tzinfo=UTC))
            pos = gv.index.searchsorted(t, side="right") - 1
            vals[f"{kind}_916"] = float(gv.iloc[pos]) * k * 10 if pos >= 0 else np.nan
        rows.append({"date": d, **vals})
    return pd.DataFrame(rows)


@pytest.fixture
def world(tmp_path: Path):
    bars = _bars("2026-08-01", 24 * 33)
    bars.to_parquet(tmp_path / "macro_intraday.parquet")
    _ibja_following(bars, pd.bdate_range("2026-08-03", periods=30)).to_parquet(
        tmp_path / "ibja_rates.parquet"
    )
    full = nextfix.load_ibja_full(tmp_path / "ibja_rates.parquet")
    events = nextfix.fix_events(full)
    g = nfi.load_bars(tmp_path)
    return tmp_path, full, events, g


WINDOWS = {
    "am_to_pm": {"ready": True, "conformal_q": 1.2, "vol_now": 0.004, "n": 40},
    "pm_to_am": {"ready": True, "conformal_q": 1.1, "vol_now": 0.005, "n": 40},
}


def _known_at(full, now):
    """The fix table as it stood at ``now``: a fix not yet published is not there (live has no future)."""
    f = full[full["date"] <= pd.Timestamp(now.date())].copy()
    for col, hm in (("am", nextfix.IBJA_AM_PUBLISH_UTC), ("pm", nextfix.IBJA_PM_PUBLISH_UTC)):
        late = [nextfix._at(pd.Timestamp(d), hm) > now for d in f["date"]]
        f.loc[late, col] = np.nan
    return f


def _hold(full, now):
    return nextfix.forecast(
        _known_at(full, now), pd.Series(dtype=float), [], now, WINDOWS, lg=rlg.LeakCheck()
    )


def _ctx(data_dir, full, g, now, demoted=False, checked=True):
    events = nextfix.fix_events(_known_at(full, now))
    win = {w: {"demoted": demoted, "checked": checked} for w in hl.WINDOWS}
    return {"failed": False, "events": events, "g": g, "entries": [], "windows": win}


def _origins(events, g, window):
    """Every hourly instant in the window, as the shadow would have sampled it."""
    t = g.index.min().to_pydatetime() + timedelta(hours=1)
    end = g.index.max().to_pydatetime()
    out = []
    while t <= end:
        fc = nfi.forecast_at(events, g, t.replace(minute=15))
        if fc is not None and fc["window"] == window:
            out.append(t.replace(minute=15))
        t += timedelta(hours=1)
    return out


@pytest.mark.parametrize("window", ["after_morning_rate", "after_afternoon_rate"])
def test_replay_matches_the_adr077_predictor_on_every_past_origin(world, window):
    _, full, events, g = world
    origins = _origins(events, g, window)
    assert len(origins) > 50
    checked = 0
    for now in origins:
        held = _hold(full, now)
        if (
            "mode" not in held
        ):  # the very first day: no PM fix exists yet (no_ibja), nothing to hold
            continue
        checked += 1
        assert held["mode"] == window
        out = hl.apply(held, _ctx(None, full, g, now), window, now, rlg.LeakCheck())
        shadow = nfi.forecast_at(events, g, now)
        assert out["hourly"]["live"] is True
        assert out["pred"] == shadow["pred"]["beta_0.5"]  # exact, not approximate
        assert out["model_version"] == hl.WINDOWS[window]["version"]
        assert out["half_width"] == held["half_width"]  # the band is the hold band, unchanged
        assert out["p_up"] is None and out["base"] == held["base"]
        # the stated formula, independently: last fix x (G now / G at the fix) ** 0.5
        want = held["base"] * math.exp(0.5 * math.log(shadow["g_now"] / shadow["g_fix"]))
        assert out["pred"] == pytest.approx(want, abs=0.011)
    assert checked >= len(origins) - 6 and checked > 40


def test_after_us_close_is_returned_untouched(world):
    _, full, events, g = world
    origins = _origins(events, g, "after_us_close")
    assert origins
    for now in origins[:20]:
        held = _hold(full, now)
        before = json.dumps(held, sort_keys=True, default=str)
        out = hl.apply(held, _ctx(None, full, g, now), held.get("mode"), now, rlg.LeakCheck())
        assert json.dumps(out, sort_keys=True, default=str) == before
        assert hl.public_block(_ctx(None, full, g, now), held.get("mode"), now) is None


def test_demoted_window_holds_exactly_as_before(world):
    _, full, events, g = world
    now = _origins(events, g, "after_morning_rate")[5]
    held = _hold(full, now)
    out = hl.apply(held, _ctx(None, full, g, now, demoted=True), held["mode"], now, rlg.LeakCheck())
    assert out["pred"] == held["pred"] and out["model_version"] == held["model_version"]
    assert out["hourly"] == {"live": False, "reason": "demoted"}


def test_unchecked_monitor_and_failed_prepare_hold(world):
    _, full, events, g = world
    now = _origins(events, g, "after_afternoon_rate")[3]
    held = _hold(full, now)
    out = hl.apply(
        held, _ctx(None, full, g, now, checked=False), held["mode"], now, rlg.LeakCheck()
    )
    assert out["pred"] == held["pred"] and out["hourly"]["live"] is False
    out = hl.apply(held, {"failed": True}, held["mode"], now, rlg.LeakCheck())
    assert out["pred"] == held["pred"] and out["hourly"]["reason"] == "monitor_failed"


def test_no_bars_holds(world):
    _, full, events, g = world
    now = _origins(events, g, "after_morning_rate")[5]
    held = _hold(full, now)
    ctx = _ctx(None, full, pd.Series(dtype=float), now)
    out = hl.apply(held, ctx, held["mode"], now, rlg.LeakCheck())
    assert out["pred"] == held["pred"] and out["hourly"]["reason"] == "no_hourly_input"


def test_stale_bars_beyond_the_gap_limit_hold(world):
    _, full, events, g = world
    now = _origins(events, g, "after_morning_rate")[5]
    held = _hold(full, now)
    old = g[g.index <= pd.Timestamp(now) - pd.Timedelta(hours=8)]
    out = hl.apply(held, _ctx(None, full, old, now), held["mode"], now, rlg.LeakCheck())
    assert out["pred"] == held["pred"] and out["hourly"]["live"] is False


def test_disagreeing_base_fix_holds(world):
    _, full, events, g = world
    now = _origins(events, g, "after_morning_rate")[5]
    held = _hold(full, now)
    bad = {**held, "base": held["base"] + 50.0}
    out = hl.apply(bad, _ctx(None, full, g, now), held["mode"], now, rlg.LeakCheck())
    assert out["pred"] == bad["pred"] and out["hourly"]["live"] is False


def test_leak_guard_denies_a_bar_that_had_not_ended(world, monkeypatch):
    _, full, events, g = world
    now = _origins(events, g, "after_morning_rate")[5]
    held = _hold(full, now)
    lg = rlg.LeakCheck()
    # negative control: the predictor claims a bar that ends AFTER the decision moment
    real = hl.pass_through

    def leaky(*a, **k):
        r = real(*a, **k)
        r["g_now_bar_end"] = hl._iso(now + timedelta(hours=1))
        return r

    monkeypatch.setattr(hl, "pass_through", leaky)
    out = hl.apply(held, _ctx(None, full, g, now), held["mode"], now, lg)
    assert out["pred"] == held["pred"]
    assert out["hourly"] == {"live": False, "reason": "leak_guard"}
    assert out["reason"] == "leak_guard" and lg.violations


def test_an_already_held_forecast_is_not_replaced(world):
    _, full, events, g = world
    now = _origins(events, g, "after_morning_rate")[5]
    held = {**_hold(full, now), "reason": "leak_guard"}
    out = hl.apply(held, _ctx(None, full, g, now), held["mode"], now, rlg.LeakCheck())
    assert out is held


# -- the record and the per-window demotion ------------------------------------------------------


def _entry(i, window="after_morning_rate", x=0.004, err=0.0, hw=60.0):
    base = 7000.0 + i
    pred = base * math.exp(0.5 * x)
    d = datetime(2026, 9, 1, tzinfo=UTC) + timedelta(days=i)
    return {
        "logged_at": hl._iso(d + timedelta(hours=7)),
        "window": window,
        "base_at": hl._iso(d + timedelta(hours=6, minutes=30)),
        "base_date": d.strftime("%Y-%m-%d"),
        "base": base,
        "target_kind": "pm",
        "x_since_fix": x,
        "pred": pred,
        "half_width": hw,
        "target": base * math.exp(x) + err,  # the full move happened, plus ``err``
        "target_date": d.strftime("%Y-%m-%d"),
    }


NOW = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)


def test_folds_use_the_latest_decision_per_fix_and_skip_unresolved():
    a, b = _entry(0), _entry(0)
    b["logged_at"] = hl._iso(hl._parse(a["logged_at"]) + timedelta(hours=1))
    b["x_since_fix"] = 0.01
    open_ = {**_entry(1), "target": None}
    other = _entry(2, window="after_afternoon_rate")
    folds = hl.build_folds([a, b, open_, other], "after_morning_rate")
    assert len(folds) == 1 and folds[0]["ret"] == pytest.approx(0.005)
    assert folds[0]["retro"] is False and folds[0]["d0"] == "2026-09-01"


def test_malformed_entries_are_not_a_record():
    bad = {**_entry(0), "base": "x"}
    assert hl.build_folds([bad, {**_entry(1), "base": -1.0}], "after_morning_rate") == []


def test_a_good_record_does_not_demote_and_writes_its_own_state(tmp_path):
    folds = hl.build_folds(
        [_entry(i, x=0.004 * (1 if i % 2 else -1)) for i in range(25)], "after_morning_rate"
    )
    st = hl.evaluate(tmp_path, "after_morning_rate", folds, NOW)
    assert st["checked"] is True and st["demoted"] is False and st["n_live"] == 25
    assert (tmp_path / "model_demotion_state__hourly_pass_through_am_to_pm.json").exists()
    assert not (tmp_path / "model_demotion_state__hourly_pass_through_pm_to_am.json").exists()


def test_a_losing_record_demotes_only_its_own_window_and_stays_demoted(tmp_path):
    # the model moves the forecast the wrong way every day: worse than hold
    bad = [_entry(i, x=0.01, err=-0.01 * (7000.0 + i) * 2) for i in range(40)]
    folds = hl.build_folds(bad, "after_morning_rate")
    st = hl.evaluate(tmp_path, "after_morning_rate", folds, NOW)
    assert st["demoted"] is True and st["checked"] is True and st["newly_demoted"] is True
    # sticky: a later good record does not bring it back
    good = hl.build_folds([_entry(i) for i in range(60)], "after_morning_rate")
    st2 = hl.evaluate(tmp_path, "after_morning_rate", good, NOW + timedelta(days=1))
    assert st2["demoted"] is True and st2["newly_demoted"] is False
    other = hl.evaluate(tmp_path, "after_afternoon_rate", [], NOW)
    assert other["demoted"] is False  # the afternoon window has its own state


def test_an_unreadable_state_file_fails_closed_and_is_not_overwritten(tmp_path):
    p = tmp_path / "model_demotion_state__hourly_pass_through_pm_to_am.json"
    p.write_text("{not json", encoding="utf-8")
    st = hl.evaluate(tmp_path, "after_afternoon_rate", [], NOW)
    assert st["demoted"] is True
    assert p.read_text(encoding="utf-8") == "{not json"


def test_a_monitor_exception_holds_and_writes_nothing(tmp_path, monkeypatch):
    from ml import live_monitor

    def boom(*_a, **_k):
        raise RuntimeError("monitor down")

    monkeypatch.setattr(live_monitor, "error_status", boom)
    st = hl.evaluate(tmp_path, "after_morning_rate", [], NOW)
    assert st["demoted"] is True and st["checked"] is False
    assert not list(tmp_path.glob("model_demotion_state__*"))


def test_record_roundtrip_resolves_targets_and_never_resolves_a_late_log(world):
    tmp, full, events, g = world
    now = _origins(events, g, "after_morning_rate")[5]
    held = _hold(full, now)
    out = hl.apply(held, _ctx(None, full, g, now), held["mode"], now, rlg.LeakCheck())
    entries = hl.append_decision([], out, now)
    assert len(entries) == 1 and entries[0]["target"] is None
    assert hl.append_decision(entries, out, now) == entries  # once per instant
    ctx = {"failed": False, "entries": entries}
    hl.record_decision(tmp, ctx, out, now)
    loaded = hl.load_record(tmp)
    resolved = hl.resolve(loaded, events)
    assert resolved[0]["target"] is not None
    late = [
        {**loaded[0], "logged_at": hl._iso(hl._parse(resolved[0]["base_at"]) + timedelta(days=9))}
    ]
    assert hl.resolve(late, events)[0]["target"] is None  # logged after the answer was out


def test_a_hold_forecast_is_never_recorded(world):
    _, full, events, g = world
    now = _origins(events, g, "after_morning_rate")[5]
    held = _hold(full, now)
    assert hl.append_decision([], held, now) == []
    demoted = hl.apply(
        held, _ctx(None, full, g, now, demoted=True), held["mode"], now, rlg.LeakCheck()
    )
    assert hl.append_decision([], demoted, now) == []


def test_unreadable_record_raises_and_prepare_fails_closed(world):
    tmp, full, _events, g = world
    (tmp / hl.RECORD_FILE).write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError):
        hl.load_record(tmp)
    ctx = hl.prepare(tmp, full, g, NOW)
    assert ctx["failed"] is True
    assert (tmp / hl.RECORD_FILE).read_text(encoding="utf-8") == "[]"  # untouched


def test_public_block_has_counts_and_flags_but_no_prices(world):
    _, full, events, g = world
    now = _origins(events, g, "after_morning_rate")[5]
    ctx = _ctx(None, full, g, now)
    ctx["windows"]["after_morning_rate"].update(since=None, reasons=[], n_live=12)
    blk = hl.public_block(ctx, "after_morning_rate", now)
    assert blk["n_live"] == 12 and blk["demoted"] is False
    assert not {"base", "pred", "target"} & set(blk)
    assert hl.public_block({"failed": True}, "after_morning_rate", NOW)["live"] is False


def test_page_strings_exist_in_both_languages_and_carry_no_look_figure():
    src = (Path(__file__).resolve().parent.parent / "how-we-know-strings.js").read_text(
        encoding="utf-8"
    )
    for key in ("methNextFixHourlySub", "methNextFixHourlyNote"):
        assert src.count(f"    {key}:") == 2, key  # one English, one Hindi
    en = src.split("methNextFixHourlyNote:")[1].split("\n")[0]
    # no backtest or look number may be presented as a live record (GG 2026-12-14, item 1d)
    assert not any(ch.isdigit() for ch in en), en


# -- end to end through ml.nextfix.run ------------------------------------------------------------


def _run_world(tmp_path: Path, now: datetime, blank_pm_of_last: bool):
    ibja_days = pd.bdate_range("2026-01-05", periods=150)
    rng = np.random.default_rng(3)
    am = 13000 * np.exp(np.cumsum(rng.normal(0, 0.003, len(ibja_days))))
    raw = pd.DataFrame({"date": ibja_days, "am_916": am * 10.0, "pm_916": am * 10.0 * 1.001})
    raw = raw[raw["date"] <= pd.Timestamp(now.date())].reset_index(drop=True)
    if blank_pm_of_last:
        raw.loc[raw.index[-1], "pm_916"] = np.nan
    raw.to_parquet(tmp_path / "ibja_rates.parquet")
    _bars("2026-01-01", 24 * 215).to_parquet(tmp_path / "macro_intraday.parquet")
    return nextfix.run(now=now, macro=None, data_dir=tmp_path)


def test_run_publishes_the_pass_through_in_the_morning_window_and_records_it(tmp_path, monkeypatch):
    monkeypatch.setattr(nextfix, "MIN_TRAIN", 40)
    now = datetime(2026, 7, 27, 8, 15, tzinfo=UTC)  # a Monday, after the 06:30Z fix, before 11:30Z
    out = _run_world(tmp_path, now, blank_pm_of_last=True)
    fc = out["forecast"]
    if fc.get("active") is not True:  # the hold needs the window record; skip loudly if absent
        pytest.skip(f"hold window record not ready in this synthetic world: {fc}")
    assert fc["mode"] == "after_morning_rate"
    assert fc["model_version"] == "hourly_pass_through_am_to_pm"
    events = nextfix.fix_events(nextfix.load_ibja_full(tmp_path / "ibja_rates.parquet"))
    shadow = nfi.forecast_at(events, nfi.load_bars(tmp_path), now)
    assert fc["pred"] == shadow["pred"]["beta_0.5"] and fc["hourly"]["live"] is True
    assert (
        out["hourly_live"]["window"] == "after_morning_rate"
        and out["hourly_live"]["demoted"] is False
    )
    rec = hl.load_record(tmp_path)
    assert len(rec) == 1 and rec[0]["pred"] == fc["pred"] and rec[0]["target"] is None
    # its own state file exists for both windows; P3 files are not created by this module
    for v in hl.VERSIONS:
        assert (tmp_path / f"model_demotion_state__{v}.json").exists()
    # a window demoted by its own state holds exactly the old figure
    st = tmp_path / "model_demotion_state__hourly_pass_through_am_to_pm.json"
    s = json.loads(st.read_text())
    s.update(demoted=True, since="2026-07-20T00:00:00+00:00", reasons=[{"rule": "live_vs_hold"}])
    st.write_text(json.dumps(s))
    held = nextfix.run(now=now + timedelta(minutes=5), macro=None, data_dir=tmp_path)["forecast"]
    assert held["model_version"] == "hold_latest_fix_am_to_pm" and held["pred"] == held["base"]
    assert held["hourly"] == {"live": False, "reason": "demoted"}


def test_run_leaves_the_after_us_close_forecast_without_any_hourly_trace(tmp_path, monkeypatch):
    monkeypatch.setattr(nextfix, "MIN_TRAIN", 40)
    monkeypatch.setattr(nextfix, "MLP_MODELS", 1)
    monkeypatch.setattr(nextfix, "MLP_EPOCHS", 10)
    now = datetime(2026, 7, 27, 23, 0, tzinfo=UTC)
    out = _run_world(tmp_path, now, blank_pm_of_last=False)
    assert out["hourly_live"] is None
    assert "hourly" not in out["forecast"]
    assert not (tmp_path / hl.RECORD_FILE).exists()


def test_failed_prepare_after_the_us_close_leaves_the_forecast_byte_identical(world):
    _, full, events, g = world
    now = _origins(events, g, "after_us_close")[3]
    held = _hold(full, now)
    ctx = {"failed": True, "events": events}
    out = hl.apply(held, ctx, held.get("mode"), now, rlg.LeakCheck())
    assert json.dumps(out, sort_keys=True, default=str) == json.dumps(
        held, sort_keys=True, default=str
    )
    assert hl.public_block(ctx, held.get("mode"), now) is None


def test_apply_never_raises_and_a_stale_fix_holds(world, monkeypatch):
    _, full, events, g = world
    now = _origins(events, g, "after_morning_rate")[5]
    held = _hold(full, now)
    ctx = _ctx(None, full, g, now)
    real = hl.pass_through
    monkeypatch.setattr(hl, "pass_through", lambda *a, **k: 1 / 0)
    assert hl.apply(held, ctx, held["mode"], now, rlg.LeakCheck()) is held
    monkeypatch.setattr(
        hl, "pass_through", lambda *a, **k: {**real(*a, **k), "hours_since_fix": 13.0}
    )
    out = hl.apply(held, ctx, held["mode"], now, rlg.LeakCheck())
    assert out["hourly"] == {"live": False, "reason": "stale_fix"} and out["pred"] == held["pred"]


def test_an_entry_missing_keys_is_ignored_not_fatal(world):
    tmp, full, _events, g = world
    good = _entry(0)
    broken = {k: v for k, v in _entry(1).items() if k not in ("base_at", "x_since_fix", "pred")}
    hl.save_record(tmp, [good, broken])
    ctx = hl.prepare(tmp, full, g, NOW)
    assert ctx["failed"] is False
    assert len(hl.build_folds([good, broken], "after_morning_rate")) == 1


# -- only what the page carried counts (ADR 091, addition) --------------------------------------------


def _carried(e: dict, **kw) -> dict:
    nf = {"active": True, "mode": e["window"], "base_date": e["base_date"]}
    return {"next_fix": {**nf, "predicted_ibja": e["pred"], **kw}}


def test_a_waiting_forecast_counts_only_when_the_page_carries_it():
    e = {**_entry(0), "shown": None}
    w = "after_morning_rate"
    assert hl.build_folds([e], w) == [] and len(hl.build_folds([e], w, saved=True)) == 1
    (ok,) = hl.settle_shown([e], _carried(e))
    assert ok["shown"] is True and len(hl.build_folds([ok], w)) == 1
    assert hl.settle_shown([e], None) == [e]  # an unreadable page decides nothing
    for page in (
        [],
        {"next_fix": None},
        _carried(e, active=False),
        _carried(e, mode="after_afternoon_rate"),
        _carried(e, base_date="2026-09-02"),
        _carried(e, predicted_ibja=e["pred"] + 0.01),
    ):
        (no,) = hl.settle_shown([e], page)
        assert no["shown"] is False and hl.build_folds([no], w) == []
        assert hl.settle_shown([no], _carried(e)) == [no]  # settled once
    old = _entry(1)  # from before the start: no key, never touched, counts as before
    assert hl.settle_shown([old], None) == [old] and len(hl.build_folds([old], w)) == 1


def test_the_last_forecast_shown_is_scored_when_a_later_one_never_reached_the_page():
    a = {**_entry(0), "shown": True}
    b = {**_entry(0, x=0.02), "shown": False}
    b["logged_at"] = hl._iso(hl._parse(a["logged_at"]) + timedelta(hours=1))
    assert hl.build_folds([a, b], "after_morning_rate")[0]["ret"] == pytest.approx(0.002)
    assert hl.build_folds([a, b], "after_morning_rate", saved=True)[0]["ret"] == pytest.approx(0.01)


def test_the_accuracy_section_drops_an_unseen_forecast_and_keeps_the_old_series_labelled(tmp_path):
    from ml import live_accuracy as la

    good = [{**_entry(i), "shown": True} for i in range(11)]
    assert la.saved_daytime(good) == {}
    unseen = {**_entry(11, err=5000.0), "shown": False}
    now_ = la.summary([], [*good, unseen])["after_morning_rate"]
    assert now_ == la.summary([], good)["after_morning_rate"] and now_["days"] == 11
    old = la.saved_daytime([*good, unseen])["after_morning_rate"]
    assert old["days"] == 12 and old["miss"] > now_["miss"]
    flags = tmp_path / "flags.js"
    flags.write_text(f"const FLAGS = {{\n  {la.FLAG}: true,\n}};\n", encoding="utf-8")
    got = la.public_block([], {"entries": [*good, unseen]}, flags)
    assert got["windows"]["after_morning_rate"] == now_
    assert (
        got["saved_daytime_series"]["after_morning_rate"] == old
        and got["saved_daytime_series"]["note"]
    )
    assert "saved_daytime_series" not in la.public_block([], {"entries": good}, flags)


@pytest.mark.parametrize("fate", ["shown", "failed", "died_shown", "died_unseen"])
def test_the_run_settles_its_forecast_then_or_at_the_next_run(tmp_path, monkeypatch, fate):
    monkeypatch.setattr(nextfix, "MIN_TRAIN", 40)
    monkeypatch.setattr(hl, "SHOWN_FROM", "2026-07-27")
    now = datetime(2026, 7, 27, 8, 15, tzinfo=UTC)
    fc = _run_world(tmp_path, now, blank_pm_of_last=True)["forecast"]
    assert fc["mode"] == "after_morning_rate" and hl.load_record(tmp_path)[0]["shown"] is None
    page = {"next_fix": {"active": False, "reason": "error: ValueError"}}
    if "shown" in fate:
        page = {"next_fix": {k: fc[k] for k in ("active", "mode", "base_date")}}
        page["next_fix"]["predicted_ibja"] = fc["pred"]
    (tmp_path / "forecast.json").write_text(json.dumps(page), encoding="utf-8")
    want = "shown" in fate
    if fate.startswith("died"):
        nextfix.run(now=now + timedelta(hours=1), macro=None, data_dir=tmp_path)
    else:
        hl.confirm_shown(tmp_path)
    rec = hl.load_record(tmp_path)
    assert rec[0]["shown"] is want and [e["shown"] for e in rec[1:]] == [None] * (len(rec) - 1)


def test_before_the_start_nothing_is_marked(tmp_path, monkeypatch):
    monkeypatch.setattr(nextfix, "MIN_TRAIN", 40)
    assert hl.SHOWN_FROM == "2027-01-06"
    _run_world(tmp_path, datetime(2026, 7, 27, 8, 15, tzinfo=UTC), blank_pm_of_last=True)
    before = (tmp_path / hl.RECORD_FILE).read_bytes()
    assert b"shown" not in before.replace(b"(never shadow", b"")
    hl.confirm_shown(tmp_path)
    assert (tmp_path / hl.RECORD_FILE).read_bytes() == before


def test_an_unreadable_record_is_not_overwritten_by_the_confirmation(tmp_path):
    (tmp_path / hl.RECORD_FILE).write_text("[]", encoding="utf-8")
    hl.confirm_shown(tmp_path)
    assert (tmp_path / hl.RECORD_FILE).read_text(encoding="utf-8") == "[]"


def test_inference_confirms_the_daytime_forecast_after_it_has_written_the_page() -> None:
    src = (Path(nextfix.__file__).parent / "inference.py").read_text(encoding="utf-8")
    assert src.rindex('"forecast.json").write_text') < src.rindex("hourly_live.confirm_shown(")
    # the short-history branch replaces the page with one that has no forecast: settled before that
    assert src.index("hourly_live.confirm_shown(") < src.index('"forecast.json").write_text')


def test_while_the_page_cannot_be_read_a_forecast_goes_on_waiting(tmp_path):
    hl.save_record(tmp_path, [{**_entry(0), "shown": None}])
    (tmp_path / "forecast.json").write_text("{cut off", encoding="utf-8")
    hl.confirm_shown(tmp_path)
    assert hl.load_record(tmp_path)[0]["shown"] is None
    (tmp_path / "forecast.json").write_text(json.dumps(_carried(_entry(0))), encoding="utf-8")
    hl.confirm_shown(tmp_path)
    assert hl.load_record(tmp_path)[0]["shown"] is True


def test_a_waiting_entry_without_its_day_does_not_stop_the_model(world):
    tmp, full, _events, g = world
    hl.save_record(tmp, [{"shown": None, "window": "after_morning_rate"}])
    (tmp / "forecast.json").write_text(json.dumps({"next_fix": {"active": False}}), "utf-8")
    assert hl.prepare(tmp, full, g, NOW)["failed"] is False


def test_a_window_p4_has_taken_over_has_no_saved_hourly_series(monkeypatch):
    from ml import adr082_live
    from ml import live_accuracy as la

    w = "after_morning_rate"
    rows = [{**_entry(i), "shown": i > 0} for i in range(12)]
    assert w in la.saved_daytime(rows)
    monkeypatch.setattr(adr082_live, "PROMOTED_P4", (w,))
    assert la.saved_daytime(rows) == {}


def test_an_unseen_day_is_logged_once(world, caplog):
    tmp, full, _events, g = world
    hl.save_record(tmp, [{**_entry(0), "shown": None}])
    (tmp / "forecast.json").write_text("{}", encoding="utf-8")
    ctx = hl.prepare(tmp, full, g, NOW)
    assert "never carried: 2026-09-01" in caplog.text
    caplog.clear()
    hl.save_record(tmp, ctx["entries"])
    hl.prepare(tmp, full, g, NOW)
    assert "never carried" not in caplog.text
