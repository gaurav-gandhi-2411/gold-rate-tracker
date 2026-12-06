"""How late is the first check-price run after the US close? (weekly routine, GG 2026-12-06)

For each of the last N complete UTC days: the delay in minutes from the close (22:15 UTC) to the first
check-price run created within MAX_WAIT_H after it, or None if there was none. Prints the median and
worst delay, the count of days with no run, and one line per day. Aggregates only.

    gh run list --workflow check-price.yml --limit 400 --json createdAt,event > runs.json
    python scripts/after_close_delay.py runs.json
"""

from __future__ import annotations

import json
import statistics
import sys
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

CLOSE_HOUR, CLOSE_MINUTE = 22, 15  # US close in UTC, the brief's convention (2026-12-05)
MAX_WAIT_H = 8  # no run inside this long after the close counts as "no run"
DAYS = 14
FALLBACK_LIMIT = 400  # `gh run list --limit` used by the weekly routine; see the coverage guard


@dataclass(frozen=True)
class DayDelay:
    day: date
    delay_min: float | None
    event: str | None


def parse_runs(raw: list[dict[str, str]]) -> list[tuple[datetime, str]]:
    return sorted(
        (datetime.fromisoformat(r["createdAt"].replace("Z", "+00:00")), r.get("event", ""))
        for r in raw
    )


def after_close_delays(
    runs: list[tuple[datetime, str]], now: datetime, days: int = DAYS
) -> list[DayDelay]:
    out: list[DayDelay] = []
    for back in range(days, 0, -1):
        d = (now - timedelta(days=back)).date()
        close = datetime(d.year, d.month, d.day, CLOSE_HOUR, CLOSE_MINUTE, tzinfo=UTC)
        first = next(
            ((t, e) for t, e in runs if close <= t < close + timedelta(hours=MAX_WAIT_H)), None
        )
        if first is None:
            out.append(DayDelay(d, None, None))
        else:
            out.append(DayDelay(d, (first[0] - close).total_seconds() / 60, first[1]))
    return out


def summarize(delays: list[DayDelay]) -> dict[str, float | int | None]:
    got = [x.delay_min for x in delays if x.delay_min is not None]
    return {
        "days": len(delays),
        "days_with_run": len(got),
        "days_without_run": len(delays) - len(got),
        "median_min": statistics.median(got) if got else None,
        "worst_min": max(got) if got else None,
    }


def covers_window(runs: list[tuple[datetime, str]], now: datetime, days: int = DAYS) -> bool:
    """False when the run list does not reach back far enough, so a 'no run' day could be truncation."""
    return bool(runs) and runs[0][0] <= now - timedelta(days=days + 1)


def main(path: str, now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    with open(path, encoding="utf-8") as fh:
        runs = parse_runs(json.load(fh))
    if not covers_window(runs, now):
        print(f"UNVERIFIED: the run list starts {runs[0][0]:%Y-%m-%d} (needs {DAYS + 1} days).")
        return 1
    delays = after_close_delays(runs, now)
    for x in delays:
        text = "no run within 8 h" if x.delay_min is None else f"{x.delay_min:.0f} min ({x.event})"
        print(f"{x.day}  {text}")
    s = summarize(delays)
    print(
        f"after-close delay, last {s['days']} days: median {s['median_min']} min, worst "
        f"{s['worst_min']} min, days with no run {s['days_without_run']} of {s['days']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
