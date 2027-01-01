"""A non-blocking step that fails must be visible: a warning, a job-summary block and an ops-log line."""

from __future__ import annotations

import io
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import nonblocking_report as nb

WORKFLOWS = ROOT / ".github" / "workflows"
# Not wired yet. This list may only shrink.
NOT_YET = {
    "scrape-tanishq-selfhosted.yml",  # a change to it needs a proof run on the laptop
}

# The required job's two soft steps check nothing: `scope` fails closed to the full suite, and the
# record only prints. tests/test_lint_data_only_switch.py pins that job's exact steps.
NOT_CHECKS = {("lint.yml", "lint")}


def _soft_jobs() -> list[tuple[str, str, list[dict]]]:
    out = []
    for f in sorted(WORKFLOWS.glob("*.y*ml")):
        for name, job in (yaml.safe_load(f.read_text(encoding="utf-8")).get("jobs") or {}).items():
            steps = job.get("steps", [])
            if job.get("continue-on-error") or any(s.get("continue-on-error") for s in steps):
                out.append((f.name, name, steps))
    return out


def test_every_non_blocking_step_is_reported() -> None:
    jobs = _soft_jobs()
    assert {"lint.yml", "check-price.yml"} <= {f for f, _, _ in jobs}, "the scan found too little"
    for f, job, steps in jobs:
        if f in NOT_YET or (f, job) in NOT_CHECKS:
            continue
        where = f"{f} / {job}"
        for s in steps:
            assert not s.get("continue-on-error") or s.get("id"), (
                f"{where}: '{s['name']}' has no id"
            )
        last = steps[-1]
        assert last.get("id") == nb.SELF and last.get("if") == "always()", (
            f"{where}: no last report"
        )
        assert last["env"]["STEPS"] == "${{ toJSON(steps) }}", where
        assert last.get("continue-on-error") is True, f"{where}: the report itself can fail the run"
        assert last["run"].startswith("python3 scripts/nonblocking_report.py"), where


def test_no_job_uses_a_step_id_twice() -> None:
    """GitHub refuses the whole workflow then: check-price would stop running."""
    for f in sorted(WORKFLOWS.glob("*.y*ml")):
        for name, job in (yaml.safe_load(f.read_text(encoding="utf-8")).get("jobs") or {}).items():
            ids = [s["id"] for s in job.get("steps", []) if s.get("id")]
            assert len(ids) == len(set(ids)), f"{f.name} / {name}: {sorted(ids)}"


def test_the_list_of_unwired_workflows_only_shrinks() -> None:
    soft = {f for f, _, _ in _soft_jobs()}
    done = {f for f, _, steps in _soft_jobs() if steps and steps[-1].get("id") == nb.SELF}
    assert soft - done >= NOT_YET, f"remove from NOT_YET: {sorted(NOT_YET - (soft - done))}"
    assert len(NOT_YET) <= 1


def _env(tmp_path: Path, steps: dict) -> dict[str, str]:
    return {
        "STEPS": json.dumps(steps),
        "GITHUB_JOB": "pwa-headless",
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary.md"),
    }


def test_a_hidden_failure_becomes_a_warning_and_a_summary_line(tmp_path) -> None:
    out = io.StringIO()
    steps = {
        "good": {"outcome": "success", "conclusion": "success"},
        "silver_headless": {"outcome": "failure", "conclusion": "success"},
        "red_already": {"outcome": "failure", "conclusion": "failure"},
        "off": {"outcome": "skipped", "conclusion": "skipped"},
        nb.SELF: {"outcome": "failure", "conclusion": "success"},
    }
    got = nb.report(_env(tmp_path, steps), to_file=False, stream=out)
    assert got == ["silver_headless"]
    text = out.getvalue()
    assert "::warning title=ops-alert::non-blocking: pwa-headless / silver_headless failed" in text
    assert text.count("::warning") == 1
    assert "silver_headless" in (tmp_path / "summary.md").read_text(encoding="utf-8")


def test_nothing_failed_writes_no_warning(tmp_path) -> None:
    out = io.StringIO()
    nb.report(_env(tmp_path, {"a": {"outcome": "success", "conclusion": "success"}}), False, out)
    assert out.getvalue() == "non-blocking steps that failed: none\n"
    assert not (tmp_path / "summary.md").exists()


def test_a_step_is_copied_to_the_ops_log_once_a_day(monkeypatch, tmp_path) -> None:
    log: list[str] = []
    rows = [
        ("2026-12-30 16:17", "lint.yml", "non-blocking: pwa-headless / silver_headless failed; the job did not -- x"),
        ("2026-12-30 16:20", "lint.yml", "ci-health: something else -- y"),
        ("2026-12-30 16:40", "lint.yml", "non-blocking: pwa-headless / silver_headless failed; the job did not -- x"),
        ("2026-12-30 16:40", "lint.yml", "non-blocking: pwa-js / other failed; the job did not -- x"),
        ("2026-12-31 00:10", "lint.yml", "non-blocking: pwa-headless / silver_headless failed; the job did not -- x"),
    ]  # fmt: skip
    monkeypatch.setattr(nb.read_ops_log, "collect", lambda *_a, **_k: rows)
    monkeypatch.setattr(nb.ops_log, "read_remote", lambda _repo: ("sha", "\n".join(log)))
    monkeypatch.setattr(nb.ops_log, "record", lambda _s, title, _b, environ: log.append(title))
    now = datetime(2026, 12, 30, 17, tzinfo=UTC)
    assert nb.copy("o/r", "lint.yml", now, {}) == 3
    assert nb.copy("o/r", "lint.yml", now, {}) == 0
    assert log == [
        "pwa-headless / silver_headless failed; the job did not (lint.yml run of 2026-12-30 16:17Z)",
        "pwa-js / other failed; the job did not (lint.yml run of 2026-12-30 16:40Z)",
        "pwa-headless / silver_headless failed; the job did not (lint.yml run of 2026-12-31 00:10Z)",
    ]


def test_an_unreadable_step_list_is_an_error_not_a_clean_report() -> None:
    with pytest.raises(json.JSONDecodeError):
        nb.report({"STEPS": ""}, to_file=False, stream=io.StringIO())
