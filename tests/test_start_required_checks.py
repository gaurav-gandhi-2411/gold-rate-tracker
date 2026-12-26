"""scripts/start_required_checks.sh: the required checks run on the exact commit, or the step fails."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "start_required_checks.sh"
BASH = shutil.which("bash")
SHA = "a" * 40

# A stand-in for gh. `misses/<workflow>` holds how many dispatches land on the wrong commit first;
# `runs/<workflow>` holds how many runs the commit has. Every dispatch is logged.
FAKE_GH = """#!/usr/bin/env bash
if [ "$1" = api ]; then
  [ -e "$STATE/api_down" ] && { echo "HTTP 502" >&2; exit 1; }
  wf=$(sed -E 's#.*/workflows/([^/]+)/runs.*#\\1#' <<<"$2")
  case "$2" in *head_sha=aaaaaaaa*) ;; *) echo "wrong commit asked: $2" >&2; exit 1 ;; esac
  cat "$STATE/runs/$wf"
  exit 0
fi
echo "$*" >> "$STATE/dispatched"
wf="$3"
left=$(cat "$STATE/misses/$wf")
if [ "$left" -gt 0 ]; then echo $((left - 1)) > "$STATE/misses/$wf"; else echo 1 > "$STATE/runs/$wf"; fi
"""

pytestmark = pytest.mark.skipif(BASH is None, reason="needs bash")


def _run(
    tmp_path: Path, *, lint_runs: int = 0, misses: int = 0, api_down: bool = False, sha: str = SHA
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    state = tmp_path / "state"
    for d in ("runs", "misses"):
        (state / d).mkdir(parents=True)
    (state / "runs/lint.yml").write_text(f"{lint_runs}\n", newline="\n")
    (state / "runs/scraper-dependency-guard.yml").write_text("0\n", newline="\n")
    (state / "misses/lint.yml").write_text(f"{misses}\n", newline="\n")
    (state / "misses/scraper-dependency-guard.yml").write_text("0\n", newline="\n")
    if api_down:
        (state / "api_down").touch()
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "gh").write_text(FAKE_GH, newline="\n")
    (bindir / "gh").chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}",
        "STATE": state.as_posix(),
        "GITHUB_REPOSITORY": "o/r",
        "CHECK_START_WAIT_S": "0",
    }
    out = subprocess.run(
        [BASH or "bash", str(SCRIPT), "dependabot/pip/ml/x", sha, "5001"],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    log = state / "dispatched"
    return out, log.read_text().splitlines() if log.exists() else []


def test_both_checks_are_started_once_on_a_head_without_runs(tmp_path: Path) -> None:
    out, sent = _run(tmp_path)
    assert out.returncode == 0, out.stderr
    assert [s.split()[2] for s in sent] == ["lint.yml", "scraper-dependency-guard.yml"]
    assert "-f pr=5001" in sent[1]


def test_a_dispatch_that_lands_on_the_old_commit_is_repeated(tmp_path: Path) -> None:
    out, sent = _run(tmp_path, misses=1)  # the 2026-12-21 race
    assert out.returncode == 0, out.stderr
    assert [s.split()[2] for s in sent].count("lint.yml") == 2


def test_a_head_that_already_has_its_run_is_left_alone(tmp_path: Path) -> None:
    out, sent = _run(tmp_path, lint_runs=1)
    assert out.returncode == 0, out.stderr
    assert not [s for s in sent if "lint.yml" in s]


def test_three_misses_fail_the_step_and_name_the_pr(tmp_path: Path) -> None:
    out, sent = _run(tmp_path, misses=9)
    assert out.returncode != 0
    assert len(sent) == 3 and "#5001" in out.stdout


def test_an_unreadable_api_or_a_bad_commit_fails_without_dispatching(tmp_path: Path) -> None:
    out, sent = _run(tmp_path, api_down=True)
    assert out.returncode != 0 and not sent
    (tmp_path / "b").mkdir()
    out, sent = _run(tmp_path / "b", sha="abc")
    assert out.returncode != 0 and not sent


def test_the_workflow_uses_it_after_a_push_and_after_nothing_to_do_from_the_trusted_checkout() -> (
    None
):
    wf = yaml.safe_load(
        (ROOT / ".github/workflows/dependabot-lock-refresh.yml").read_text(encoding="utf-8")
    )
    steps = wf["jobs"]["refresh"]["steps"]
    names = [s.get("name", "") for s in steps]
    i = names.index("Make sure the required checks run on this exact commit")
    assert i > names.index("Push the refreshed lock")
    assert "base/scripts/start_required_checks.sh" in steps[i]["run"]
    assert "changed" not in steps[i]["if"] and "behind != 'true'" in steps[i]["if"]
    assert "action_required" in SCRIPT.read_text(encoding="utf-8")
    assert not [s for s in steps if "gh workflow run" in s.get("run", "")]
