"""The "clean day" of the closeout count (docs/CLOSEOUT_PLAN.md, section 1b), measured from public facts.

    python scripts/clean_day.py --start 2026-12-01          # every complete UTC day from the start

Maintenance mode needs 14 clean days in a row (docs/CLOSEOUT_PLAN.md, section 1). This file is the one
place that says what "clean" means; the plan text and this file must say the same thing
(tests/test_clean_day.py pins the thresholds). The definition is fixed here and is never changed to
make a day pass.

A UTC day D is CLEAN when all five hold, judged after D has ended:

  C1 fresh   at no instant of D was the newest published forecast (``predicted_at`` in
             data/forecast.json) older than 9 h. 9 h is the live-freshness limit
             (scripts/live_freshness.py LIMITS_H["forecast"]); check-price runs every 3 h.
  C2 model   every forecast published in D has ``next_fix.active`` true (the live model was up).
  C3 runs    no ``Check Gold Price`` run created in D finished with failure or timed_out
             (a cancelled run is not a failure).
  C4 sync    no data-sync PR (head ``bot/data-sync``) was open longer than 2 h at any time that overlaps D
             (open time = created to merged or closed, or to now while still open).
  C5 master  no required check (REQUIRED_CHECKS) was red on master for more than 1 h at any time that
             overlaps D (red = from a failed check run on a master commit to the next successful run of
             the same check on master, or to now while still red). Added 2026-11-29 (GG), before the
             count started; never backdated.

What a clean day does NOT count against, on purpose: the laptop being off (the page falls back to the
IBJA-calibrated estimate and says so; a "Tanishq has not updated" page is the designed response), a
recovering ci-health incident, and warnings that only report (the integrity reference line). State items
(no Dependabot PR older than 7 days, dated checks recorded, FOR_GG lists only what GG must do) are checked
once at the declaration, not per day.

A day whose facts cannot be read is "unknown", never "clean": it stops the count from completing until it
is readable. Output goes to stdout and, when set, to $GITHUB_STEP_SUMMARY (the daily digest job); never to
ntfy (gold-price information only). Stdlib only. Always exits 0: a report, not a gate.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

FORECAST_LIMIT_H = 9.0  # = scripts/live_freshness.py LIMITS_H["forecast"]
DATA_PR_LIMIT_H = 2.0  # docs/CLOSEOUT_PLAN.md section 1, item 1
MASTER_RED_LIMIT_H = 1.0  # C5
# the required contexts of master's branch protection (tests pin this to check_required_checks_skippable)
REQUIRED_CHECKS = ("lint", "pwa-js", "scraper-dependency-guard")
DAYS_NEEDED = 14
MASTER_LOOKBACK_D = (
    7  # extra days of master history read so a red that began before the window closes
)
LOOKBACK_H = 48  # how far before the first day the forecast history is read
CHECK_PRICE_WORKFLOW = "check-price.yml"
DATA_PR_HEAD = "bot/data-sync"
FORECAST_PATH = "data/forecast.json"

GhFn = Callable[[list[str]], str]


@dataclass
class Facts:
    """Everything one evaluation reads. ``None`` for a list means it could not be read."""

    forecasts: list[tuple[datetime, bool]] | None  # (predicted_at, next_fix.active is True)
    runs: list[tuple[datetime, str]] | None  # (created_at, conclusion or "") of check-price
    data_prs: list[tuple[datetime, datetime | None]] | None  # (created, merged-or-closed or None)
    # (completed_at, context, conclusion) of the required check runs on master commits
    master_checks: list[tuple[datetime, str, str]] | None = None


@dataclass
class DayResult:
    day: date
    state: str  # "clean" | "not clean" | "unknown"
    reasons: list[str] = field(default_factory=list)


def _bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime(day.year, day.month, day.day, tzinfo=UTC)
    return start, start + timedelta(days=1)


def freshness_failures(
    forecasts: list[tuple[datetime, bool]], day: date, limit_h: float = FORECAST_LIMIT_H
) -> list[str]:
    """C1: instants of ``day`` at which the newest published forecast was older than ``limit_h``.

    The age grows until the next publication, so within each interval [p_i, p_next) the largest age
    inside the day is at min(p_next, end of day) - p_i; an interval that ends before the day starts is
    ignored, and the last forecast is judged up to the end of the day."""
    start, end = _bounds(day)
    times = sorted(t for t, _ in forecasts)
    out: list[str] = []
    for i, t0 in enumerate(times):
        t1 = times[i + 1] if i + 1 < len(times) else end
        if t1 <= start or t0 >= end:
            continue
        age_h = (min(t1, end) - t0).total_seconds() / 3600
        if age_h > limit_h:
            out.append(
                f"C1 forecast {age_h:.1f} h old (limit {limit_h:g} h) after "
                f"{t0.strftime('%m-%d %H:%MZ')}"
            )
    return out


def red_periods(
    checks: list[tuple[datetime, str, str]], now: datetime
) -> list[tuple[str, datetime, datetime]]:
    """(context, red_from, red_until) for each stretch in which a required check was red on master.

    A stretch opens at the first failed run after a green (or at the start) and closes at the next
    successful run of that context; still open means it runs to ``now``. Other conclusions (cancelled,
    skipped, neutral) neither open nor close a stretch."""
    out: list[tuple[str, datetime, datetime]] = []
    for ctx in REQUIRED_CHECKS:
        red_from: datetime | None = None
        for t, _c, conclusion in sorted(x for x in checks if x[1] == ctx):
            if conclusion in ("failure", "timed_out") and red_from is None:
                red_from = t
            elif conclusion == "success" and red_from is not None:
                out.append((ctx, red_from, t))
                red_from = None
        if red_from is not None:
            out.append((ctx, red_from, now))
    return out


def evaluate(day: date, facts: Facts, now: datetime) -> DayResult:
    """The verdict for one UTC day. A day not yet over, or with unreadable facts, is "unknown"."""
    start, end = _bounds(day)
    if now < end:
        return DayResult(day, "unknown", ["the day is not over yet"])
    if (
        facts.forecasts is None
        or facts.runs is None
        or facts.data_prs is None
        or (facts.master_checks is None)
    ):
        return DayResult(day, "unknown", ["a source could not be read"])
    reasons = freshness_failures(facts.forecasts, day)
    if not any(t <= start for t, _ in facts.forecasts):
        # the facts reach back LOOKBACK_H before the first day; none published in all that time
        # means the forecast was older than that at midnight, which is stale by any limit
        reasons.append(f"C1 no forecast published in the {LOOKBACK_H} h before the day began")
    paused = sum(1 for t, active in facts.forecasts if start <= t < end and not active)
    if paused:
        reasons.append(f"C2 model not active in {paused} forecast(s)")
    bad = sum(1 for t, c in facts.runs if start <= t < end and c in ("failure", "timed_out"))
    if bad:
        reasons.append(f"C3 {bad} check-price run(s) failed")
    for created, closed in facts.data_prs:
        stop = closed or now
        hours = (stop - created).total_seconds() / 3600
        if hours > DATA_PR_LIMIT_H and stop > start and created < end:
            reasons.append(
                f"C4 data-sync PR open {hours:.1f} h from {created.strftime('%m-%d %H:%MZ')}"
            )
    for ctx, red_from, red_until in red_periods(facts.master_checks, now):
        hours = (red_until - red_from).total_seconds() / 3600
        if hours > MASTER_RED_LIMIT_H and red_until > start and red_from < end:
            reasons.append(
                f"C5 {ctx} red on master {hours:.1f} h from {red_from.strftime('%m-%d %H:%MZ')}"
            )
    return DayResult(day, "not clean" if reasons else "clean", reasons)


def count_from(results: list[DayResult]) -> int:
    """Length of the trailing run of clean days (a failed day restarts the count; unknown stops it)."""
    n = 0
    for r in reversed(results):
        if r.state != "clean":
            break
        n += 1
    return n


# --- reading the facts -------------------------------------------------------------------------
def run_gh(args: list[str]) -> str:
    done = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise RuntimeError(done.stderr.strip()[:200] or f"gh exit {done.returncode}")
    return done.stdout


def _iso(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(UTC)


def read_facts(repo: str, since: datetime, until: datetime, gh: GhFn = run_gh) -> Facts:
    """Read every source for [since, until]. ``since`` should be at least 12 h before the first day so
    the forecast that was current at midnight is known."""
    cache: dict[str, tuple[datetime, bool] | None] = {}
    forecasts: list[tuple[datetime, bool]] | None
    try:
        shas = gh(
            [
                "api",
                f"repos/{repo}/commits?path={FORECAST_PATH}&since={since:%Y-%m-%dT%H:%M:%SZ}"
                f"&until={until:%Y-%m-%dT%H:%M:%SZ}&per_page=100",
                "--paginate",
                "--jq",
                ".[].sha",
            ]
        ).split()
        forecasts = []
        for sha in shas:
            if sha not in cache:
                body = json.loads(
                    gh(
                        [
                            "api",
                            "-H",
                            "Accept: application/vnd.github.raw",
                            f"repos/{repo}/contents/{FORECAST_PATH}?ref={sha}",
                        ]
                    )
                )
                nf = body.get("next_fix") or {}
                cache[sha] = (_iso(body["predicted_at"]), nf.get("active") is True)
            got = cache[sha]
            if got is not None:
                forecasts.append(got)
    except (RuntimeError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        forecasts = None
    runs: list[tuple[datetime, str]] | None
    try:
        rows = json.loads(
            gh(
                [
                    "run",
                    "list",
                    "--repo",
                    repo,
                    "--workflow",
                    CHECK_PRICE_WORKFLOW,
                    "--created",
                    f"{since:%Y-%m-%d}..{until:%Y-%m-%d}",
                    "--limit",
                    "1000",
                    "--json",
                    "createdAt,conclusion",
                ]
            )
        )
        runs = [(_iso(r["createdAt"]), r.get("conclusion") or "") for r in rows]
    except (RuntimeError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        runs = None
    data_prs: list[tuple[datetime, datetime | None]] | None
    try:
        rows = json.loads(
            gh(
                [
                    "pr",
                    "list",
                    "--repo",
                    repo,
                    "--state",
                    "all",
                    "--head",
                    DATA_PR_HEAD,
                    "--limit",
                    "1000",
                    "--json",
                    "createdAt,mergedAt,closedAt,isCrossRepository",
                ]
            )
        )
        # a fork PR that merely carries the branch name is not the repo's own data sync; a row that does
        # not say (the field missing) is kept, so an unknown PR can make a day unclean but never hide
        data_prs = [
            (
                _iso(r["createdAt"]),
                _iso(r["mergedAt"] or r["closedAt"]) if (r["mergedAt"] or r["closedAt"]) else None,
            )
            for r in rows
            if r.get("isCrossRepository") is not True
        ]
    except (RuntimeError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        data_prs = None
    master_checks: list[tuple[datetime, str, str]] | None
    try:
        master_checks = []
        since_c5 = since - timedelta(days=MASTER_LOOKBACK_D)
        shas = gh(
            [
                "api",
                f"repos/{repo}/commits?sha=master&since={since_c5:%Y-%m-%dT%H:%M:%SZ}"
                f"&until={until:%Y-%m-%dT%H:%M:%SZ}&per_page=100",
                "--paginate",
                "--jq",
                # Why the filter (2026-12-15): a `[skip ci]` head commit starts no push workflow, so it
                # has no check runs to be red; 493 of 649 master commits in a 3-week window were bot
                # data commits like that, and one check-runs call each pushed this step past its 4 min
                # limit in daily-digest.yml, leaving every day "unknown". Same answer, a quarter of
                # the calls. Every other commit is still read.
                '.[] | select(.commit.message | contains("[skip ci]") | not) | .sha',
            ]
        ).split()
        for sha in shas:
            lines = gh(
                [
                    "api",
                    f"repos/{repo}/commits/{sha}/check-runs?per_page=100",
                    "--jq",
                    '.check_runs[] | [.name, (.conclusion // ""), (.completed_at // "")] | @tsv',
                ]
            ).splitlines()
            for line in lines:
                name, conclusion, done = [*line.split("\t"), "", ""][:3]
                if name in REQUIRED_CHECKS and done:
                    master_checks.append((_iso(done), name, conclusion))
    except (RuntimeError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        master_checks = None
    return Facts(forecasts, runs, data_prs, master_checks)


def report(start: date, results: list[DayResult]) -> str:
    n = count_from(results)
    lines = [
        "### Clean-day count (docs/CLOSEOUT_PLAN.md section 1b)",
        "",
        f"Count started {start.isoformat()} (UTC days). **{n} of {DAYS_NEEDED} clean days in a row.**"
        + ("  COUNT COMPLETE." if n >= DAYS_NEEDED else ""),
        "",
        "| UTC day | Verdict | Why |",
        "|---|---|---|",
    ]
    for r in results[-DAYS_NEEDED - 7 :]:
        lines.append(f"| {r.day.isoformat()} | {r.state} | {'; '.join(r.reasons) or '-'} |")
    return "\n".join(lines) + "\n"


def run(
    start: date,
    now: datetime,
    repo: str,
    gh: GhFn = run_gh,
    out=None,
    summary_path: str = "",
) -> int:
    out = sys.stdout if out is None else out
    last = (now - timedelta(days=1)).date()
    if start > last:
        print(f"clean-day: count starts {start.isoformat()}; no complete day yet", file=out)
        return 0
    since = datetime(start.year, start.month, start.day, tzinfo=UTC) - timedelta(hours=LOOKBACK_H)
    facts = read_facts(repo, since, now, gh)
    results = []
    d = start
    while d <= last:
        results.append(evaluate(d, facts, now))
        d += timedelta(days=1)
    text = report(start, results)
    print(text, file=out)
    if summary_path:
        try:
            with Path(summary_path).open("a", encoding="utf-8") as fh:
                fh.write(text + "\n")
        except OSError:
            print("clean-day: could not write the job summary", file=out)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default=os.environ.get("CLEAN_COUNT_START", ""))
    args = ap.parse_args(argv)
    if not args.start:
        print("clean-day: no start date set (CLEAN_COUNT_START); the count has not started")
        return 0
    return run(
        date.fromisoformat(args.start),
        datetime.now(UTC),
        os.environ.get("GITHUB_REPOSITORY", ""),
        summary_path=os.environ.get("GITHUB_STEP_SUMMARY", ""),
    )


if __name__ == "__main__":
    sys.exit(main())
