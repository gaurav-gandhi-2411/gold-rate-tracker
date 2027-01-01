"""ml/live_accuracy.py: per window, what the live forecasts did. Invented rates; no live record is read."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest
from ml import adr082_live as al
from ml import live_accuracy as la
from ml import live_monitor as lm

pytestmark = pytest.mark.usefixtures("own_side_files")

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def on(tmp_path: Path) -> Path:
    p = tmp_path / "flags.js"
    p.write_text(f"  {la.FLAG}: true,\n", encoding="utf-8")
    return p


def hourly(window: str, n: int, miss: float = 10.0, half: float = 20.0) -> list[dict]:
    """n live decisions: base 1000, forecast 1010, rate 1010 + miss."""
    return [
        {
            "logged_at": f"2026-11-{i + 1:02d}T07:00:00Z",
            "window": window,
            "base_at": f"2026-11-{i + 1:02d}T06:30:00Z",
            "base_date": f"2026-11-{i + 1:02d}",
            "base": 1000.0,
            "x_since_fix": 0.02,
            "pred": 1010.0,
            "half_width": half,
            "target": 1010.0 + miss,
        }
        for i in range(n)
    ]


def test_a_window_counts_its_own_live_days_and_waits_for_ten() -> None:
    entries = [
        *hourly("after_morning_rate", 10),
        *hourly("after_afternoon_rate", 9),
        {**hourly("after_morning_rate", 11)[-1], "target": None},  # not known yet
    ]
    assert la.summary([], entries) == {
        "after_morning_rate": {
            "days": 10,
            "miss": 10,
            "miss_no_change": 20,
            "range_days": 10,
            "range_held": 10,
        }
    }
    outside = la.summary([], hourly("after_morning_rate", 12, miss=30.0))["after_morning_rate"]
    assert (outside["days"], outside["miss"], outside["range_held"]) == (12, 30, 0)


def test_the_evening_window_counts_live_days_only_and_agrees_with_the_monitor() -> None:
    folds = [
        {
            "d0": f"2026-{m:02d}-{d:02d}",
            "pm0": 1000.0,
            "pm1": 1000.0 + 5 * d,
            "ret": 0.004,
            "p_up": 0.6,
            "vol": 0.01,
            "retro": m < 9,
        }
        for m in range(1, 10)
        for d in range(1, 15)
    ]
    got = la.summary(folds, [])["after_us_close"]
    err, hits = lm.error_status(folds), lm.live_range_hits(folds)
    assert got["days"] == err["n_live"] == 14 and got["range_days"] == len(hits) == 14
    assert got["miss"] == round(err["mae_model"]) and got["miss_no_change"] == round(
        err["mae_hold"]
    )
    assert got["range_held"] == sum(hits)
    assert la.summary([f for f in folds if f["retro"]], []) == {}


def test_a_promoted_p4_is_judged_on_its_own_record(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(al, "PROMOTED_P4", frozenset({"after_morning_rate"}))
    old = hourly("after_morning_rate", 12)
    assert la.summary([], old) == {}  # the replaced model's days are not its days
    p4 = [
        {
            **e,
            "window": al.record_window("after_morning_rate"),
            "target_day": e["base_date"],
            "target_date": e["base_date"],
            "replaced_half_width": 20.0,
        }
        for e in hourly("after_morning_rate", 10, miss=4.0)
    ]
    assert la.summary([], [*old, *p4])["after_morning_rate"]["miss"] == 4


def test_nothing_is_published_while_the_flag_is_off_or_a_record_is_bad(
    on: Path, tmp_path: Path
) -> None:
    ctx = {"entries": hourly("after_morning_rate", 10)}
    got = la.public_block([], ctx, on)
    assert got is not None and list(got["windows"]) == ["after_morning_rate"]
    json.dumps(got, allow_nan=False)
    assert la.public_block([], ctx, tmp_path / "none.js") is None
    assert la.public_block([], None, on) is None
    assert la.public_block([], {**ctx, "failed": True}, on) is None
    assert la.public_block([], ["not", "a", "dict"], on) is None  # type: ignore[arg-type]
    bad = [
        {"d0": f"2026-09-{d:02d}", "pm0": 1.0, "pm1": math.nan, "ret": 0.0, "retro": False}
        for d in range(1, 13)
    ]
    assert la.public_block(bad, ctx, on) is None
    off = tmp_path / "off.js"
    off.write_bytes(b"\xff\xfe\x80")  # not text: the forecast must survive it
    assert la.public_block([], ctx, off) is None
    for text in (f"  {la.FLAG}: false,\n", f"  // {la.FLAG}: true,\n", ""):
        off.write_text(text, encoding="utf-8")
        assert la.public_block([], ctx, off) is None


def test_the_sums_at_their_edges() -> None:
    above = la.summary([], hourly("after_morning_rate", 10, miss=-10.0))["after_morning_rate"]
    assert above["miss"] == 10  # the forecast was too high: a miss has no sign
    assert above["miss_no_change"] == 0
    edge = la.summary([], hourly("after_morning_rate", 10, miss=20.0, half=20.0))
    assert edge["after_morning_rate"]["range_held"] == 10  # exactly on the end is inside
    assert la.window_summary([(1.7, 2.6)] * 10, [True] * 10) == {
        "days": 10, "miss": 2, "miss_no_change": 3, "range_days": 10, "range_held": 10,
    }  # fmt: skip
    got = la.window_summary([(1.0, 1.0)] * 14, [True] * 9 + [False] * 2)
    assert got is not None and (got["days"], got["range_days"], got["range_held"]) == (14, 11, 9)
    assert la.window_summary([(1.0, 1.0)] * 14, [True] * 9) is None


def test_the_published_forecast_has_no_such_key_while_the_flag_is_off(
    monkeypatch, tmp_path
) -> None:
    from datetime import UTC, datetime

    from ml import inference, nextfix

    from tests.test_hourly_live import _run_world

    monkeypatch.setattr(nextfix, "MIN_TRAIN", 40)
    now = datetime(2026, 7, 27, 8, 45, tzinfo=UTC)
    on = _run_world(tmp_path, now, blank_pm_of_last=True)
    assert on["accuracy"]["schema"] == 1 and on["accuracy"]["min_days"] == la.MIN_DAYS
    monkeypatch.setattr(la, "flag_on", lambda *_a: False)
    out = _run_world(tmp_path, now, blank_pm_of_last=True)
    assert out["accuracy"] is None
    monkeypatch.setattr(nextfix, "run", lambda **_k: out)
    before = inference._next_fix_block(now, 14000, {"slope": 1.0, "valid": True})
    assert before["active"] is True and "accuracy" not in before
    out["accuracy"] = {"schema": 1}
    after = inference._next_fix_block(now, 14000, {"slope": 1.0, "valid": True})
    assert after.pop("accuracy") == {"schema": 1} and after == before


def test_it_is_on() -> None:
    # GG turned it on on 2026-12-31; the writer reads the page's own line
    assert la.flag_on() is True
    assert f"  {la.FLAG}: true," in (ROOT / "flags.js").read_text(encoding="utf-8")
