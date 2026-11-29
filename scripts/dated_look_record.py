"""Announce a pre-registered look once, and tell the scheduled look workflows when nothing is left to do.

    python scripts/dated_look_record.py --adr 076 --report REPORT.json [--dry-run]
    python scripts/dated_look_record.py --adr 076 --check-done          # exit 0 = every window announced

ADR 076 and ADR 077 each take ONE look per window, on a Monday decided by counts alone, and a later run of
the script returns the same answer (ADR 076 Amendment 1, point 2). That made a person's dispatch the only
thing missing: the 2026-11-23 look sat two days undispatched. `adr076-look.yml` and `adr077-look.yml` now
also run daily; before a window's look day they print counts only (the script computes no effect), after it
they would only repeat the same aggregates. This script is what keeps that quiet and visible:

  * --report: for every window whose look has been taken (the report has a `look_day`), write ONE
    ops-log entry (source `dated-looks`, title `look taken: adr<NNN>:<window>`) with the aggregates the
    script already prints to the public run log (change, interval, p, coverage, verdict), unless that
    window was announced before. Windows with no look yet only get their counts line in the job summary.
  * --check-done: exit 0 when every window of the ADR has been announced, so the daily job can stop before
    it decrypts anything.
  * ALREADY_ANNOUNCED lists looks taken by hand before this existed; they count as announced.

Aggregates only, never an entry or a price. The ops log is not a push: nothing here reaches ntfy. A read
that fails is not guessed: --check-done exits 2 (the job then runs the look as usual) and --report writes
nothing it could duplicate. Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import ops_log

SOURCE = "dated-looks"
WINDOWS = ("after_morning_rate", "after_afternoon_rate")  # = check_adr066_promotion.WINDOWS
# Looks taken by a person's dispatch before the schedule existed: key -> where the answer is.
ALREADY_ANNOUNCED = {
    "adr076:after_afternoon_rate": "run 45653839030, 2026-11-25 (look day 2026-11-23); docs/FOR_GG.md",
}


def key(adr: str, window: str) -> str:
    return f"adr{adr}:{window}"


def title(adr: str, window: str) -> str:
    return f"look taken: {key(adr, window)}"


def announced_keys(ops_text: str, adr: str) -> set[str]:
    """Keys of the looks of ``adr`` that are announced: pre-seeded plus every ops-log entry of ours."""
    done = {k for k in ALREADY_ANNOUNCED if k.startswith(f"adr{adr}:")}
    for line in ops_text.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict) or e.get("source") != SOURCE:
            continue
        t = str(e.get("title", ""))
        for w in WINDOWS:
            if t == title(adr, w):
                done.add(key(adr, w))
    return done


def describe(window: str, r: dict) -> str:
    """One line of aggregates for a window that has had its look (all numbers come from the report)."""
    parts = [f"{r.get('verdict', 'no verdict')}"]
    eff = r.get("effect")
    if isinstance(eff, dict):
        a = eff.get("a_bootstrap_ci_below_0") or {}
        b = eff.get("b_dm_one_sided") or {}
        c = eff.get("c_range_coverage") or {}
        if a:
            parts.append(f"change {a.get('change_pct')}% CI95 {a.get('ci95')} n={a.get('n')}")
        if b:
            parts.append(f"DM one-sided p={b.get('dm_p_one_sided')} (alpha {b.get('alpha')})")
        if c:
            parts.append(f"coverage {c.get('coverage')} Wilson95 {c.get('wilson95')}")
    return f"{window}: " + "; ".join(parts)


def counts_line(window: str, r: dict) -> str:
    return f"{window}: {r.get('verdict', 'no verdict')}"


def process(
    report: dict,
    adr: str,
    ops_text: str | None,
    dry_run: bool,
    env: dict[str, str],
    out,
    gh: ops_log.GhFn = ops_log.run_gh,
) -> int:
    windows = report.get("windows")
    if not isinstance(windows, dict) or ops_text is None:
        print(
            f"dated-looks: report or ops log unreadable; nothing announced for ADR {adr}", file=out
        )
        return 0
    if report.get("refused"):
        print(
            f"dated-looks: ADR {adr} look refused ({report['refused']}); nothing announced",
            file=out,
        )
        return 0
    done = announced_keys(ops_text, adr)
    lines = []
    for w in WINDOWS:
        r = windows.get(w)
        if not isinstance(r, dict):
            continue
        taken = bool(r.get("look_day"))
        if not taken:
            lines.append(f"- {counts_line(w, r)}")
            continue
        text = describe(w, r)
        if key(adr, w) in done:
            lines.append(f"- {w}: look already announced")
            continue
        lines.append(f"- NEW LOOK {text}")
        if dry_run:
            print(f"dated-looks (dry run): would record {title(adr, w)}: {text}", file=out)
        else:
            ops_log.record(SOURCE, title(adr, w), text, environ=env, stream=out, gh=gh)
    summary = env.get("GITHUB_STEP_SUMMARY", "")
    if summary:
        try:
            with Path(summary).open("a", encoding="utf-8") as fh:
                fh.write(f"### ADR {adr} look status\n\n" + "\n".join(lines) + "\n\n")
        except OSError:
            print("dated-looks: could not write the job summary", file=out)
    print("\n".join(f"ADR {adr} {ln}" for ln in lines), file=out)
    return 0


def check_done(adr: str, ops_text: str | None) -> int:
    if ops_text is None:
        return 2
    return 0 if all(key(adr, w) in announced_keys(ops_text, adr) for w in WINDOWS) else 1


def _read_ops(env: dict[str, str], gh: ops_log.GhFn) -> str | None:
    repo = env.get("GITHUB_REPOSITORY", "")
    if not repo:
        return None
    try:
        got = ops_log.read_remote(repo, gh)
    except ops_log.OpsLogWriteError:
        return None
    return got[1] if got else ""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--adr", required=True, choices=["076", "077"])
    ap.add_argument("--report", type=Path)
    ap.add_argument("--check-done", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    env = dict(os.environ)
    ops_text = _read_ops(env, ops_log.run_gh)
    if args.check_done:
        rc = check_done(args.adr, ops_text)
        print({0: "all announced", 1: "not all announced", 2: "ops log unreadable"}[rc])
        return rc
    if args.report is None or not args.report.exists():
        print("dated-looks: no report file; nothing to announce")
        return 0
    try:
        report = json.loads(args.report.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        report = {}
    return process(report, args.adr, ops_text, args.dry_run, env, sys.stdout)


if __name__ == "__main__":
    sys.exit(main())
