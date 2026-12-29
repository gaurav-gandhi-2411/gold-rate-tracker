"""IBJA silver 999: a displayed rate only, never an input to any model (brief B1, 2026-12-27).

    python -m ml.silver                  # update the store and the page's file
    python -m ml.silver --page FILE      # the same from a saved copy of the page (no request)
    python -m ml.silver --clear-history  # takedown: empty the published history (ADR 059)

Source: https://ibjarates.com/, the page ``ml/ibja.py`` reads for gold. IBJA states silver in rupees per kg,
without 3% GST or making charges. This module is separate on purpose: it has its own request, store and step,
so nothing here can change a gold row. The page carries silver in three places (checked 2026-12-27 on the live
page and on the archived copies of 2026-06-23 and 2026-12-18):

  * today's cells ``lblSilver999_AM`` and ``lblSilver999_PM``, absent or empty until IBJA publishes;
  * the "Previous Dates Rate" tables, morning and afternoon, last four publishing days;
  * the page's own silver chart (``HdnSilver``), about four months of afternoon rates. It equalled the
    afternoon rate on 28 of 28 days that could be compared (4 in the tables, 24 in the 30-day PDF).

So every run also fills days that earlier runs missed, and the first run back-fills what the page offers.

Files:
  * ``data/ibja_silver.parquet``: every rate, morning and afternoon, encrypted (ADR 060);
  * ``data/silver_rate.json``: the latest rate, its date, and the change from the same rate (morning or
    afternoon) of the previous publishing day (GG, 2026-12-28);
  * ``data/silver_history.json``: the afternoon rate of every stored day, for the silver page's chart. GG chose
    on 2026-12-28 to publish it before IBJA gives permission (ADR 059). The flag ``silver_history`` in flags.js
    is the one switch: off, the page hides the chart and this module writes a file with no rates in it.
"""

from __future__ import annotations

import argparse
import html as html_lib
import itertools
import json
import logging
import os
import re
from datetime import UTC, date, datetime, time
from io import StringIO
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

from ml import ibja

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "data" / "ibja_silver.parquet"
STORE_ENC = ROOT / "data" / "encrypted" / "data" / "ibja_silver.parquet.enc"
PUBLIC = ROOT / "data" / "silver_rate.json"
HISTORY = ROOT / "data" / "silver_history.json"
FLAGS = ROOT / "flags.js"
SOURCE = "IBJA, ibjarates.com, silver 999, without GST"
AM, PM = "silver999_am", "silver999_pm"  # Rs per kg

# Wide limits around the page's own four-month series (read on 2026-12-27). Outside them a cell is another unit
# (per gram, per 10 g) or another column, not a rate.
MIN_PER_KG, MAX_PER_KG = 20_000.0, 1_000_000.0
# The largest day-to-day move in that series was 6.34% (79 moves). A bigger step than this is held back until
# a rate of a later day confirms it.
MAX_STEP = 0.15
IST = ZoneInfo("Asia/Kolkata")
# IBJA's morning rate comes out at about 09:30 IST (ml/ibja.py): a rate read earlier belongs to an earlier day.
PUBLISHES_FROM = time(9, 0)
USER_AGENT = "gold-rate-tracker/1.0 (+https://gaurav-gandhi-2411.github.io/gold-rate-tracker/)"

Rates = dict[str, dict[str, float]]  # {"2026-01-05": {"silver999_am": 100100.0, ...}}

logger = logging.getLogger(__name__)


def as_rate(value: object) -> float | None:
    """A cell as rupees per kg; None when it is empty, zero, not a number, or outside the limits."""
    text = str(value).strip()
    if not re.fullmatch(r"[0-9][0-9,]*(\.[0-9]+)?", text):
        return None
    v = float(text.replace(",", ""))
    return v if ibja.is_rate(v) and MIN_PER_KG <= v <= MAX_PER_KG else None


def _put(out: Rates, day: date, col: str, value: object) -> None:
    v = as_rate(value)
    if v is not None and day.weekday() < 5:  # IBJA publishes nothing on Saturday and Sunday
        out.setdefault(day.isoformat(), {}).setdefault(col, v)


