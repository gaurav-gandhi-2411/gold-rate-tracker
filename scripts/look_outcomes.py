"""One plain line per dated model look that was taken since the last daily note, for the note itself.

    python scripts/look_outcomes.py --since 2026-11-29T14:32:00Z --out "$RUNNER_TEMP/looks.txt"

scripts/dated_look_record.py (ADR 076, 077) and scripts/adr082_look_run.py write ONE ops-log line per taken look:
source "dated-looks", title "look taken: adr<NNN>:<window>", body "<window>: <verdict>; <numbers>".
This reads those lines and turns each one that is newer than ``--since`` (the previous digest's start;
empty or unreadable means the last 36 h, so a look is repeated at worst, never missed) into one plain
sentence for the daily note (GG decision 2026-11-29: a taken look's verdict reaches his phone in one line).
A look is therefore in exactly one note unless two notes fall within the same window. Nothing is
written anywhere; an unreadable ops log yields no line and exit 0 (a note is never held back).
The sentence carries the verdict only. The numbers stay in the ops log and the look run's report.

Before ADR 082's looks it also adds one line of COUNTS (GG, 2026-12-27): how many of the days each test
needs have been logged. The record is encrypted and this job cannot read it, so the counts come from the
public log of the last finished ``adr082-look.yml`` run, which prints nothing else before a look. A test whose look
is taken drops out of the line. ADR 088's silver forecast gets the same line, from the last ``shadow-088.yml`` run
(GG, 2026-12-29): that job logs counts and nothing else. So does ADR 090's ``shadow-090.yml`` (GG, 2026-12-31).
Stdlib plus two modules of scripts/.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import ops_log
from check_scraper_dependency_change import ESCAPE_FLAG, ESCAPE_REFUSAL

SOURCE = "dated-looks"  # = scripts/dated_look_record.py SOURCE
DEFAULT_WINDOW_H = 36
MAX_LINES = 3
TITLE = re.compile(
    r"^look taken: adr(\d{3}):(after_morning_rate|after_afternoon_rate|w2_range|bands|p4-(?:60|100|150))$"
)
WORD = {
    "after_morning_rate": "morning",
    "after_afternoon_rate": "afternoon",
    "w2_range": "W2 range",
    "bands": "narrower range",
    **{f"p4-{n}": f"P4 forecast, {n} days" for n in (60, 100, 150)},
}
READS = (
    "w2_range",
    "bands",
    "p4-60",
    "p4-100",
    "p4-150",
)  # a read of its own, not one window of a model
MAX_VERDICT = 140
MAX_VERDICT_082 = 240  # ADR 082's sentence carries its measured numbers (GG, 2026-12-27)
LOOK_RUNS = "actions/workflows/{}/runs?status=completed&branch=master&per_page=1"
COUNT_WORKFLOWS = ("adr082-look.yml", "shadow-088.yml", "shadow-090.yml")
COUNTS_CALL_TIMEOUT_S = 15.0  # three calls a workflow; the digest job has 8 minutes in all
# exactly what scripts/adr082_look_run.py prints before a look; anything else gives no line
BANDS_COUNT = re.compile(
    r"adr082-look: bands: counts only, ([0-9]{1,3}) paired days; the look needs ([0-9]{1,3})\s*$",
    re.M,
)
P4_COUNT = re.compile(
    r"adr082-look: p4: counts only, ((?:after_(?:us_close|morning_rate): [0-9]{1,3} paired days(?:, )?){1,2})"
    r"; the P4 look needs ([0-9]{1,3}) in every tested window\s*$",
    re.M,
)
# exactly what the ADR 088 writer logs (its count_summary, as JSON)
SILVER_COUNT = re.compile(
    r'ADR 088 shadow: \{"entries": [0-9]{1,4}, "dates": ([0-9]{1,3}), "needed": ([0-9]{1,3}), "skipped": '
)
# exactly what the ADR 090 writer logs (its count_summary, as JSON)
SHOP_COUNT = re.compile(
    r'ADR 090 shadow: \{"targets": [0-9]{1,5}, "days": ([0-9]{1,3}), "needed": ([0-9]{1,3}), '
    r'"episodes": ([0-9]{1,3}), "episodes_needed": ([0-9]{1,3}), "skipped": '
)
IST = timezone(timedelta(hours=5, minutes=30))
COUNTS_MAX_AGE = timedelta(days=4)  # older counts would mislead more than no line


def _ts(value: str) -> datetime | None:
    try:
        t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def verdict_of(body: str, window: str, limit: int = MAX_VERDICT) -> str:
    """The verdict phrase of an ops-log body "<window>: <verdict>; <numbers>"."""
    text = body[len(window) + 2 :] if body.startswith(f"{window}: ") else body
    text = text.split(";", 1)[0].strip().rstrip(".")
    return text[:limit] or "no verdict recorded"


def lines_since(ops_text: str, since: datetime | None, now: datetime) -> list[str]:
    floor = since if since is not None else now - timedelta(hours=DEFAULT_WINDOW_H)
    out: list[tuple[datetime, str]] = []
    for raw in ops_text.splitlines():
        try:
            e = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(e, dict) or e.get("source") != SOURCE:
            continue
        m = TITLE.match(str(e.get("title", "")))
        t = _ts(str(e.get("ts", "")))
        if not m or t is None or t <= floor or t > now + timedelta(minutes=5):
            continue
        adr, window = m.groups()
        where = f"{WORD[window]} read" if window in READS else f"{WORD[window]} window"
        limit = MAX_VERDICT_082 if adr == "082" else MAX_VERDICT
        out.append(
            (
                t,
                f"Model look taken (ADR {adr}, {where}): "
                f"{verdict_of(str(e.get('body', '')), window, limit)}. Details are in the ops log.",
            )
        )
    # a write that lands but reports an error is retried, which leaves the same entry twice
    return [line for _, line in sorted(set(out))][:MAX_LINES]


def counts_line(log: str, taken: datetime, now: datetime) -> str | None:
    """One line with the days logged so far, from a look run's log; None when there is nothing to say."""
    if not timedelta(0) <= now - taken <= COUNTS_MAX_AGE:
        return None
    parts = []
    if m := BANDS_COUNT.search(log):
        parts.append(f"narrower range {m[1]} of {m[2]} days")
    if m := P4_COUNT.search(log):  # it lists the windows still short; the lower one counts
        low = min(int(n) for n in re.findall(r": ([0-9]{1,3}) paired", m[1]))
        parts.append(f"P4 forecast {low} of {m[2]} days")
    if m := SILVER_COUNT.search(log):
        parts.append(f"silver forecast {m[1]} of {m[2]} days")
    if m := SHOP_COUNT.search(log):
        parts.append(
            f"shop price while the laptop is off {m[1]} of {m[2]} days, {m[3]} of {m[4]} real gaps"
        )
    if not parts:
        return None
    ist = taken.astimezone(IST)
    day = f"{ist.day} {ist:%b}"
    return f"Tests not finished yet (day counts only, as of {day}): {', '.join(parts)}."


