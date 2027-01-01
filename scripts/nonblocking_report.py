"""Say out loud when a step that cannot stop the run has failed (GG, 2026-12-30).

GitHub shows a failed `continue-on-error` step as a success: the tick is green, and the API reports
`conclusion: success` too. test_silver_headless.js failed that way in several runs before anyone
opened a log. Two halves:

1. Last step of a job: `python scripts/nonblocking_report.py` with STEPS=${{ toJSON(steps) }}.
   One warning and one job-summary block per failed step (scripts/ops_log.py), and one ops-log line
   where the job may write (pass --file; pull-request jobs may not).
2. ci-health.yml, hourly: `python scripts/nonblocking_report.py --copy-from lint.yml` copies those
   warnings from the last hours' runs to the ops log, one line per step and day (its first copy wrote
   20 lines for two broken audits, 2026-12-30 20:13Z).

Only steps with an `id` are in the `steps` context: tests/test_nonblocking_visible.py fails when a
non-blocking step has none or its job does not end with this script.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta

import ops_log
import read_ops_log

SOURCE = "non-blocking"
SELF = "nonblocking_report"
COPY_HOURS = 6  # ci-health runs hourly but GitHub can skip hours; a step is copied once per day


def hidden_failures(steps: Mapping[str, Mapping[str, object]]) -> list[str]:
    """Ids of the steps that failed while the job carried on, in the job's order."""
    return [
        sid
        for sid, s in steps.items()
        if sid != SELF and s.get("outcome") == "failure" and s.get("conclusion") == "success"
    ]


def report(env: Mapping[str, str], to_file: bool, stream=None, gh=ops_log.run_gh) -> list[str]:
    out = sys.stdout if stream is None else stream
    failed = hidden_failures(json.loads(env["STEPS"]))
    job = env.get("GITHUB_JOB", "?")
    e = dict(env) if to_file else {**env, "OPS_LOG_NO_FILE": "1"}
    for sid in failed:
        ops_log.record(
            SOURCE,
            f"{job} / {sid} failed; the job did not",
            "This step cannot stop the run, so the tick is green. Its own log says why.",
            environ=e,
            stream=out,
            gh=gh,
        )
    print(f"non-blocking steps that failed: {', '.join(failed) or 'none'}", file=out)
    return failed


def copy(repo: str, workflow: str, now: datetime, env: Mapping[str, str]) -> int:
    """Copy this script's warnings from recent runs of `workflow` to the ops log; how many were new."""
    since = now - timedelta(hours=COPY_HOURS)
    found = read_ops_log.collect(repo, since, [workflow])
    got = ops_log.read_remote(repo)
    log = got[1] if got else ""
    new = 0
    for when, wf, message in found:
        if not message.startswith(f"{SOURCE}: "):
            continue
        title = message[len(SOURCE) + 2 :].split(" -- ", 1)[0]
        key = f"{title} ({wf} run of {when[:10]}"  # the day, not the run
        if key in log:
            continue
        line = f"{key}{when[10:]}Z)"
        ops_log.record(
            SOURCE, line, "The first of the day; copied from the run's warnings.", environ=env
        )
        log += "\n" + line
        new += 1
    print(f"copied {new} new line(s) from {workflow}")
    return new


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--file", action="store_true", help="also append to the ops-log file")
    ap.add_argument("--copy-from", metavar="WORKFLOW")
    a = ap.parse_args(argv)
    if a.copy_from:
        copy(os.environ["GITHUB_REPOSITORY"], a.copy_from, datetime.now(UTC), os.environ)
    else:
        report(os.environ, a.file)
    return 0


if __name__ == "__main__":
    sys.exit(main())