def _table_after(page: str, anchor: str) -> pd.DataFrame | None:
    start = page.find(f'id="{anchor}"')
    if start < 0:
        return None
    other = page.find('id="tab-', start + 1)  # a tab without a table must not get the next tab's
    stop = other if other >= 0 else len(page)
    begin, end = page.find("<table", start, stop), page.find("</table>", start, stop)
    if not 0 <= begin < end:
        return None
    try:
        return pd.read_html(StringIO(page[begin : end + len("</table>")]))[0]
    except ValueError:
        return None


def parse_page(page: str, now: datetime, stored: Rates | None = None) -> Rates:
    """Every silver rate on the page. The dated tables win over the chart series for the same cell.

    ``now`` is an aware time. ``stored`` holds the rates of earlier runs."""
    now = now.astimezone(IST)
    today = now.date()
    out: Rates = {}
    for anchor, col in (("tab-am", AM), ("tab-pm", PM)):
        table = _table_after(page, anchor)
        if table is None or "Silver 999" not in table.columns:
            continue
        for _, row in table.iterrows():
            day = pd.to_datetime(str(row.iloc[0]), format="%d/%m/%Y", errors="coerce")
            if pd.notna(day) and day.date() <= today:
                _put(out, day.date(), col, row["Silver 999"])

    m = re.search(r'id="HdnSilver"\s+value="([^"]*)"', page)
    if m:
        try:
            series = json.loads(html_lib.unescape(m.group(1)))
            pairs = list(zip(series["labels"], series["silverRate"], strict=True))
        except (ValueError, KeyError, TypeError):
            logger.warning("silver: the page's chart series could not be read")
            pairs = []
        for label, value in pairs:
            day = pd.to_datetime(str(label), format="%d/%m/%Y", errors="coerce")
            if pd.notna(day) and day.date() <= today:
                _put(out, day.date(), PM, value)

    # Today's cells carry no date. Overnight they still hold the day before's rates, while the tables end a day
    # earlier still (seen 2026-12-29 00:51 IST), so nothing read before PUBLISHES_FROM is dated today. After it,
    # a cell that repeats the newest earlier day's rate is taken as that day's, left standing; so is one beside
    # it whose rate for that day is not known. If the rate really did not move, tomorrow's table fills it in.
    if now.time() < PUBLISHES_FROM:
        return out
    known = {d: {**(stored or {}).get(d, {}), **out.get(d, {})} for d in {*out, *(stored or {})}}
    before = [d for d in known if d < today.isoformat()]
    last = known[max(before)] if before else {}
    cells = {}
    for name, col in (("AM", AM), ("PM", PM)):
        m = re.search(rf'id="lblSilver999_{name}"[^>]*>([^<]*)<', page)
        value = as_rate(m.group(1)) if m else None
        if value is not None:
            cells[col] = value
    published = today.isoformat() in out  # the page itself dates a rate today
    standing = any(v == last.get(col) for col, v in cells.items())
    for col, value in cells.items():
        if published or not (value == last.get(col) or (standing and col not in last)):
            _put(out, today, col, value)
    return out


def drop_impossible(df: pd.DataFrame) -> pd.DataFrame:
    """Remove stored days whose rates were read before IBJA could have published them.

    Until 2026-12-29 a run between midnight and the morning rate stored the day before's rates under the new
    day. ``fetched_at`` shows it: a time before PUBLISHES_FROM on the row's own date. The day's real rates are
    then stored as usual, when they are out."""
    bad = []
    for row in df.to_dict("records"):
        read = datetime.fromisoformat(str(row["fetched_at"])).astimezone(IST)
        bad.append(read.date().isoformat() == str(row["date"]) and read.time() < PUBLISHES_FROM)
    if any(bad):
        logger.warning("silver: %d stored day(s) read before publication removed", sum(bad))
    return df[[not b for b in bad]].reset_index(drop=True)


def _sequence(rates: Rates) -> list[tuple[str, str, float]]:
    return [(d, c, rates[d][c]) for d in sorted(rates) for c in (AM, PM) if c in rates[d]]


def check_agrees(found: Rates, stored: Rates) -> None:
    """Refuse a page that contradicts most of the stored rates it repeats: its columns have moved.

    Each run re-reads about four months of afternoon rates and four mornings, so a wrong column, unit or
    table shows up here. One corrected rate does not trip it."""
    for col in (AM, PM):
        both = [
            (found[d][col], v[col])
            for d, v in stored.items()
            if col in v and col in found.get(d, {})
        ]
        if 2 * sum(a != b for a, b in both) > len(both):
            raise ValueError(
                f"the page contradicts the stored {col} rates: its layout may have changed"
            )


