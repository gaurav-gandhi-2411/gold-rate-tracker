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
Stdlib plus scripts/ops_log.py.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import ops_log

SOURCE = "dated-looks"  # = scripts/dated_look_record.py SOURCE
DEFAULT_WINDOW_H = 36
MAX_LINES = 3
TITLE = re.compile(
    r"^look taken: adr(\d{3}):(after_morning_rate|after_afternoon_rate|w2_range|bands|p4)$"
)
WORD = {
    "after_morning_rate": "morning",
    "after_afternoon_rate": "afternoon",
    "w2_range": "W2 range",
    "bands": "narrower range",
    "p4": "P4 forecast",
}
READS = ("w2_range", "bands", "p4")  # a read of its own, not one window of a model
MAX_VERDICT = 140
MAX_VERDICT_082 = 240  # ADR 082's sentence carries its measured numbers (GG, 2026-12-27)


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
        return 0
    lines = lines_since(got[1] if got else "", since, now)
    args.out.write_text("".join(f"{ln}\n" for ln in lines), encoding="utf-8", newline="\n")
    print(f"look-outcomes: {len(lines)} look line(s) since {since or 'the last 36 h'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
