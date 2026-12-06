"""scripts/analysis_range_diagnosis.py: the range diagnosis (GG 2026-12-05/06, phase 2)."""

from __future__ import annotations

import importlib.util
import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

_SPEC = importlib.util.spec_from_file_location(
    "analysis_range_diagnosis",
    Path(__file__).resolve().parent.parent / "scripts" / "analysis_range_diagnosis.py",
)
assert _SPEC and _SPEC.loader
ard = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(ard)

START = datetime(2026, 8, 3, tzinfo=UTC)


def _folds(n: int = 90, seed: int = 42) -> list[dict]:
    """Deterministic synthetic folds: weekdays only, pm0 near 6000, errors ~ 1.4x the stated vol."""
    rng = np.random.default_rng(seed)
    out: list[dict] = []
    day, pm = START, 6000.0
    while len(out) < n:
        if day.weekday() < 5:
            vol = 0.008 + 0.002 * float(rng.random())
            ret = float(rng.normal(0, 0.002))
            err = float(rng.normal(0, 1.4 * vol))
            pm1 = pm * (float(np.exp(ret)) + err)
            out.append(
                {
                    "d0": day.date().isoformat(),
                    "pm0": pm,
                    "pm1": pm1,
                    "ret": ret,
                    "vol": vol,
                    "retro": len(out) < 30,
                }
            )
            pm = pm1
        day += timedelta(days=1)
    return out


def test_the_hit_column_equals_the_live_monitors_definition() -> None:
    folds = _folds()
    rows = ard.walk_forward_rows(folds)
    parity = ard.parity_with_live_monitor(folds, rows)
    assert parity["compared"] > 40 and parity["mismatches"] == 0


def test_wilson_fisher_and_binomial_known_values() -> None:
    lo, hi = ard.wilson(19, 31)
    assert (round(lo, 3), round(hi, 3)) == (0.438, 0.763)
    assert round(ard.fisher_two_sided(3, 1, 1, 3), 4) == 0.4857
    assert ard.fisher_two_sided(5, 0, 0, 5) < 0.01
    assert ard.binom_two_sided(5, 10) == pytest.approx(1.0)
    assert ard.binom_two_sided(0, 10) == pytest.approx(2 / 1024)


def test_after_close_delay_is_measured_from_2215_utc_and_missing_is_none() -> None:
    runs = [datetime(2026, 12, 4, 23, 45, tzinfo=UTC), datetime(2026, 12, 6, 1, 0, tzinfo=UTC)]
    assert ard.after_close_delay_min("2026-12-04", runs) == 90.0
    assert (
        ard.after_close_delay_min("2026-12-05", runs) == 165.0
    )  # 12-06 01:00 is 2 h 45 after 12-05 22:15
    assert (
        ard.after_close_delay_min("2026-12-03", runs) is None
    )  # next run is 25.5 h later: beyond 8 h


def test_group_stats_gives_no_rate_for_a_tiny_group() -> None:
    assert ard.group_stats([True, False])["rate"] is None
    assert ard.group_stats([True] * 4 + [False])["rate"] == pytest.approx(0.8)


def _report(folds: list[dict]) -> tuple[dict, str]:
    rows = ard.walk_forward_rows(folds)
    runs = [
        datetime.fromisoformat(r["d0"]).replace(tzinfo=UTC, hour=22 + (i % 2), minute=40)
        for i, r in enumerate(rows)
    ]
    rep = ard.diagnose(rows, runs, "2026-08-01")
    return rep, ard.render_markdown(rep, {"compared": 1, "mismatches": 0}, "test")


def test_the_report_carries_every_section_and_consistent_counts() -> None:
    rep, md = _report(_folds())
    assert rep["overall"]["n"] == rep["n"]
    assert rep["bias"]["above"] + rep["bias"]["below"] == rep["bias"]["misses"]
    assert rep["overall"]["hits"] + rep["bias"]["misses"] == rep["n"]
    h = rep["horizon"]
    assert h["weekday"]["n"] + h["weekend_or_holiday"]["n"] == rep["n"]
    assert (
        rep["late"]["timely"]["n"] + rep["late"]["late"]["n"]
        == rep["late"]["live_folds_with_cadence"]
    )
    for heading in (
        "## 1. Late forecasts",
        "## 2. Width",
        "## 3. Bias",
        "## 4. Horizon",
        "## 5. Volatility",
    ):
        assert heading in md


def test_no_absolute_price_or_raw_row_reaches_the_report() -> None:
    folds = _folds()
    rep, md = _report(folds)
    blob = json.dumps(rep) + md
    assert "pm0" not in blob and "pm1" not in blob
    stripped = re.sub(r"\d{4}-\d{2}-\d{2}", "", blob)  # dates are 4-digit runs; prices must not be
    # Every number's integer part stays below 1000: derived fractions, percentages, counts and minutes
    # qualify; a price near 6000 (with or without decimals) does not.
    big = [t for t in re.findall(r"\d+(?:\.\d+)?", stripped) if int(t.split(".")[0]) >= 1000]
    assert not big, big[:5]
    assert min(f["pm0"] for f in folds) > 1000  # the synthetic prices really are in that range


def test_a_late_run_group_is_split_by_the_threshold() -> None:
    folds = _folds()
    rows = ard.walk_forward_rows(folds)
    # every run 300 min after the close: all late
    runs = [
        datetime.fromisoformat(r["d0"]).replace(tzinfo=UTC, hour=22, minute=15)
        + timedelta(minutes=300)
        for r in rows
    ]
    rep = ard.diagnose(rows, runs, "2026-08-01")
    assert (
        rep["late"]["timely"]["n"] == 0
        and rep["late"]["late"]["n"] == rep["late"]["live_folds_with_cadence"]
    )


def test_the_cli_contract_matches_analysis_workflow(capsys: pytest.CaptureFixture[str]) -> None:
    assert ard.main(["--list-shards"]) == 0
    assert json.loads(capsys.readouterr().out) == ["main"]
    wf = (
        Path(__file__).resolve().parent.parent / ".github" / "workflows" / "analysis.yml"
    ).read_text(encoding="utf-8")
    assert "- range_diagnosis" in wf


def test_the_shard_and_aggregate_round_trip(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    (data / "nextfix_p3_oos.json").write_text(json.dumps({"folds": _folds()}), encoding="utf-8")
    (data / "run_cadence_log.jsonl").write_text(
        "\n".join(json.dumps({"timestamp": f"2026-08-{d:02d}T23:30:00.000Z"}) for d in range(3, 31))
        + "\nnot json\n",
        encoding="utf-8",
    )
    out = tmp_path / "out"
    assert (
        ard.main(
            ["--shard", "main", "--out", str(out), "--data-dir", str(data), "--since", "2026-08-01"]
        )
        == 0
    )
    assert (
        ard.main(
            ["--aggregate", str(out), "--out", str(tmp_path / "report.json"), "--run-ref", "t"]
        )
        == 0
    )
    rep = json.loads((tmp_path / "report.json").read_text())
    assert rep["parity"]["mismatches"] == 0 and "# Range diagnosis" in rep["markdown"]