def hold_jumps(new: Rates, stored: Rates) -> Rates:
    """Drop a new rate more than MAX_STEP away from the one before it, unless a later day confirms it.

    The confirming rate must be of a later day: one day's morning and afternoon cells can be wrong together.
    Stored rates are never dropped. A held rate is still on the page tomorrow, with the next rate beside it."""
    merged = {d: {**new.get(d, {}), **stored.get(d, {})} for d in {*new, *stored}}
    seq = _sequence(merged)
    kept = {d: dict(v) for d, v in new.items()}
    before: float | None = None
    for i, (d, col, v) in enumerate(seq):
        is_new = col not in stored.get(d, {})
        after = next((x for d2, _c, x in seq[i + 1 :] if d2 > d), None)
        if before is None:  # the first rate of all has only the next one to be checked against
            jumped = is_new and after is not None
        else:
            jumped = is_new and abs(v / before - 1) > MAX_STEP
        if jumped and (after is None or abs(after / v - 1) > MAX_STEP):
            logger.warning("silver: %s %s held back: a step of over 15%%", d, col)
            del kept[d][col]
            continue
        before = v
    return {d: v for d, v in kept.items() if v}


def load_store(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=["date", AM, PM, "fetched_at"])
    return pd.read_parquet(path)


def _stored_rates(df: pd.DataFrame) -> Rates:
    out: Rates = {}
    for row in df.to_dict("records"):
        out[str(row["date"])] = {c: float(row[c]) for c in (AM, PM) if ibja.is_rate(row[c])}
    return out


def merge(df: pd.DataFrame, new: Rates, now: datetime) -> tuple[pd.DataFrame, int]:
    """Add ``new`` to the store. Only empty cells are filled. Returns (frame, cells filled)."""
    stored = _stored_rates(df)
    stamps = {str(r["date"]): r["fetched_at"] for r in df.to_dict("records")}
    filled = 0
    for d, cells in new.items():
        have = stored.setdefault(d, {})
        for col, v in cells.items():
            if col not in have:
                have[col] = v
                stamps[d] = now.isoformat()
                filled += 1
            elif have[col] != v:
                logger.warning(
                    "silver: %s %s on the page differs from the stored rate; kept", d, col
                )
    rows = [
        {"date": d, AM: stored[d].get(AM), PM: stored[d].get(PM), "fetched_at": stamps[d]}
        for d in sorted(stored)
    ]
    out = pd.DataFrame(rows, columns=["date", AM, PM, "fetched_at"])
    return out.astype({AM: "float64", PM: "float64"}), filled


def public_view(rates: Rates) -> dict[str, Any] | None:
    """The page's file: the latest rate and its change since the previous day.

    Morning is compared with morning and afternoon with afternoon, never with the same day's other rate. The
    earlier day is the last one with that rate, so after a weekend or a holiday it is not yesterday; the page
    names its date. ``since_fix`` always equals ``fix``; copies of the page from before 2026-12-28 read it."""
    seq = _sequence(rates)
    if not seq:
        return None
    name = {AM: "am", PM: "pm"}
    day, col, value = seq[-1]
    change = None
    since = max((d for d, cells in rates.items() if d < day and col in cells), default=None)
    if since is not None:
        moved = round(value - rates[since][col])
        change = {"per_kg": moved, "since": since, "since_fix": name[col]}
    return {
        "schema": 1,
        "source": SOURCE,
        "date": day,
        "fix": name[col],
        "per_kg": round(value),
        "change": change,
    }


def history_on(flags: Path = FLAGS) -> bool:
    """The flag ``silver_history``, read from the file the page reads. Anything unclear means off."""
    try:
        found = re.findall(
            r"^\s*silver_history:\s*(\w+),", flags.read_text(encoding="utf-8"), re.MULTILINE
        )
    except OSError:
        return False
    return found == ["true"]


