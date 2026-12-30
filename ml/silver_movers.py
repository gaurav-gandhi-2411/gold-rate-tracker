"""What moved with IBJA's silver rate over the last 30 days: world silver in dollars, and the rupee. For the page only.

    python -m ml.silver_movers

Writes ``data/silver_movers.json``: three percentage changes between two afternoon rates of the published history
(``data/silver_history.json``), and their two dates. It says what happened. It is not a forecast, no model reads it,
and it holds no price. World prices are Yahoo's 1-hour closes of one COMEX silver futures contract and of INR=X, each
taken as the last bar that had ended by 17:00 IST on the day, the time of IBJA's afternoon rate (ADR 058).

The SAME dated contract is read on both dates (``contract``). Yahoo's SI=F is not used: it steps from one contract to
the next (on 2026-11-25 from December to March, about 1.2% higher), and a 30-day change across that day would count
the step as a price move. What stays in the figure: a dated contract slowly loses its premium over the spot price, so
over 30 days it reads roughly half a point lower than spot (estimated from a few days' contract prices, not measured).

The file says nothing (EMPTY, which the page does not show) when the flag ``silver_history`` is off, when a price near either
date is missing, or when the parts do not add up to IBJA's change within MAX_GAP points: then one of them is a bad
tick, and a sentence built on it could be false.
"""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

from ml import silver

ROOT = Path(__file__).resolve().parent.parent
HISTORY = ROOT / "data" / "silver_history.json"
OUT = ROOT / "data" / "silver_movers.json"
PARTS = ("silver_usd", "usd_inr")
# The months silver mostly trades in, and their exchange letters.
MONTHS = {3: "H", 5: "K", 7: "N", 9: "U", 12: "Z"}
# Trading leaves a contract a few days before its month starts: in November 2026 March passed December on the 25th.
MIN_DAYS_TO_MONTH = 10
DAYS = 30
MAX_LONGER = 5  # the earlier rate may be up to this many days older than DAYS (weekend, holidays)
MAX_BAR_AGE = timedelta(hours=6)  # both markets trade at 17:00 IST on a weekday
MAX_GAP = 5.0  # percentage points between IBJA's change and the two parts together
EMPTY = {"schema": 1}  # not a missing file: the page would log a 404 for one
FIX = time(17, 0, tzinfo=ZoneInfo("Asia/Kolkata"))

logger = logging.getLogger(__name__)


def contract(day: str) -> str:
    """Yahoo's symbol of the most traded silver contract on ``day``: the nearest whose month is far enough ahead."""
    d = date.fromisoformat(day)
    for year in (d.year, d.year + 1):
        for month, letter in MONTHS.items():
            if (date(year, month, 1) - d).days >= MIN_DAYS_TO_MONTH:
                return f"SI{letter}{year % 100:02d}.CMX"
    raise AssertionError("next year's March is always far enough ahead")


def earlier(rows: list[list[Any]]) -> list[list[Any]]:
    """The rates DAYS to DAYS + MAX_LONGER days before the newest one, newest first."""
    if not rows:
        return []
    end = date.fromisoformat(rows[-1][0])
    return [
        r
        for r in reversed(rows)
        if DAYS <= (end - date.fromisoformat(r[0])).days <= DAYS + MAX_LONGER
    ]


def price_at(bars: pd.Series, day: str) -> float | None:
    """The close of the last 1-hour bar that had ended by 17:00 IST on ``day``; None without a recent one."""
    fix = pd.Timestamp(datetime.combine(date.fromisoformat(day), FIX)).tz_convert("UTC")
    ended = bars.dropna()
    ended = ended[ended.index + pd.Timedelta(hours=1) <= fix]
    if ended.empty or fix - (ended.index[-1] + pd.Timedelta(hours=1)) > MAX_BAR_AGE:
        return None
    value = float(ended.iloc[-1])
    return value if math.isfinite(value) and value > 0 else None


def movers(rows: list[list[Any]], bars: pd.DataFrame) -> tuple[dict[str, Any] | None, str]:
    """(what the page's file holds, or None; why)."""
    old = earlier(rows)
    if not old:
        return None, "no rate about 30 days before the newest one"
    d1, r1 = rows[-1]
    now = {name: price_at(bars[name], d1) for name in PARTS}
    # Yahoo has no bars around some US holidays: use the newest earlier day that has both prices
    for row in old:
        then = {name: price_at(bars[name], row[0]) for name in PARTS}
        if None not in then.values():
            break
    else:
        return None, "no world price near an earlier date"
    if None in now.values():
        return None, "no world price near the newest date"
    change = {name: 100 * (now[name] / then[name] - 1) for name in PARTS}  # type: ignore[operator]
    d0, ibja = row[0], 100 * (r1 / row[1] - 1)
    both = 100 * ((1 + change["silver_usd"] / 100) * (1 + change["usd_inr"] / 100) - 1)
    if abs(ibja - both) > MAX_GAP:
        return None, "the parts do not add up to IBJA's change"
    return {
        "schema": 1,
        "from": d0,
        "to": d1,
        "ibja_pct": round(ibja, 1),
        "silver_usd_pct": round(change["silver_usd"], 1),
        "usd_inr_pct": round(change["usd_inr"], 1),
    }, "computed"


def fetch_bars(silver_symbol: str) -> pd.DataFrame | None:  # pragma: no cover - network
    from ml import macro

    if macro.yf is None:
        return None
    tickers = dict(zip(PARTS, (silver_symbol, "INR=X"), strict=True))
    raw = macro.yf.download(
        tickers=list(tickers.values()), period="60d", interval="1h", auto_adjust=True, progress=False,
        threads=False,
    )  # fmt: skip
    if raw.empty:
        return None
    raw.index = pd.to_datetime(raw.index, utc=True)
    return macro._extract_close(raw, tickers)


def write(out: Path, data: dict[str, Any]) -> None:
    out.write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")


def run(
    history: Path = HISTORY,
    out: Path = OUT,
    fetch: Callable[[str], pd.DataFrame | None] = fetch_bars,
    show: bool | None = None,
) -> str:
    """One run. A failed fetch keeps the last file: the page hides one that is too old."""
    if not (silver.history_on() if show is None else show):
        write(out, EMPTY)
        return "the silver history is switched off; nothing to show"
    rows = json.loads(history.read_text(encoding="utf-8"))["rows"]
    if not rows:
        write(out, EMPTY)
        return "no published rates; nothing to show"
    symbol = contract(rows[-1][0])
    bars = fetch(symbol)
    if bars is None:
        return "no world prices this run; the last file stays"
    data, why = movers(rows, bars)
    if data is None:
        write(out, EMPTY)
        return f"{why}; nothing to show"
    write(out, data)
    return f"{why} on {symbol}: {data}"


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logger.info("silver movers (%s): %s", datetime.now(UTC).isoformat(timespec="minutes"), run())
