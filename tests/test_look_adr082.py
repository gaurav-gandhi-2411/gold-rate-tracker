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


def world(n_live: int = 16, n_retro: int = 40, seed: int = 42) -> tuple[dict, list[dict]]:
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
        assert out["bands"][name]["wilson_n_fixes"] == pytest.approx(list(lk.wilson(cov * 16, 16)))
    assert out["paired_days"] == 16 and out["paired_entries"] == 64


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


def test_no_workflow_runs_the_look() -> None:
    for wf in (ROOT / ".github" / "workflows").glob("*.yml"):
        assert "look_adr082" not in wf.read_text(encoding="utf-8"), wf.name