def history_view(rates: Rates, publish: bool) -> dict[str, Any]:
    """The chart's file: one afternoon rate per day, oldest first; no rates at all when not published."""
    rows = [[d, round(rates[d][PM])] for d in sorted(rates) if PM in rates[d]] if publish else []
    return {"schema": 1, "source": SOURCE, "fix": "pm", "unit": "INR per kg", "rows": rows}


def history_problems(rows: list[list[Any]]) -> list[str]:
    """What would make the published series wrong. The page checks the same things again before drawing it.

    A gap is not a problem here: the page draws no line across one longer than a week."""
    out = []
    if len(rows) < 2:
        out.append(f"only {len(rows)} day(s)")
    for d, v in rows:
        if date.fromisoformat(d).weekday() >= 5:
            out.append(f"{d} is a weekend")
        if not MIN_PER_KG <= v <= MAX_PER_KG:
            out.append(f"{d}: {v} is outside the limits")
    for i, ((d0, v0), (d1, v1)) in enumerate(itertools.pairwise(rows)):
        if d1 <= d0:
            out.append(f"{d1} comes after {d0}")
        after = rows[i + 2][1] if i + 2 < len(rows) else None
        # as in hold_jumps: a step that the next day confirms is a real one
        if abs(v1 / v0 - 1) > MAX_STEP and (after is None or abs(after / v1 - 1) > MAX_STEP):
            out.append(f"{d1}: an unconfirmed step of over 15% from {d0}")
    return out


def _write_json(path: Path, data: dict[str, Any]) -> None:
    """Write only when something changed, so that a run without news makes no commit."""
    text = json.dumps(data, separators=(",", ":")) + "\n"
    if not path.exists() or path.read_text(encoding="utf-8") != text:
        _replace(path, lambda tmp: tmp.write_text(text, encoding="utf-8", newline="\n"))


def _replace(path: Path, write: Any) -> None:
    """Write beside ``path`` and swap it in, so that a stopped run never leaves half a file."""
    tmp = path.with_name(path.name + ".tmp")
    write(tmp)
    os.replace(tmp, path)


def update(
    page: str,
    now: datetime,
    store: Path,
    public: Path,
    history: Path | None = None,
    publish: bool = False,
) -> int:
    """Read one copy of the page into the store and the page's files. Returns the cells added.

    A series with a problem is not published: the last good file stays, and the run says why."""
    kept = load_store(store)
    df = drop_impossible(kept)
    stored = _stored_rates(df)
    found = parse_page(page, now, stored)
    if not found:
        raise ValueError("no silver rate found on the page: its layout may have changed")
    check_agrees(found, stored)
    merged, filled = merge(df, hold_jumps(found, stored), now)
    if filled or len(df) < len(kept):
        _replace(store, lambda tmp: merged.to_parquet(tmp, index=False))
    rates = _stored_rates(merged)
    view = public_view(rates)
    if view is not None:
        _write_json(public, view)
    logger.info("silver: %d new cell(s), %d day(s) stored", filled, len(merged))
    if history is not None:
        series = history_view(rates, publish)
        problems = history_problems(series["rows"]) if publish else []
        if problems:
            raise ValueError(f"the history was not published: {'; '.join(problems[:5])}")
        _write_json(history, series)
    return filled


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="IBJA silver 999")
    ap.add_argument("--page", type=Path, help="a saved copy of the page, instead of a request")
    ap.add_argument(
        "--clear-history",
        action="store_true",
        help="takedown: write the published history with no rates in it, and stop",
    )
    args = ap.parse_args(argv)
    if args.clear_history:
        if history_on():
            logger.warning("silver: first turn the flag silver_history off in flags.js")
            return 1
        _write_json(HISTORY, history_view({}, publish=False))
        return 0
    if STORE_ENC.exists() and not STORE.exists():
        logger.warning("silver: the store was not decrypted in this run; nothing updated")
        return 1
    if args.page:
        page: str | None = args.page.read_text(encoding="utf-8", errors="replace")
    else:
        page = ibja._get_with_retry({"User-Agent": USER_AGENT})
    if page is None:
        logger.warning("silver: the page could not be fetched; nothing updated")
        return 1
    try:
        update(page, datetime.now(UTC), STORE, PUBLIC, HISTORY, publish=history_on())
    except ValueError as exc:
        logger.warning("silver: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    raise SystemExit(main())
