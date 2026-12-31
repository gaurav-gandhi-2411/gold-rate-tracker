"""Fail when a Python test file that is not on the measured list reads the live data in data/.

Files in data/ change every few hours, so a test that reads one can pass today and fail tomorrow with no code
change. The files known to do it are listed in tests/data_reading_tests.txt (a data-only pull request runs them
on purpose, to judge the data). Any other test must build its own data. The JavaScript tests have the same rule in
tests/helpers/no_live_data.cjs.

Input: the record scripts/data_reads_plugin.py writes when DATA_READS_OUT is set. What that recorder cannot see (a
read made by a child process) is not seen here either.

Exit codes: 0 no new reader; 1 a new reader, or a record that cannot be trusted (missing, unreadable, no tests).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LISTED = ROOT / "tests" / "data_reading_tests.txt"
# No workflow writes these, so reading them is not reading live data.
FIXED = {
    "data/README.md",
    "data/events_calendar.json",
    "data/duty_cbic.json",
    "data/history_seed_inr22k_label.parquet",
    "data/history_seed_inr22k_proxy.parquet",
}


def listed_files(text: str) -> set[str]:
    return {s for line in text.splitlines() if (s := line.split("#", 1)[0].strip())}


def live(paths: list[str]) -> set[str]:
    """A read of `git show <rev>:data/...` is of a fixed revision, not of the live file."""
    return {p for p in paths if not p.startswith("git:") and p not in FIXED}


def new_readers(record: dict, listed: set[str]) -> dict[str, list[str]]:
    found: dict[str, set[str]] = {}
    for file, paths in record["collect_reads"].items():
        found.setdefault(file, set()).update(live(paths))
    for node, test in record["tests"].items():
        found.setdefault(node.split("::", 1)[0], set()).update(live(test["data_reads"]))
    return {f: sorted(p) for f, p in sorted(found.items()) if p and f not in listed}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("record", type=Path)
    ap.add_argument("--listed", type=Path, default=LISTED)
    args = ap.parse_args(argv)
    try:
        record = json.loads(args.record.read_text(encoding="utf-8"))
        tests = len(record["tests"])
        if not tests:
            raise ValueError("it holds no tests")
        new = new_readers(record, listed_files(args.listed.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(f"LIVE DATA: cannot judge, the record is not usable: {type(exc).__name__}: {exc}")
        return 1
    for file, paths in new.items():
        print(f"LIVE DATA READ by {file}: {', '.join(paths)}. Give the test its own data.")
    print(f"LIVE DATA: {tests} tests recorded, {len(new)} test file(s) not on the list read data/")
    return 1 if new else 0


if __name__ == "__main__":
    sys.exit(main())
