"""ADR 082 band look (scripts/look_adr082.py) on synthetic records only: no real record is read."""

from __future__ import annotations

import copy
import math
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from scripts import look_adr082 as lk
from scripts.analysis_range_methods import hac_dm

ROOT = Path(__file__).resolve().parent.parent


def _weekdays(start: date, n: int) -> list[str]:
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def world(n_live: int = 15, n_retro: int = 40, seed: int = 42) -> tuple[dict, list[dict]]:
    """Folds (retro history, then live) and a record with 4 PM entries per live target."""
    rng = np.random.default_rng(seed)
    days = _weekdays(date(2026, 9, 1), n_retro + n_live + 1)
    folds, price = [], 11000.0
    for i in range(n_retro + n_live):
        ret = float(rng.normal(0, 0.004))
        pm1 = price * math.exp(ret + float(rng.normal(0, 0.008)))
        folds.append(
            {
                "d0": days[i],
                "d1": days[i + 1],
                "pm0": price,
                "pm1": pm1,
                "ret": ret,
                "vol": 0.01,
                "p_up": 0.5,
                "retro": i < n_retro,
            }
        )
        price = pm1
    entries = []
    for f in folds[n_retro:]:
        for slot in range(4):
            last = f["pm0"] * math.exp(float(rng.normal(0, 0.003)) * slot)
            for kind in ("PM", "AM"):
                entries.append(
                    {
                        "kind": kind,
                        "target_date": f["d1"],
                        "slot": slot,
                        "void": False,
                        "target": round(f["pm1"], 2),
                        "last_fix": last,
                        "centre_logret": 0.0005,
                        "half_e3c": 0.010 - 0.002 * slot,
                        "half_r4c": 0.009 - 0.002 * slot,
                    }
                )
    rec = {"rule_sha256": lk.RULE_SHA256, "entries": entries}
    return rec, folds


def test_refuses_before_15_paired_days_without_reading_a_price() -> None:
    rec, folds = world(n_live=14)
    for e in rec["entries"]:
        del e["last_fix"]  # any scoring would raise KeyError, not TooEarlyError
    with pytest.raises(lk.TooEarlyError, match="14 paired days"):
        lk.band_look(rec, folds)


