"""The daily digest is sent at most once per 12 h window, not once per UTC day (2026-11-29).

On 2026-11-23/24 the digest went out at 22:42Z and again at 01:48Z (a delayed cron run of the previous
day's job landing on the next UTC day); the real 11-24 evening digest was then skipped as "already ran
today". These tests run the REAL shell text of the guard step (daily-digest.yml) and of the starter step
(check-price.yml) against a stub `gh` that holds a timeline of real run times, with the clock pinned by
DIGEST_NOW.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
BASH = shutil.which("bash")
pytestmark = pytest.mark.skipif(BASH is None, reason="bash not available")

STUB = """#!/usr/bin/env bash
# stub gh: `gh api <url>` prints how many STUB_RUNS were created at or after the created=>= bound
if [ "$1" = "workflow" ]; then echo "$*" >> "$STUB_LOG"; exit 0; fi
url="$2"
case "$url" in *monday-push*) echo 1; exit 0;; esac
case "$url" in *"created=>="*) ;; *) echo "NO-WINDOW $url" >> "$STUB_LOG"; echo 0; exit 0;; esac
since="${url#*created=>=}"; since="${since%%&*}"
echo "$since" >> "$STUB_LOG"
n=0
for t in ${STUB_RUNS//,/ }; do
  if [[ "$t" > "$since" || "$t" == "$since" ]]; then n=$((n+1)); fi
done
echo "$n"
"""


def _step(path: str, startswith: str) -> str:
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / path).read_text(encoding="utf-8"))
    for job in wf["jobs"].values():
        for s in job["steps"]:
            if s.get("name", "").startswith(startswith):
                return s["run"]
    raise AssertionError(f"no step {startswith!r} in {path}")


def _run(text: str, tmp_path: Path, now: str, runs: list[str]) -> tuple[str, str, str]:
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    stub = bindir / "gh"
    stub.write_text(STUB, encoding="utf-8", newline="\n")
    stub.chmod(0o755)
    out, log = tmp_path / "out.txt", tmp_path / "log.txt"
    out.write_text("", encoding="utf-8")
    log.write_text("", encoding="utf-8")
    env = {
        **os.environ,
        "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}",
        "GITHUB_REPOSITORY": "o/r",
        "GITHUB_RUN_ID": "1",
        "GITHUB_OUTPUT": str(out),
        "GITHUB_WORKSPACE": str(ROOT),
        "DIGEST_NOW": now,
        "STUB_RUNS": ",".join(runs),
        "STUB_LOG": str(log),
        "CI_RETRY_ATTEMPTS": "1",
    }
    done = subprocess.run(
        [BASH, "-c", text],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return out.read_text(encoding="utf-8"), log.read_text(encoding="utf-8"), done.stdout


def _guard(tmp_path: Path, now: str, runs: list[str]) -> bool:
    out, _log, _stdout = _run(_step("daily-digest.yml", "Already sent"), tmp_path, now, runs)
    assert ("send=true" in out) != ("send=false" in out)
    return "send=true" in out


def _starts(tmp_path: Path, now: str, runs: list[str]) -> bool:
    text = _step("check-price.yml", "Start GG's daily digest").replace(
        "HM=$(date -u +%H%M)", "HM=1500"
    )
    _out, log, _stdout = _run(text, tmp_path, now, runs)
    return "workflow run daily-digest.yml" in log


def test_the_late_cron_run_three_hours_after_a_send_is_blocked(tmp_path: Path) -> None:
    # 11-23 22:42Z sent; the delayed cron run arrives 11-24 01:48Z (next UTC day): must NOT send
    assert not _guard(tmp_path, "2026-11-24T01:48:38Z", ["2026-11-23T22:42:54Z"])


def test_the_next_evening_digest_is_not_blocked_by_a_late_one_the_night_before(
    tmp_path: Path,
) -> None:
    # 22:42Z send, the 01:48Z run was blocked (a success that sent nothing); at 14:30Z the next day the
    # window (02:30Z..) holds neither, so the real evening digest goes out (15.8 h after the last send)
    runs = ["2026-11-23T22:42:54Z", "2026-11-24T01:48:38Z"]
    assert _guard(tmp_path, "2026-11-24T14:30:00Z", runs)
    assert _starts(tmp_path, "2026-11-24T14:30:00Z", runs)


def test_a_normal_day_sends_once_and_the_late_cron_does_not_repeat_it(tmp_path: Path) -> None:
    assert _guard(tmp_path, "2026-11-27T14:48:00Z", ["2026-11-26T23:11:45Z"])
    assert not _guard(tmp_path, "2026-11-27T22:51:58Z", ["2026-11-27T14:48:07Z"])
    assert not _starts(tmp_path, "2026-11-27T17:00:00Z", ["2026-11-27T14:48:07Z"])


def test_the_window_edge_is_twelve_hours(tmp_path: Path) -> None:
    assert not _guard(tmp_path, "2026-11-27T02:48:00Z", ["2026-11-26T14:48:07Z"])  # 11.99 h
    assert _guard(tmp_path, "2026-11-27T03:00:00Z", ["2026-11-26T14:48:07Z"])  # 12.2 h


def test_the_window_bound_sent_to_github_is_now_minus_twelve_hours(tmp_path: Path) -> None:
    _out, log, _stdout = _run(
        _step("daily-digest.yml", "Already sent"), tmp_path, "2026-11-24T01:48:38Z", []
    )
    assert "2026-11-23T13:48:38Z" in log


def test_the_digest_send_and_the_monday_push_are_otherwise_unchanged() -> None:
    wf = yaml.safe_load(
        (ROOT / ".github" / "workflows" / "daily-digest.yml").read_text(encoding="utf-8")
    )
    steps = wf["jobs"]["digest"]["steps"]
    guard = next(s for s in steps if s.get("id") == "guard")
    assert "status=success" in guard["run"] and "GITHUB_RUN_ID" in guard["run"]
    send = next(s for s in steps if "Send the gold-price note" in s.get("name", ""))
    assert send["if"] == "steps.guard.outputs.send == 'true'"
    check_price = (ROOT / ".github" / "workflows" / "check-price.yml").read_text(encoding="utf-8")
    assert 'start_if_not_run_today daily-digest.yml ">=${SINCE12}"' in check_price
    assert (
        "start_if_not_run_today monday-push.yml;" in check_price
    )  # the weekly one keeps its UTC day
