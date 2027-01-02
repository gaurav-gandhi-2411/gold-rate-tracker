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


def test_the_p4_look_day_ignores_later_days() -> None:
    assert lk.cutoff_day([{"1", "2", "3"}, {"2", "4", "5"}], 2) == "4"
    assert lk.cutoff_day([{"1", "2"}, {"2"}], 2) is None
    rec, folds = p4_world(n_days=70)
    out = lk.p4_look(rec, folds)
    kept = {**rec, "entries": [e for e in rec["entries"] if e["target_date"] <= out["look_day"]]}
    assert lk.p4_look(kept, folds) == out
    assert len(kept["entries"]) < len(rec["entries"])
    assert out["windows"]["after_us_close"]["paired_days"] == lk.P4_LOOKS[0]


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


def test_p4_refuses_before_60_days_without_reading_a_price() -> None:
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
    folds[0]["retro"] = True  # its target loses its comparator
    by = lk.p4_rows(rec, lk.p4_live_point(folds))
    assert set(by) == set(lk.P4_WINDOWS) == {"after_us_close"}
    assert all(e["kind"] == "PM" for w in by for e in by[w])
    assert {e["target_date"] for e in by["after_us_close"]} == {f["d1"] for f in folds[1:]}
    assert {e["slot"] for e in by["after_us_close"]} == {0}


def test_band_dm_n_is_distinct_target_fixes_not_entries() -> None:
    out = lk.band_look(*world())  # 15 fixes x 4 PM entries
    for name in lk.BANDS:
        assert out["bands"][name]["dm"]["n"] == 15


def test_an_entry_issued_off_a_morning_fix_is_not_tested_even_at_the_evening_slot() -> None:
    rec, folds = p4_world()
    late = next(e for e in rec["entries"] if e["slot"] == 0 and e["kind"] == "PM")
    late["last_fix_at"] = late["issued_for"][:10] + "T06:30:00Z"  # day before: its PM was missing
    assert lk.window_of(late) == "after_morning_rate"
    assert late not in lk.p4_rows(rec, lk.p4_live_point(folds))["after_us_close"]


def test_p4_n_is_distinct_target_fixes() -> None:
    rec, folds = p4_world()
    first = next(e for e in rec["entries"] if e["slot"] == 0 and e["kind"] == "PM")
    rec["entries"].append({**first})  # a second entry of one fix counts once
    out = lk.p4_look(rec, folds)["windows"]
    assert list(out) == ["after_us_close"]
    w = out["after_us_close"]
    assert (w["paired_days"], w["dm"]["n"], w["paired_entries"]) == (60, 60, 61)  # not the 62 days


def test_p4s_comparator_is_p3() -> None:
    rec, folds = p4_world()
    close = next(e for e in rec["entries"] if e["slot"] == 0 and e["kind"] == "PM")
    f = next(f for f in folds if f["d1"] == close["target_date"])
    s = lk.p4_score(close, lk.p4_live_point(folds))
    ln_y = math.log(close["target"])
    assert s["ae_live"] == pytest.approx(abs(ln_y - math.log(f["pm0"]) - f["ret"]))
    assert s["ae_p4"] == pytest.approx(
        abs(ln_y - math.log(close["last_fix"]) - close["centre_logret"])
    )


def test_a_clearly_better_p4_passes_after_the_us_close_only_and_a_worse_one_nowhere() -> None:
    good = lk.p4_look(*p4_world(p4_better=True))  # P4 is the better one in the morning too
    assert good["promoted_in"] == ["after_us_close"]
    w = good["windows"]["after_us_close"]
    assert w["mae_ln_p4"] < w["mae_ln_live"]
    bad = lk.p4_look(*p4_world(p4_better=False))
    assert bad["promoted_in"] == []
    assert {"after_morning_rate", "after_afternoon_rate"} < set(bad["not_tested"])


def test_the_after_morning_entries_cannot_change_the_result() -> None:
    rec, folds = p4_world()
    out = lk.p4_look(rec, folds)
    for e in rec["entries"]:
        if lk.window_of(e) == "after_morning_rate":
            e.update(target=1.0, last_fix=2.0, centre_logret=9.0, w_pre=9.0)
    assert lk.p4_look(rec, folds) == out
    rec["entries"] = [e for e in rec["entries"] if lk.window_of(e) == "after_us_close"]
    assert lk.p4_look(rec, folds) == out


@pytest.mark.parametrize("need", lk.P4_LOOKS)
def test_each_look_has_one_boundary(need) -> None:
    at = lk.P4_BOUNDS[need]
    assert lk.p4_passes(at, need) and not lk.p4_passes(at + 1e-6, need)
    assert not lk.p4_passes(float("nan"), need)


def _p_values(d: np.ndarray) -> np.ndarray:
    """lk.dm_one_sided's p-value for every row of ``d`` at once."""
    from scipy.stats import t as student

    n = d.shape[1]
    lag = int(4 * (n / 100) ** (2 / 9))
    c = d - d.mean(axis=1, keepdims=True)
    lrv = (c * c).sum(axis=1) / n
    for k in range(1, lag + 1):
        lrv += 2 * (1 - k / (lag + 1)) * (c[:, k:] * c[:, :-k]).sum(axis=1) / n
    stat = d.mean(axis=1) / np.sqrt(lrv / n) * math.sqrt((n - 1) / n)
    return student.sf(stat, n - 1)


def test_the_boundaries_spend_five_percent_on_days_that_depend_on_each_other() -> None:
    """Interpretation 6's law: normal days, each depending on the day before by 0.302, no edge."""
    from scipy.stats import norm

    rng, paths, phi = np.random.default_rng(42), 40_000, 0.302
    x = rng.standard_normal((paths, 150))
    for i in range(1, 150):
        x[:, i] = phi * x[:, i - 1] + math.sqrt(1 - phi**2) * x[:, i]
    for row in x[:20]:
        assert lk.dm_one_sided(row)["p"] == pytest.approx(_p_values(row[None])[0], rel=1e-9)
    passed = np.zeros(paths, dtype=bool)
    for n in lk.P4_LOOKS:
        passed |= _p_values(x[:, :n]) <= lk.P4_BOUNDS[n]
        spend = 2 * norm.sf(norm.isf(0.025) / math.sqrt(n / 150))
        noise = 4 * math.sqrt(spend * (1 - spend) / paths)
        assert abs(passed.mean() - spend) < noise, (n, passed.mean(), spend)


def test_only_the_three_looks_exist() -> None:
    rec, folds = p4_world(n_days=105)
    with pytest.raises(lk.TooEarlyError, match="the P4 look needs 150"):
        lk.p4_look(rec, folds, 150)
    assert lk.p4_look(rec, folds, 100)["windows"]["after_us_close"]["dm"]["n"] == 100
    for need in (20, 80):
        with pytest.raises(ValueError, match="no such P4 look"):
            lk.p4_look(rec, folds, need)


def test_the_look_tool_needs_an_explicit_look_choice() -> None:
    with pytest.raises(SystemExit):
        lk.main(["--out", "x.json"])
