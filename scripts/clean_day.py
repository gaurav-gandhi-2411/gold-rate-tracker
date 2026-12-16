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
is readable. Output goes to stdout and, when set, to $GITHUB_STEP_SUMMARY (the daily digest job). The
table never goes to ntfy (gold-price information only), with one exception GG asked for (2026-12-17):
when the count was NOT measured, one plain line saying so and why goes into the daily note
(``--note-line``, run by a later step that reads $CLEAN_DAY_STATUS and this step's outcome, so even a
killed step is reported). Stdlib only. Always exits 0: a report, not a gate.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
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
# Reading limits (2026-12-17). One killed `gh` call used to turn every day "unknown", and the serial
# reads overran daily-digest.yml's 4 min step limit (12-13 to 12-16), so the count was never measured.
GH_ATTEMPTS = (
    3  # each call is tried up to 3 times (2 s, then 4 s apart) before its source is unread
)
READ_BUDGET_S = 170.0  # stop reading before the 240 s step limit kills the job, and say so
# Reads in parallel. 12 tripped GitHub's per-minute limit in local runs on 12-16; 6 did not.
READ_WORKERS = 6
# A full read is ~850 calls (12-16), too close to the Actions token's 1000/h. Past answers never change
# (the forecast file at a commit; a settled commit's check runs), so daily-digest.yml keeps them between
# runs with actions/cache ($CLEAN_DAY_CACHE) and a run reads only what is new. No cache: a full read.
CACHE_SETTLE_H = 48
CACHE_VERSION = 1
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
    # why a source is None: {"forecasts": "time budget of 170 s ran out", ...}
    errors: dict[str, str] = field(default_factory=dict)


class BudgetExceededError(RuntimeError):
    """The reading time budget ran out; the source being read is reported unread."""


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
        why = "; ".join(f"{k}: {v}" for k, v in sorted(facts.errors.items()))
        return DayResult(
            day, "unknown", ["a source could not be read" + (f" ({why})" if why else "")]
        )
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


