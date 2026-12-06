"""The one-line live range record in the daily job summary (GG 2026-12-06)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "gg_digest_range", Path(__file__).resolve().parent.parent / "scripts" / "gg_digest.py"
)
assert _SPEC and _SPEC.loader
gd = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(gd)


def _root(tmp_path: Path, monitor: object | None) -> Path:
    (tmp_path / "data").mkdir()
    nf: dict[str, object] = {"demotion": {"live_monitor": monitor}} if monitor is not None else {}
    (tmp_path / "data" / "forecast.json").write_text(json.dumps({"next_fix": nf}), encoding="utf-8")
    return tmp_path


def test_it_states_k_of_n_live_days_from_the_monitor(tmp_path: Path) -> None:
    root = _root(tmp_path, {"checked": True, "coverage_n_live": 31, "coverage_live": 19 / 31})
    assert gd.range_line(root) == "Range: the real rate stayed inside it on 19 of 31 live days."


@pytest.mark.parametrize(
    "monitor",
    [
        {"checked": True, "coverage_n_live": 9, "coverage_live": 0.5},  # below the floor
        {"checked": False, "coverage_n_live": 31, "coverage_live": 0.6},  # monitor did not run
        {"checked": True, "coverage_n_live": 31, "coverage_live": 1.2},  # out of range
        {"checked": True, "coverage_n_live": 31, "coverage_live": "0.6"},  # wrong type
        {"checked": True, "coverage_n_live": 31.5, "coverage_live": 0.6},  # not a whole count
        {"checked": True, "coverage_n_live": True, "coverage_live": 0.6},  # bool is not a count
        {"checked": True},  # fields missing
        None,  # no monitor at all
    ],
)
def test_without_a_trustworthy_record_it_says_so_and_gives_no_number(
    tmp_path: Path, monitor: object | None
) -> None:
    line = gd.range_line(_root(tmp_path, monitor))
    assert line == "Range: not enough live days yet to say how often it held."


def test_a_missing_forecast_file_is_the_not_available_line(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    assert gd.range_line(tmp_path) == "Range: not available right now."


def test_it_is_part_of_the_job_summary_lines() -> None:
    src = (Path(__file__).resolve().parent.parent / "scripts" / "gg_digest.py").read_text(
        encoding="utf-8"
    )
    assert "        range_line(root),\n" in src
