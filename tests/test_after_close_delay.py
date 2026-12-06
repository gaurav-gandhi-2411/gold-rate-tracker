"""scripts/after_close_delay.py: the weekly after-close delay report (GG 2026-12-06)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from scripts.after_close_delay import (
    after_close_delays,
    covers_window,
    main,
    parse_runs,
    summarize,
)

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)


def _runs(*stamps: str) -> list[tuple[datetime, str]]:
    return parse_runs([{"createdAt": s, "event": "schedule"} for s in stamps])


def test_delay_is_minutes_after_the_2215_close_and_missing_days_are_none() -> None:
    runs = _runs(
        "2026-12-04T22:47:00Z", "2026-12-05T01:00:00Z"
    )  # day 12-04: 32 min; 12-05: 12-05 close not reached
    delays = {d.day.isoformat(): d.delay_min for d in after_close_delays(runs, NOW, days=3)}
    assert delays["2026-12-03"] is None
    assert delays["2026-12-04"] == 32.0
    assert delays["2026-12-05"] is None  # the 01:00 run is before 12-05's close


def test_a_run_more_than_eight_hours_after_the_close_is_no_run() -> None:
    runs = _runs("2026-12-05T06:30:00Z")  # 08:15 after the 12-04 close
    d = {x.day.isoformat(): x.delay_min for x in after_close_delays(runs, NOW, days=2)}
    assert d["2026-12-04"] is None


def test_summary_median_worst_and_count() -> None:
    runs = _runs("2026-12-03T22:45:00Z", "2026-12-04T23:15:00Z", "2026-12-04T23:20:00Z")
    s = summarize(after_close_delays(runs, NOW, days=3))
    assert s["days_with_run"] == 2 and s["days_without_run"] == 1
    assert s["median_min"] == 45.0 and s["worst_min"] == 60.0


def test_a_short_run_list_is_unverified_not_a_clean_report(tmp_path: Path) -> None:
    runs = _runs("2026-12-05T10:00:00Z")
    assert covers_window(runs, NOW) is False
    p = tmp_path / "runs.json"
    p.write_text(json.dumps([{"createdAt": "2026-12-05T10:00:00Z", "event": "schedule"}]))
    assert main(str(p), now=NOW) == 1
