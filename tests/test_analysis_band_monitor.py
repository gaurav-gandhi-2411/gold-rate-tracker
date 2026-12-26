"""The band monitor's simulation (scripts/analysis_band_monitor.py, ADR 082 Interpretation 3)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest
from ml import adr082_live as al
from ml import band_monitor as bm
from scripts import analysis_band_monitor as sim

from tests.test_adr082_effect_guard import NAMES

ROOT = Path(__file__).resolve().parent.parent


def _days(n: int = 60, seed: int = 42) -> dict[str, np.ndarray]:
    rng = np.random.default_rng(seed)
    return {
        "err": rng.normal(0, 0.01, n),
        "half": np.full(n, 0.0128),
        "rep": np.full(n, 0.015),
    }


def test_the_window_check_is_the_live_modules_rule() -> None:
    assert (
        al.BAND_DAYS,
        *al.BAND_COVERAGE,
        al.BAND_WIDTH_RATIO,
    ) == (sim.WINDOW, sim.COV_LO, sim.COV_HI, sim.WIDTH_RATIO)


@pytest.mark.parametrize("rep", [0.015, 0.01])
@pytest.mark.parametrize("misses", [0, 6, 13])
def test_a_batch_path_equals_the_live_rule_day_by_day(misses: int, rep: float) -> None:
    r = _days(50)
    r["rep"] = np.full(50, rep)
    r["err"] = np.where(np.arange(50) % 30 < misses, 0.03, 0.001)
    thr = 30.0
    rule = {**bm.BAND_LIVE_RULE, "coverage_threshold": thr}
    cov = width = window = -1
    for n in range(1, 51):
        days = [
            {"err": e, "half": h, "replaced_half": p}
            for e, h, p in zip(r["err"][:n], r["half"][:n], r["rep"][:n], strict=True)
        ]
        s = bm.status(days, rule)
        cov = n - 1 if cov < 0 and s["coverage_breach"] else cov
        width = n - 1 if width < 0 and s["width_breach"] else width
        folds = [
            {"pm1": 1 + d["err"], "pred": 1.0, "half_width": d["half"], "band": "E3c",
             "replaced_half_width": d["replaced_half"]}
            for d in days
        ]  # fmt: skip
        window = n - 1 if window < 0 and al.band_breach(folds)["breach"] else window
    hits = np.abs(r["err"]) <= r["half"]
    assert sim.first_coverage(hits[None, :], thr)[0] == cov
    assert sim.first_width(r["half"][None, :], r["rep"][None, :])[0] == width
    assert (width == 9) == (rep == 0.01)
    assert sim.first_window(hits[None, :], r["half"][None, :], r["rep"][None, :])[0] == window


def test_only_fixes_before_the_registration_are_used_and_the_last_slot_is_the_shown_one() -> None:
    def row(day: int, slot_h: int, e: float) -> dict:
        ft = datetime(2026, 12, day, 11, 30, tzinfo=UTC).timestamp()
        return {
            "fix": "PM", "pm0_date": "2026-12-01", "ft": ft, "t": ft - slot_h * 3600,
            "e": e, "wE": 0.01, "wR": 0.02,
        }  # fmt: skip

    rows = [row(11, 1, 0.2), row(11, 13, 0.1), row(14, 1, 9.0), {**row(11, 5, 7.0), "fix": "AM"}]
    recs = sim.records(rows, {"2026-12-01": {"half": 0.01, "pred": 0.0}})
    assert list(recs["E3c_first"]["err"]) == [0.1] and list(recs["R4c_last"]["err"]) == [0.2]
    assert recs["R4c_last"]["half"][0] == pytest.approx(0.02 * sim.K_PM)
    assert recs["E3c_last"]["rep"][0] == pytest.approx(0.01, rel=1e-3)
    assert datetime(2026, 12, 14, tzinfo=UTC) >= sim.DATA_CUTOFF


def test_the_simulation_never_names_the_forward_record() -> None:
    src = (ROOT / "scripts" / "analysis_band_monitor.py").read_text(encoding="utf-8")
    assert not NAMES.search(src) and "look_adr082" not in src


def test_a_small_run_is_complete_and_separates_a_bad_band(monkeypatch) -> None:
    monkeypatch.setattr(sim, "PATHS", 400)
    out = sim.simulate({"E3c_last": _days(120)})
    oc = out["operating_characteristics"]["E3c_last"]
    good = oc["rescaled_to_cover_80pct"]["monitor"]["rate_180d"]
    bad = oc["truly_covers_50pct"]["monitor"]["rate_180d"]
    assert good <= 0.06 and bad >= 0.95
    assert set(out["fresh_confirmation"]) and "ok" in out
