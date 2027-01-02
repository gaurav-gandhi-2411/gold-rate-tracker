"""A decision day whose live forecast never reached users must not count as a live day (outage of
2026-10-14/15: the data-sync token had expired). The fold is still recorded and scored."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from ml import live_monitor, nextfix, promotion

ROOT = Path(__file__).resolve().parent.parent
CUT = "2026-04-01"


def _synthetic(n_days: int = 120, seed: int = 3):
    rng = np.random.default_rng(seed)
    days = pd.bdate_range("2026-01-05", periods=n_days)
    glob_close = 125000 * np.exp(np.cumsum(rng.normal(0, 0.01, n_days)))
    pm = 13000 * np.exp(0.5 * np.log(glob_close / glob_close[0]))
    pm[1:] = 13000 * np.exp(
        0.5 * np.log(glob_close[:-1] / glob_close[0]) + 0.5 * np.log(glob_close[1:] / glob_close[0])
    )
    ibja = pd.DataFrame({"date": days, "pm": pm, "am": np.nan})
    glob = pd.Series(glob_close, index=days)
    glob = glob.reindex(pd.date_range(days.min(), days.max(), freq="D")).ffill()
    return ibja, glob


def _pairs() -> pd.DataFrame:
    ibja, glob = _synthetic()
    return nextfix.build_pairs(ibja, glob)


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    monkeypatch.setattr(nextfix, "MIN_TRAIN", 40)


def _write(tmp_path: Path, days: dict) -> Path:
    p = tmp_path / "unpublished.json"
    p.write_text(json.dumps({"days": days}), encoding="utf-8")
    return p


def test_the_committed_file_names_each_day_with_its_evidence():
    data = json.loads((ROOT / "data/unpublished_decision_days.json").read_text(encoding="utf-8"))
    added = {"2026-10-29", "2026-11-20", "2026-11-23", "2026-12-02"}  # GG, 2027-01-01
    expected = {"2026-10-14", "2026-11-10", "2026-11-11", "2026-11-12"} | added
    for day in added:
        assert f"base_date {day}" in data["days"][day] and "807 commits" in data["days"][day]
    assert set(data["days"]) == expected
    assert "never" in data["days"]["2026-10-14"] and "401" in data["days"]["2026-10-14"]
    for day in ("2026-11-10", "2026-11-11", "2026-11-12"):  # the 2026-11 zero-rate outage
        text = data["days"][day]
        assert "never" in text or "no P3 forecast was published" in text, day
        assert ("after_us_close" in text and "ZeroDivisionError" in text) or "Rs.0" in text, day
    assert nextfix.unpublished_days() == expected


def test_missing_file_means_no_unpublished_days(tmp_path):
    assert nextfix.unpublished_days(tmp_path / "nope.json") == set()


@pytest.mark.parametrize("text", ["{not json", '{"days": [1, 2]}', "[]"])
def test_an_unreadable_file_fails_closed(tmp_path, text):
    p = tmp_path / "u.json"
    p.write_text(text, encoding="utf-8")
    assert nextfix.unpublished_days(p) is None


def _folds(monkeypatch, days):
    monkeypatch.setattr(nextfix, "unpublished_days", lambda path=None: days)
    pairs = _pairs()
    return nextfix.update_oos(pairs, [], nextfix.predict_p3, forward_from=CUT)


def test_an_unpublished_day_is_recorded_but_flagged_retro(monkeypatch):
    plain = _folds(monkeypatch, set())
    target = next(f["d0"] for f in plain if f["retro"] is False)
    folds = _folds(monkeypatch, {target})
    assert len(folds) == len(plain)  # still recorded and scored
    flagged = {f["d0"]: f["retro"] for f in folds}
    assert flagged[target] is True
    assert all(flagged[d] == f["retro"] for d, f in ((x["d0"], x) for x in plain) if d != target)


def test_an_unreadable_file_makes_no_new_fold_live(monkeypatch):
    folds = _folds(monkeypatch, None)
    assert folds and all(f["retro"] is True for f in folds)


def test_the_flagged_day_is_not_counted_by_the_rule_the_monitor_or_the_scorer(monkeypatch):
    plain = _folds(monkeypatch, set())
    target = next(f["d0"] for f in plain if f["retro"] is False)
    folds = _folds(monkeypatch, {target})
    n_plain = len(live_monitor.live_days(plain))
    assert len(live_monitor.live_days(folds)) == n_plain - 1
    assert target not in promotion.forward_days(folds, CUT)
    assert nextfix.evaluate(folds)["n_forward"] == n_plain - 1


# --- days listed after they were recorded (GG, 2027-01-01) ------------------------------------------------


def test_a_day_listed_later_stops_being_live_and_nothing_else_moves(monkeypatch):
    plain = _folds(monkeypatch, set())
    live = [f["d0"] for f in plain if f["retro"] is False]
    past = next(f["d0"] for f in plain if f["retro"] is True)
    got = nextfix.mark_unpublished(plain, {live[1], live[4], past, "2099-01-01"})
    assert [f["d0"] for f in got] == [f["d0"] for f in plain]
    assert {f["d0"] for f in got if f["retro"] is False} == set(live) - {live[1], live[4]}
    for a, b in zip(plain, got, strict=True):
        assert {k: v for k, v in a.items() if k != "retro"} == {
            k: v for k, v in b.items() if k != "retro"
        }
    assert nextfix.mark_unpublished(got, {live[1], live[4]}) == got


@pytest.mark.parametrize("days", [None, set()])
def test_an_unreadable_or_empty_file_leaves_the_record_as_it_is(monkeypatch, days):
    plain = _folds(monkeypatch, set())
    assert nextfix.mark_unpublished(plain, days) == plain


def test_a_day_is_never_turned_live():
    folds = [{"d0": "a", "retro": True}, {"d0": "b"}]
    assert nextfix.mark_unpublished(folds, {"b"}) == folds


def test_a_run_fixes_every_record_and_leaves_the_demotion_windows_alone(monkeypatch, tmp_path):
    """The whole run: the stored live flag goes in P3's, the ensemble's and the variants' records."""
    ibja, glob = _synthetic()
    monkeypatch.setattr(nextfix, "P3_FORWARD_FROM", CUT)
    monkeypatch.setattr(nextfix, "load_ibja_full", lambda path=None: ibja)
    monkeypatch.setattr(nextfix, "global_series", lambda *a, **k: glob)
    monkeypatch.setattr(nextfix, "predict", nextfix.predict_p3)  # the networks are slow
    (tmp_path / nextfix.IBJA_PATH.name).write_bytes(b"x")
    now = ibja["date"].iloc[-1].to_pydatetime().replace(hour=23, tzinfo=nextfix.UTC)

    def go(days: set[str]) -> tuple[dict, dict[str, set[str]]]:
        monkeypatch.setattr(nextfix, "unpublished_days", lambda path=None: days)
        out = nextfix.run(now=now, data_dir=tmp_path)
        recs = {
            "p3": nextfix.load_oos(tmp_path / nextfix.P3_OOS_PATH.name),
            "ensemble": nextfix.load_oos(tmp_path / nextfix.OOS_PATH.name),
            **nextfix.load_variant_folds(tmp_path),
        }
        return out, {k: {f["d0"] for f in v if f["retro"] is False} for k, v in recs.items()}

    before, live = go(set())
    assert len(live) == 4 and all(live.values())
    gone = set(sorted(live["p3"])[3:5])
    after, live_after = go(gone)
    assert live_after == {k: v - gone for k, v in live.items()}
    for rule in ("error", "direction", "range"):
        assert after["demotion"]["rules"][rule] == before["demotion"]["rules"][rule]
    n = before["demotion"]["rules"]["live_vs_hold"]["n_live"]
    assert after["demotion"]["rules"]["live_vs_hold"]["n_live"] == n - 2
    assert after["forecast"]["mode"] == "after_us_close"
    assert after["forecast"] == before["forecast"]