def test_rejects_a_record_for_another_rule_hash() -> None:
    rec, folds = world()
    rec["rule_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="registered rule hash"):
        lk.band_look(rec, folds)


def test_only_resolved_pm_entries_with_a_live_fold_pair() -> None:
    rec, folds = world(n_live=16)
    live = lk.live_band_by_target(folds)
    assert len(live) == 16  # retro folds feed the conformal history but never pair
    rec["entries"][0]["void"] = True
    rec["entries"][2]["target"] = None
    pairs = lk.paired_entries(rec, live)
    assert all(e["kind"] == "PM" for e in pairs)
    assert len(pairs) == 16 * 4 - 2


def test_coverage_is_the_entry_mean_and_wilson_uses_distinct_fixes() -> None:
    rec, folds = world()
    out = lk.band_look(rec, folds)
    rows = lk.score_rows(
        lk.paired_entries(rec, lk.live_band_by_target(folds)), lk.live_band_by_target(folds)
    )
    for name in lk.BANDS:
        cov = float(np.mean([r[f"hit_{name}"] for r in rows]))
        assert out["bands"][name]["coverage"] == pytest.approx(cov)
        assert out["bands"][name]["wilson_n_fixes"] == pytest.approx(list(lk.wilson(cov * 15, 15)))
    assert out["paired_days"] == 15 and out["paired_entries"] == 60


def test_width_uses_all_slots_and_after_close_is_informational_only() -> None:
    rec, folds = world()
    out = lk.band_look(rec, folds)
    b = out["bands"]["E3c"]
    assert b["mean_width_ln"] == pytest.approx(np.mean([0.020, 0.016, 0.012, 0.008]))
    assert b["width_ratio"] == pytest.approx(b["mean_width_ln"] / out["live"]["mean_width_ln"])
    # the after-close ratio is reported but is not a gate
    assert b["width_ratio_after_close_only_informational"] is not None
    assert set(b["gates"]) == {
        "coverage_in_range",
        "wilson_contains_0.80",
        "width_ratio_le_1.10",
        "winkler_lower",
        "dm_p_lt_0.025",
    }


def test_dm_matches_the_adr081_implementation_where_that_one_is_defined() -> None:
    d = np.random.default_rng(42).normal(0.001, 0.01, 60)
    mine, theirs = lk.dm_one_sided(d), hac_dm(d, 1)
    assert mine["p"] == pytest.approx(theirs["p"]) and mine["lag"] == theirs["lag"]


def test_an_undefined_dm_fails_closed() -> None:
    assert math.isnan(lk.dm_one_sided(np.array([0.1, 0.1]))["p"])
    assert not (float("nan") < lk.DM_P_MAX)


@pytest.mark.parametrize(
    "e3, r4, want",
    [
        ((True, 0.05), (True, 0.04), "R4c"),
        ((True, 0.03), (True, 0.04), "E3c"),
        ((True, 0.05), (False, 0.01), "E3c"),
        ((False, 0.05), (False, 0.04), None),
    ],
)
def test_decision_takes_the_lower_winkler_when_both_pass_never_both(
    e3: tuple[bool, float], r4: tuple[bool, float], want: str | None
) -> None:
    bands: dict[str, dict[str, Any]] = {
        "E3c": {"passes": e3[0], "mean_winkler": e3[1]},
        "R4c": {"passes": r4[0], "mean_winkler": r4[1]},
    }
    assert lk.pick(bands) == want


def test_the_look_reports_the_pick_of_its_own_bands() -> None:
    rec, folds = world()
    out = lk.band_look(rec, folds)
    assert out["promoted"] == lk.pick(copy.deepcopy(out["bands"]))


def test_a_band_that_hits_every_time_fails_the_coverage_gate() -> None:
    rec, folds = world()
    for e in rec["entries"]:
        e["half_e3c"] = 1.0  # absurdly wide: 100% coverage and a huge width
    out = lk.band_look(rec, folds)
    g = out["bands"]["E3c"]["gates"]
    assert out["bands"]["E3c"]["coverage"] == 1.0
    assert not g["coverage_in_range"] and not g["width_ratio_le_1.10"]
    assert out["promoted"] != "E3c"


def test_only_the_look_workflow_runs_the_look() -> None:
    for wf in (ROOT / ".github" / "workflows").glob("*.yml"):
        lines = wf.read_text(encoding="utf-8").splitlines()
        text = "\n".join(x for x in lines if not x.lstrip().startswith("#"))
        # any mention by module or file name, however it is started (python3, python -m, ...)
        named = "look_adr082" in text or "adr082_look_run" in text
        assert named == (wf.name == "adr082-look.yml"), wf.name
        assert "look_adr082" not in text, wf.name


def test_a_later_run_scores_the_same_days_and_gives_the_same_answer() -> None:
    rec, folds = world(n_live=25)
    first = {f["d1"] for f in folds[: 40 + 15]}
    early = {**rec, "entries": [e for e in rec["entries"] if e["target_date"] in first]}
    on_the_day = lk.band_look(early, folds[: 40 + 15])
    assert on_the_day["paired_days"] == 15
    assert lk.band_look(rec, folds) == on_the_day


def test_the_p4_look_day_waits_for_both_windows_and_ignores_later_days() -> None:
    assert lk.cutoff_day([{"1", "2", "3"}, {"2", "4", "5"}], 2) == "4"
    assert lk.cutoff_day([{"1", "2"}, {"2"}], 2) is None
    rec, folds = p4_world(n_days=70)
    out = lk.p4_look(rec, folds)
    kept = {**rec, "entries": [e for e in rec["entries"] if e["target_date"] <= out["look_day"]]}
    assert lk.p4_look(kept, folds) == out
    assert len(kept["entries"]) < len(rec["entries"])
    assert min(w["paired_days"] for w in out["windows"].values()) == lk.P4_LOOKS[0]


# --- P4 look (ADR 082 Interpretation 2, GG 2026-12-20) ------------------------------------------------


def _pm_entry(
    d1: str,
    slot: int,
    target: float,
    last: float,
    last_at: str,
    issued: str,
    w_pre: float,
    centre: float,
) -> dict[str, Any]:
    return {
        "kind": "PM", "target_date": d1, "slot": slot, "void": False, "target": target,
        "last_fix": last, "last_fix_at": last_at, "issued_for": issued, "w_pre": w_pre,
        "centre_logret": centre, "half_e3c": 0.01, "half_r4c": 0.01,
    }  # fmt: skip


def p4_world(n_days: int = 62, p4_better: bool = True, seed: int = 42) -> tuple[dict, list[dict]]:
    """Live P3 folds and PM-target entries in both tested windows: slot 0 at 22:15Z the day before
    (last fix = the previous PM, after_us_close) and slots 1-3 on the target day (last fix = that
    day's AM fix at 06:30Z, after_morning_rate). In each window one forecast is `small` away from
    the truth and the other `big` (P4 is the small one when p4_better)."""
    rng = np.random.default_rng(seed)
    days = _weekdays(date(2026, 9, 1), n_days + 1)
    small, big = (0.001, 0.010) if p4_better else (0.010, 0.001)
    folds, entries, price = [], [], 11000.0
    for i in range(n_days):
        d0, d1 = days[i], days[i + 1]
        ret = float(rng.normal(0, 0.004))
        ln_y = math.log(price) + ret + float(rng.normal(0, big))  # P3's point is ln pm0 + ret
        folds.append({"d0": d0, "d1": d1, "pm0": price, "ret": ret, "retro": False})
        target = round(math.exp(ln_y), 2)
        before = (date.fromisoformat(d1) - timedelta(days=1)).isoformat()
        centre = ln_y - math.log(price) + float(rng.normal(0, small))
        entries.append(
            _pm_entry(d1, 0, target, price, f"{d0}T11:30:00Z", f"{before}T22:15:00Z", 0.0, centre)
        )
        am = price * math.exp(float(rng.normal(0, 0.003)))
        for slot, hhmm in ((1, "06:30"), (2, "08:30"), (3, "10:30")):
            w_pre = 2.0 * (ln_y - math.log(am) + float(rng.normal(0, big)))  # hourly = 0.5 x w_pre
            centre = ln_y - math.log(am) + float(rng.normal(0, small))
            entries.append(
                _pm_entry(
                    d1, slot, target, am, f"{d1}T06:30:00Z", f"{d1}T{hhmm}:00Z", w_pre, centre
                )
            )
        entries.append({**entries[-1], "kind": "AM", "slot": 0})  # never in the P4 test
        price = target
    return {"rule_sha256": lk.RULE_SHA256, "entries": entries}, folds


@pytest.mark.parametrize(
    ("last_fix_at", "issued_for", "want"),
    [
        ("2026-12-21T06:30:00Z", "2026-12-21T06:30:00Z", "after_morning_rate"),
        ("2026-12-21T06:30:00Z", "2026-12-21T10:30:00Z", "after_morning_rate"),
        ("2026-12-18T11:30:00Z", "2026-12-20T22:15:00Z", "after_us_close"),  # over a weekend
        ("2026-12-21T11:30:00Z", "2026-12-21T22:15:00Z", "after_us_close"),  # exactly at the close
        ("2026-12-21T11:30:00Z", "2026-12-21T22:14:00Z", "after_afternoon_rate"),
    ],
)
def test_an_entry_belongs_to_the_window_live_at_its_slot(
    last_fix_at: str, issued_for: str, want: str
) -> None:
    assert lk.window_of({"last_fix_at": last_fix_at, "issued_for": issued_for}) == want


def test_p4_refuses_before_60_days_in_every_window_without_reading_a_price() -> None:
    rec, folds = p4_world(n_days=59)
    for e in rec["entries"]:
        del e["last_fix"]  # any scoring would raise KeyError, not TooEarlyError
    with pytest.raises(lk.TooEarlyError, match="after_us_close: 59 paired days"):
        lk.p4_look(rec, folds)


def test_p4_rejects_a_record_for_another_rule_hash() -> None:
    rec, folds = p4_world()
    rec["rule_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="registered rule hash"):
        lk.p4_look(rec, folds)


def test_p4_pairs_only_pm_targets_and_live_p3_folds_in_the_close_window() -> None:
    rec, folds = p4_world()
    folds[0]["retro"] = True  # its target loses its after-close comparator only
    by = lk.p4_rows(rec, lk.p4_live_point(folds))
    assert set(by) == set(lk.P4_WINDOWS)
    assert all(e["kind"] == "PM" for w in by for e in by[w])
    assert {e["target_date"] for e in by["after_us_close"]} == {f["d1"] for f in folds[1:]}
    assert len(by["after_morning_rate"]) == 62 * 3


def test_band_dm_n_is_distinct_target_fixes_not_entries() -> None:
    out = lk.band_look(*world())  # 15 fixes x 4 PM entries
    for name in lk.BANDS:
        assert out["bands"][name]["dm"]["n"] == 15


def test_a_morning_entry_off_an_earlier_days_am_fix_has_no_comparator() -> None:
    rec, folds = p4_world()
    late = next(e for e in rec["entries"] if e["slot"] == 0 and e["kind"] == "PM")
    late["last_fix_at"] = late["issued_for"][:10] + "T06:30:00Z"  # day before: its PM was missing
    assert lk.window_of(late) == "after_morning_rate"
    by = lk.p4_rows(rec, lk.p4_live_point(folds))
    assert late not in by["after_morning_rate"] and late not in by["after_us_close"]


def test_p4_n_is_distinct_target_fixes_per_window() -> None:
    out = lk.p4_look(*p4_world())
    for w in lk.P4_WINDOWS:
        assert out["windows"][w]["paired_days"] == 60  # the look day, not the 62 on record
        assert out["windows"][w]["dm"]["n"] == 60  # the 3 morning entries of a fix count once
    assert out["windows"]["after_morning_rate"]["paired_entries"] == 180


def test_p4_comparators_are_p3_after_the_close_and_the_hourly_model_in_the_morning() -> None:
    rec, folds = p4_world()
    p3 = lk.p4_live_point(folds)
    close = next(e for e in rec["entries"] if e["slot"] == 0 and e["kind"] == "PM")
    f = next(f for f in folds if f["d1"] == close["target_date"])
    s = lk.p4_score(close, "after_us_close", p3)
    assert s["ae_live"] == pytest.approx(
        abs(math.log(close["target"]) - math.log(f["pm0"]) - f["ret"])
    )
    morning = next(e for e in rec["entries"] if e["slot"] == 2)
    s = lk.p4_score(morning, "after_morning_rate", p3)
    ln_move = math.log(morning["target"] / morning["last_fix"])
    assert s["ae_live"] == pytest.approx(abs(ln_move - 0.5 * morning["w_pre"]))
    assert s["ae_p4"] == pytest.approx(abs(ln_move - morning["centre_logret"]))


def test_a_clearly_better_p4_is_promoted_in_both_windows_and_a_worse_one_in_none() -> None:
    good = lk.p4_look(*p4_world(p4_better=True))
    assert good["promoted_in"] == list(lk.P4_WINDOWS)
    for w in lk.P4_WINDOWS:
        assert good["windows"][w]["mae_ln_p4"] < good["windows"][w]["mae_ln_live"]
    bad = lk.p4_look(*p4_world(p4_better=False))
    assert bad["promoted_in"] == []
    assert "after_afternoon_rate" in bad["not_testable"]


@pytest.mark.parametrize(("need", "alone", "both"), [(n, *lk.P4_BOUNDS[n]) for n in lk.P4_LOOKS])
def test_each_look_has_one_boundary_for_a_window_alone_and_one_for_both(need, alone, both) -> None:
    a, b = lk.P4_WINDOWS
    nan, over = float("nan"), 1e-6
    for pa, pb, want in (
        (alone, 0.9, [a]),
        (alone + over, 0.9, []),
        (both, both, [a, b]),
        (alone + over, both + over, []),
        (0.9, alone, [b]),
        (nan, alone, [b]),  # undefined never passes, and the other still needs the stricter one
        (alone + over, nan, []),
    ):
        assert lk.p4_passes({a: pa, b: pb}, need) == want, (pa, pb)
    # one window left after the other passed: only the stricter boundary
    assert lk.p4_passes({b: alone}, need) == [b] and lk.p4_passes({b: both}, need) == []


def test_one_look_with_the_plain_levels_is_benjamini_hochberg(monkeypatch) -> None:
    monkeypatch.setitem(lk.P4_BOUNDS, 60, (lk.BH_Q / 2, lk.BH_Q))
    a, b = lk.P4_WINDOWS
    for pa, pb in np.random.default_rng(42).uniform(0, 0.1, (500, 2)):
        order = sorted([(pa, a), (pb, b)])
        cut = max([i for i, (p, _) in enumerate(order, 1) if p <= lk.BH_Q * i / 2], default=0)
        assert set(lk.p4_passes({a: pa, b: pb}, 60)) == {w for _, w in order[:cut]}


def test_the_boundaries_spend_alpha_as_obrien_fleming_type_and_are_rounded_down() -> None:
    from scipy.stats import multivariate_normal, norm

    looks = lk.P4_LOOKS
    for column, alpha in ((0, lk.BH_Q / 2), (1, lk.BH_Q)):
        z = norm.isf([lk.P4_BOUNDS[n][column] for n in looks])
        for k, n in enumerate(looks, 1):
            cov = [[math.sqrt(min(i, j) / max(i, j)) for j in looks[:k]] for i in looks[:k]]
            mvn = multivariate_normal(np.zeros(k), cov, abseps=1e-9, releps=1e-9, maxpts=10**6)
            used = 1 - mvn.cdf(z[:k])
            spend = 2 * norm.sf(norm.isf(alpha / 2) / math.sqrt(n / looks[-1]))
            assert spend - 4e-5 < used <= spend + 1e-6, (alpha, n, used, spend)


def test_a_later_look_tests_only_the_window_that_is_still_open() -> None:
    a, b = lk.P4_WINDOWS
    rec, folds = p4_world(n_days=105)
    with pytest.raises(lk.TooEarlyError, match="the P4 look needs 150"):
        lk.p4_look(rec, folds, 150, (a,))
    for f in folds:
        f["retro"] = True  # the window that passed no longer pairs: the other does not wait for it
    out = lk.p4_look(rec, folds, 100, (a,))
    assert list(out["windows"]) == [b] and out["passed_before"] == [a] and out["look"] == 100
    assert out["windows"][b]["dm"]["n"] == 100 and out["promoted_in"] == [b]
    for need, passed in ((80, ()), (100, (a, b)), (100, ("after_afternoon_rate",))):
        with pytest.raises(ValueError, match="no such P4 look"):
            lk.p4_look(rec, folds, need, passed)


def test_the_look_tool_needs_an_explicit_look_choice() -> None:
    with pytest.raises(SystemExit):
        lk.main(["--out", "x.json"])