def read_counts(repo: str, now: datetime, workflow: str = COUNT_WORKFLOWS[0]) -> str | None:
    """The counts line from the workflow's last finished run, or None. Never raises: a note is never held back.

    A failed run counts as the last one: it may have taken one of the looks, and an older run's log would
    still list that test as unfinished. Why there is no line is printed (GitHub's own error text), since
    2026-12-28 it was missing with nothing in the job log to say so.
    """

    def gh(path: str) -> tuple[int, str, str]:
        call = [f"repos/{repo}/{path}"]
        rc, out, err = ops_log.run_gh(call, timeout=COUNTS_CALL_TIMEOUT_S)
        if rc != 0 and ESCAPE_REFUSAL in err:
            # A job log carries colour codes, and the gh on GitHub's runners refuses to print them
            # unless told to. The log is only searched for plain text.
            rc, out, err = ops_log.run_gh([*call, ESCAPE_FLAG], timeout=COUNTS_CALL_TIMEOUT_S)
        if rc != 0:
            print(f"look-outcomes: {path.split('?')[0]}: {ops_log.one_line(err)[:200]}")
        return rc, out, err

    try:
        rc, out, _ = gh(LOOK_RUNS.format(workflow))
        run = json.loads(out)["workflow_runs"][0] if rc == 0 else None
        taken = _ts(str(run["created_at"])) if run else None
        if run is None or taken is None:
            return None
        rc, out, _ = gh(f"actions/runs/{int(run['id'])}/jobs")
        job = json.loads(out)["jobs"][0] if rc == 0 else None
        if job is None:
            return None
        rc, log, _ = gh(f"actions/jobs/{int(job['id'])}/logs")
        return counts_line(log, taken, now) if rc == 0 else None
    except (ValueError, KeyError, IndexError, TypeError, OverflowError) as exc:
        print(f"look-outcomes: unexpected answer from GitHub ({type(exc).__name__})")
        return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="", help="ISO time of the previous note; empty = last 36 h")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--now", help="ISO time instead of the clock (tests)")
    args = ap.parse_args(argv)
    now = _ts(args.now) if args.now else datetime.now(UTC)
    assert now is not None
    since = _ts(args.since) if args.since else None
    args.out.write_text("", encoding="utf-8", newline="\n")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    try:
        got = ops_log.read_remote(repo) if repo else None
    except ops_log.OpsLogWriteError as exc:
        print(f"look-outcomes: ops log unreadable ({exc}); no look line in this note")
        got = None
    lines = lines_since(got[1] if got else "", since, now)
    # the outcomes are on disk before the counts are asked for, so a slow answer cannot lose them
    args.out.write_text("".join(f"{ln}\n" for ln in lines), encoding="utf-8", newline="\n")
    for workflow in COUNT_WORKFLOWS if repo else ():
        counts = read_counts(repo, now, workflow)
        print(f"look-outcomes: counts line from {workflow}: {counts or 'none'}")
        if counts:
            lines.append(counts)
    args.out.write_text("".join(f"{ln}\n" for ln in lines), encoding="utf-8", newline="\n")
    print(f"look-outcomes: {len(lines)} line(s), looks since {since or 'the last 36 h'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
