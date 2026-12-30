"""scripts/check_new_data_reads.py: a test file off the measured list may not read the live data."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_new_data_reads as guard


def _record(tests: dict[str, list[str]], collect: dict[str, list[str]] | None = None) -> dict:
    return {
        "version": 1,
        "collect_reads": collect or {},
        "tests": {n: {"outcome": "passed", "data_reads": r} for n, r in tests.items()},
    }


def _run(tmp_path: Path, record: object, listed: str = "") -> int:
    rec, lst = tmp_path / "r.json", tmp_path / "listed.txt"
    rec.write_text(record if isinstance(record, str) else json.dumps(record), encoding="utf-8")
    lst.write_text(listed, encoding="utf-8")
    return guard.main([str(rec), "--listed", str(lst)])


def test_a_new_reader_fails_and_is_named(tmp_path, capsys):
    code = _run(tmp_path, _record({"tests/test_x.py::test_a[1]": ["data/prices.json"]}))
    assert code == 1
    assert "LIVE DATA READ by tests/test_x.py: data/prices.json" in capsys.readouterr().out


def test_a_read_while_the_file_is_imported_counts(tmp_path):
    rec = _record({"tests/test_y.py::t": []}, {"tests/test_x.py": ["data/forecast.json"]})
    assert _run(tmp_path, rec) == 1


def test_a_listed_file_and_a_clean_file_pass(tmp_path):
    rec = _record({"tests/test_x.py::t": ["data/prices.json"], "tests/test_y.py::t": []})
    assert _run(tmp_path, rec, "# why\ntests/test_x.py  # reads the prices\n") == 0


@pytest.mark.parametrize("path", ["data/events_calendar.json", "git:show abc:data/prices.json"])
def test_a_fixed_file_or_a_fixed_revision_is_not_live(tmp_path, path):
    assert _run(tmp_path, _record({"tests/test_x.py::t": [path]})) == 0


@pytest.mark.parametrize("bad", ["", "{", "[]", "{}", json.dumps(_record({}))])
def test_a_record_that_cannot_be_trusted_fails(tmp_path, bad):
    assert _run(tmp_path, bad) == 1


def test_a_missing_record_fails(tmp_path):
    assert guard.main([str(tmp_path / "none.json")]) == 1


def test_the_files_called_fixed_are_written_by_no_workflow():
    flows = "\n".join(
        p.read_text(encoding="utf-8") for p in (ROOT / ".github" / "workflows").glob("*.yml")
    )
    added = [line for line in flows.splitlines() if "git add" in line]
    assert added, "no `git add` line found: this check would pass on nothing"
    for name in guard.FIXED:
        assert not any(name in line for line in added), name


def test_the_step_is_wired_and_non_blocking():
    """New checks start non-blocking (.claude/CLAUDE.md); making it blocking is a separate, visible change."""
    flow = yaml.safe_load((ROOT / ".github/workflows/lint.yml").read_text(encoding="utf-8"))
    steps = flow["jobs"]["newest-allowed-versions"]["steps"]
    suite = next(s for s in steps if "tests/ -q" in s.get("run", ""))
    step = next(s for s in steps if "check_new_data_reads.py" in s.get("run", ""))
    assert steps.index(step) > steps.index(suite)
    assert step["continue-on-error"] is True
    assert step["if"] == "always()"
    assert suite["env"]["DATA_READS_OUT"] in step["run"]
    assert steps[-1]["id"] == "nonblocking_report"
