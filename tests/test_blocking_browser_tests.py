"""Which browser tests fail the pwa-headless job, and which only report (CLAUDE.md: 5 clean real runs over 24 h first)."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
REPORT_ONLY = {"silver_steady_headless", "no_live_data", "nonblocking_report"}


def test_only_the_new_checks_are_report_only() -> None:
    lint = yaml.safe_load((ROOT / ".github/workflows/lint.yml").read_text(encoding="utf-8"))
    steps = lint["jobs"]["pwa-headless"]["steps"]
    soft = {s.get("id", s.get("name")) for s in steps if s.get("continue-on-error")}
    assert soft == REPORT_ONLY
    run = " ".join(s.get("run", "") for s in steps)
    for test in (ROOT / "tests").glob("test_*_headless.js"):
        assert f"node tests/{test.name}" in run, f"{test.name} is not run by pwa-headless"
