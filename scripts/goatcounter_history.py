"""scripts/goatcounter_history.py -- weekly visitor totals and top referrer hosts since counting began.

Brief item B0 (GG, 2026-12-20): pull the weekly totals and top referrers for every week since tracking
began (2026-10-09, c5d8b3e4) and report the trend. It uses the same read API, token and privacy rules
as scripts/goatcounter_weekly.py (counts and referrer HOSTS only; a host seen fewer than MIN_COUNT
times in a week is not named).

The repo, its run logs and its job summaries are public, so this script prints only a status word.
It writes the table as JSON to ``--out``. The workflow (visitors-history.yml, dispatch only) then
encrypts that file to a one-time public key given at dispatch, and uploads only the ciphertext, kept
for 1 day. The plaintext never leaves the runner.

    GOATCOUNTER_TOKEN=... python scripts/goatcounter_history.py --since 2026-10-09 --out "$RUNNER_TEMP/h.json"
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import time
import urllib.error
import urllib.parse
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import goatcounter_weekly as gw

FIRST_COUNTED_DAY = date(
    2026, 10, 9
)  # analytics flag turned on (c5d8b3e4); earlier weeks are empty
MAX_WEEKS = 60  # a hard stop on API calls (two per week)
PAUSE_S = 0.5  # GoatCounter's API allows a few requests a second; stay well under it


def weeks(since: date, now: datetime) -> list[tuple[datetime, datetime, bool]]:
    """Monday-to-Monday UTC weeks from the Monday on or before ``since`` up to ``now`` (rounded down to
    the hour). The last week is cut at ``now`` and flagged partial."""
    end_cap = now.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    start = datetime(since.year, since.month, since.day, tzinfo=UTC)
    start -= timedelta(days=start.weekday())
    out: list[tuple[datetime, datetime, bool]] = []
    while start < end_cap and len(out) < MAX_WEEKS:
        end = start + timedelta(days=7)
        out.append((start, min(end, end_cap), end > end_cap))
        start = end
    return out


def top_hosts(refs: dict[str, Any]) -> list[list[Any]]:
    """[[host, count], ...] for the hosts with at least MIN_COUNT, largest first, at most TOP_N."""
    by_host: dict[str, int] = {}
    for row in refs.get("stats", []):
        host = gw.host_of(str(row.get("name", "")))
        if host:
            by_host[host] = by_host.get(host, 0) + int(row.get("count", 0))
    named = sorted(
        ((h, c) for h, c in by_host.items() if c >= gw.MIN_COUNT), key=lambda hc: (-hc[1], hc[0])
    )
    return [[h, c] for h, c in named[: gw.TOP_N]]


def run(
    token: str | None,
    since: date,
    out: Path,
    now: datetime | None = None,
    fetch: gw.Fetch = gw.http_get,
    site: str = gw.SITE,
    pause: Callable[[float], None] = time.sleep,
) -> str:
    """Write the weekly table to ``out`` and return a status word; never raises on API trouble."""
    if not token:
        return "skipped: GOATCOUNTER_TOKEN is not set"
    now = now or datetime.now(UTC)
    retries = [0]
    get = gw.with_retries(fetch, retries, pause)
    base = f"https://{site}.goatcounter.com/api/v0/stats"
    basic = base64.b64encode(f":{token}".encode()).decode()
    schemes = [("Bearer", f"Bearer {token}"), ("Basic", f"Basic {basic}")]
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    rows: list[dict[str, Any]] = []
    where = "total"
    try:
        for i, (start, end, partial) in enumerate(weeks(since, now)):
            if i:
                pause(PAUSE_S)
            query = urllib.parse.urlencode({"start": start.strftime(fmt), "end": end.strftime(fmt)})
            where = "total"
            while True:  # the first request settles the auth scheme, as in goatcounter_weekly.py
                headers = {"Authorization": schemes[0][1], "Content-Type": "application/json"}
                try:
                    total = get(f"{base}/total?{query}", headers)
                    break
                except urllib.error.HTTPError as err:
                    if err.code not in (401, 403) or len(schemes) == 1 or rows:
                        raise
                    schemes.pop(0)
            where = "toprefs"
            refs = get(f"{base}/toprefs?{query}&limit=20", headers)
            rows.append(
                {
                    "week_start": start.date().isoformat(),
                    "end": end.strftime(fmt),
                    "partial": partial,
                    "visitors": gw.visitors_excluding_events(total),
                    "top_sources": top_hosts(refs),
                }
            )
    except urllib.error.HTTPError as err:
        return f"skipped: GoatCounter answered HTTP {err.code} on {where} ({schemes[0][0]})"
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as err:
        return f"skipped: GoatCounter not reachable on {where} ({type(err).__name__})"
    doc = {
        "site": site,
        "since": since.isoformat(),
        "generated_at": now.astimezone(UTC).strftime(fmt),
        "min_count_to_name_a_host": gw.MIN_COUNT,
        "weeks": rows,
    }
    out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    return f"written {len(rows)} weeks ({schemes[0][0]}{gw._tries(retries)})"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    ap.add_argument("--since", type=date.fromisoformat, default=FIRST_COUNTED_DAY)
    ap.add_argument(
        "--out", type=Path, required=True, help="file for the JSON table (never printed)"
    )
    args = ap.parse_args(argv)
    print(run(os.environ.get("GOATCOUNTER_TOKEN"), args.since, args.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