def guarded(
    gh: GhFn,
    budget_s: float = READ_BUDGET_S,
    attempts: int = GH_ATTEMPTS,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> GhFn:
    """``gh`` with retries and one shared time budget. A call that still fails after ``attempts`` tries
    raises its last error; once the budget is spent every call raises BudgetExceededError, so the source
    being read is reported unread (never guessed) and the step ends before its time limit."""
    deadline = clock() + budget_s

    def call(args: list[str]) -> str:
        last: Exception | None = None
        for k in range(attempts):
            if clock() >= deadline:
                raise BudgetExceededError(f"time budget of {budget_s:.0f} s ran out")
            try:
                return gh(args)
            except (RuntimeError, subprocess.SubprocessError) as exc:
                if isinstance(exc, BudgetExceededError):
                    raise
                last = exc
                if k + 1 < attempts:
                    sleep(2.0 * (k + 1))
        raise RuntimeError(f"failed {attempts} times: {last}"[:200])

    return call


def _pmap(fn: Callable[[str], object], items: list[str]) -> list:
    """``fn`` over ``items`` in READ_WORKERS threads, results in input order. Every item is run even
    when one fails (the cache keeps each read as it lands); then the first error, in input order,
    raises. Not ``pool.map``: its iterator cancels the reads not yet started once one raises, which
    made how much got kept depend on thread timing."""
    with ThreadPoolExecutor(max_workers=READ_WORKERS) as pool:
        futures = [pool.submit(fn, x) for x in items]
    for f in futures:  # all done: leaving the with block waited for them
        if f.exception() is not None:
            raise f.exception()  # type: ignore[misc]
    return [f.result() for f in futures]


def _err(exc: Exception) -> str:
    # one line: the reason can end up in GG's note, and gh stderr may span lines
    return " ".join((str(exc) or type(exc).__name__).split())[:160]


def _iso(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(UTC)


def read_facts(
    repo: str, since: datetime, until: datetime, gh: GhFn = run_gh, cache: dict | None = None
) -> Facts:
    """Read every source for [since, until]. ``since`` should be at least 12 h before the first day so
    the forecast that was current at midnight is known. ``cache`` (updated in place) holds answers
    that cannot change; None reads everything."""
    errors: dict[str, str] = {}

    def one_forecast(sha: str) -> tuple[datetime, bool]:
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
        return (_iso(body["predicted_at"]), nf.get("active") is True)

    fc_cache: dict = cache.setdefault("forecasts", {}) if cache is not None else {}
    forecasts: list[tuple[datetime, bool]] | None
    try:
        shas = list(
            dict.fromkeys(
                gh(
                    [
                        "api",
                        f"repos/{repo}/commits?path={FORECAST_PATH}"
                        f"&since={since:%Y-%m-%dT%H:%M:%SZ}"
                        f"&until={until:%Y-%m-%dT%H:%M:%SZ}&per_page=100",
                        "--paginate",
                        "--jq",
                        ".[].sha",
                    ]
                ).split()
            )
        )

        def keep_forecast(sha: str) -> None:
            got = one_forecast(sha)
            # a file at a commit never changes; kept as each read lands, so reads that succeeded
            # before a failed one or a spent budget are not lost (the pool still finishes them all)
            fc_cache[sha] = [got[0].isoformat(), got[1]]

        _pmap(keep_forecast, [s for s in shas if s not in fc_cache])
        forecasts = [(_iso(fc_cache[s][0]), fc_cache[s][1] is True) for s in shas]
        if cache is not None:  # keep only what this window still lists
            cache["forecasts"] = {s: fc_cache[s] for s in shas}
    except (RuntimeError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        forecasts, errors["forecasts"] = None, _err(exc)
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
    except (RuntimeError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        runs, errors["runs"] = None, _err(exc)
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
    except (RuntimeError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        data_prs, errors["data_prs"] = None, _err(exc)
    ck_cache: dict = cache.setdefault("checks", {}) if cache is not None else {}
    master_checks: list[tuple[datetime, str, str]] | None
    try:
        master_checks = []
        since_c5 = since - timedelta(days=MASTER_LOOKBACK_D)
        listed = gh(
            [
                "api",
                f"repos/{repo}/commits?sha=master&since={since_c5:%Y-%m-%dT%H:%M:%SZ}"
                f"&until={until:%Y-%m-%dT%H:%M:%SZ}&per_page=100",
                "--paginate",
                "--jq",
                # Every commit is read, `[skip ci]` ones included. Skipping them was tried (2026-12-15)
                # and disproved on 2026-12-17: across all 703 master commits from 11-22, the 537
                # `[skip ci]` ones carried 44 completed required check runs, so a skip could hide a red
                # check. The cache below is what keeps the call count down instead.
                ".[] | [.sha, .commit.committer.date] | @tsv",
            ]
        ).splitlines()
        dated = [(p[0], p[1] if len(p) > 1 else "") for p in (x.split("\t") for x in listed if x)]

        def one_commit(sha: str) -> list[str]:
            return gh(
                [
                    "api",
                    f"repos/{repo}/commits/{sha}/check-runs?per_page=100",
                    "--jq",
                    '.check_runs[] | [.name, (.conclusion // ""), (.completed_at // "")] | @tsv',
                ]
            ).splitlines()

        committed = dict(dated)
        fetched: dict[str, list[str]] = {}

        def keep_commit(sha: str) -> None:
            lines = one_commit(sha)
            fetched[sha] = lines
            if _settled(committed[sha], lines, until):  # kept as it lands, like keep_forecast
                ck_cache[sha] = lines

        _pmap(keep_commit, [s for s, _ in dated if s not in ck_cache])
        for sha, _ in dated:
            for line in fetched[sha] if sha in fetched else ck_cache[sha]:
                name, conclusion, done = [*line.split("\t"), "", ""][:3]
                if name in REQUIRED_CHECKS and done:
                    master_checks.append((_iso(done), name, conclusion))
        if cache is not None:
            cache["checks"] = {s: ck_cache[s] for s, _ in dated if s in ck_cache}
    except (RuntimeError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        master_checks, errors["master_checks"] = None, _err(exc)
    return Facts(forecasts, runs, data_prs, master_checks, errors)


def _settled(committed: str, lines: list[str], now: datetime) -> bool:
    """A commit's check runs may be cached once they cannot change: the commit is older than
    CACHE_SETTLE_H and every one of its check runs has completed (a run still going, or a commit too
    new for a re-run to be ruled out, is read again next time)."""
    try:
        old = now - _iso(committed) > timedelta(hours=CACHE_SETTLE_H)
    except ValueError:
        return False
    return old and all(len(x.split("\t")) >= 3 and x.split("\t")[2] for x in lines)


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
    status_path: str = "",
    cache_path: str = "",
) -> int:
    out = sys.stdout if out is None else out
    last = (now - timedelta(days=1)).date()
    if start > last:
        print(f"clean-day: count starts {start.isoformat()}; no complete day yet", file=out)
        write_status(status_path, {"measured": True, "count": 0, "reason": None})
        return 0
    # Only the last DAYS_NEEDED complete days are read and judged: the count is the trailing run of clean
    # days and completes at DAYS_NEEDED, so an older day can never change it. Reading from `start` made
    # the work grow every day (154 s on 12-16 for 16 days, against a 170 s budget).
    first = max(start, last - timedelta(days=DAYS_NEEDED - 1))
    since = datetime(first.year, first.month, first.day, tzinfo=UTC) - timedelta(hours=LOOKBACK_H)
    cache = load_cache(cache_path)
    try:
        facts = read_facts(repo, since, now, gh, cache=cache)
    finally:  # an unexpected error still keeps the reads that landed (a hard kill does not)
        save_cache(cache_path, cache)
    results = []
    d = first
    while d <= last:
        results.append(evaluate(d, facts, now))
        d += timedelta(days=1)
    text = report(start, results)
    print(text, file=out)
    unread = "; ".join(f"{k}: {v}" for k, v in sorted(facts.errors.items()))
    write_status(
        status_path,
        {
            "measured": not facts.errors,
            "count": count_from(results),
            "reason": f"a source could not be read ({unread})" if unread else None,
        },
    )
    if summary_path:
        try:
            with Path(summary_path).open("a", encoding="utf-8") as fh:
                fh.write(text + "\n")
        except OSError:
            print("clean-day: could not write the job summary", file=out)
    return 0


def load_cache(path: str) -> dict:
    """The answers kept from earlier runs. Missing, unreadable or another version: start empty (a full
    read, slower but the same answer)."""
    if not path:
        return {}
    try:
        got = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(got, dict) or got.get("version") != CACHE_VERSION:
        return {}
    # entry shapes too: a wrongly typed checks entry would iterate as characters and silently drop
    # that commit's check runs, so any bad entry discards the whole cache (a full read)
    fc, ck = got.get("forecasts", {}), got.get("checks", {})
    fc_ok = isinstance(fc, dict) and all(
        isinstance(v, list) and len(v) == 2 and isinstance(v[0], str) for v in fc.values()
    )
    ck_ok = isinstance(ck, dict) and all(
        isinstance(v, list) and all(isinstance(x, str) for x in v) for v in ck.values()
    )
    return {"forecasts": fc, "checks": ck} if fc_ok and ck_ok else {}


def save_cache(path: str, cache: dict) -> None:
    if not path:
        return
    with contextlib.suppress(OSError):  # an unsaved cache only makes the next run slower
        Path(path).write_text(json.dumps({"version": CACHE_VERSION, **cache}), encoding="utf-8")


def write_status(path: str, status: dict) -> None:
    """What the note step reads: was the count measured today, and if not, why."""
    if not path:
        return
    # a file that could not be written is read as "not measured" by note_line
    with contextlib.suppress(OSError):
        Path(path).write_text(json.dumps(status), encoding="utf-8")


def note_line(status_path: str, outcome: str) -> str | None:
    """The one line for GG's daily note when the count was NOT measured today, else None.

    ``outcome`` is the clean-day step's own outcome (success / failure / cancelled / skipped). Any
    outcome but success, a missing or unreadable status file, or a status that says a source was not
    read all give the line: a silent miss is what this exists to stop (12-13 to 12-16, the step timed
    out every day and the note said nothing)."""
    if outcome != "success":
        return f"Clean-day count not measured today: the count step did not finish ({outcome})."
    try:
        status = json.loads(Path(status_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "Clean-day count not measured today: it left no result."
    if not isinstance(status, dict) or status.get("measured") is not True:
        reason = status.get("reason") if isinstance(status, dict) else None
        return f"Clean-day count not measured today: {reason or 'no reason given'}."
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default=os.environ.get("CLEAN_COUNT_START", ""))
    ap.add_argument("--note-line", metavar="STATUS", help="print/append the not-measured line")
    ap.add_argument("--outcome", default="", help="with --note-line: the count step's outcome")
    ap.add_argument("--append", default="", help="with --note-line: the note file to append to")
    args = ap.parse_args(argv)
    if args.note_line is not None:
        line = note_line(args.note_line, args.outcome)
        if line:
            print(line)
            if args.append:
                with Path(args.append).open("a", encoding="utf-8") as fh:
                    fh.write(line + "\n")
        return 0
    status_path = os.environ.get("CLEAN_DAY_STATUS", "")
    if not args.start:
        print("clean-day: no start date set (CLEAN_COUNT_START); the count has not started")
        return 0
    return run(
        date.fromisoformat(args.start),
        datetime.now(UTC),
        os.environ.get("GITHUB_REPOSITORY", ""),
        gh=guarded(run_gh),
        summary_path=os.environ.get("GITHUB_STEP_SUMMARY", ""),
        status_path=status_path,
        cache_path=os.environ.get("CLEAN_DAY_CACHE", ""),
    )


if __name__ == "__main__":
    sys.exit(main())
