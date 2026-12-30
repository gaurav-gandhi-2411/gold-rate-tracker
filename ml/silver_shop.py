"""One jeweller's listed rate for 999 silver: a displayed price only, never an input to any model (GG, 2026-12-29).

    python -m ml.silver_shop           # one read, if today's rate is not stored yet
    python -m ml.silver_shop --probe   # read and check only; prints times and checks, no rate; writes nothing

Source: Malabar Gold & Diamonds, the same public interface ``ml/sources/malabar.py`` reads for gold, asked for
silver. It lists rupees per gram for 41 purities (read 2026-12-29); this module keeps 999. The rate is set about
once a day, around 10:15 IST, so once today's rate is stored no further request is made that day; on a day
without a new rate each run (every 6 hours) asks once. Whether the listed rate includes GST is not stated there,
so nothing here says it does.

Files:
  * ``data/silver_shop_history.json``: every rate read, encrypted (ADR 059, ADR 060);
  * ``data/silver_shop.json``: the latest rate, for the page, ONLY while the flag ``silver_shop_price`` in
    flags.js is on. Off, the file is not written and an old one is removed.

Taking Malabar down in ``config/retailers.json`` stops the read and removes the page's file (ADR 059).
"""

from __future__ import annotations

import argparse
import json
import logging
import re
from datetime import UTC, date, datetime, time
from pathlib import Path
from statistics import median
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests  # noqa: F401 -- the tests' seam, as in ml/sources/malabar.py

from ml.retailers import is_enabled
from ml.sources.base import SourceNetworkError, SourceStructureError
from ml.sources.malabar import _QUERY, _REFERER
from ml.sources.polite_http import polite_request

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "data" / "silver_shop_history.json"
STORE_ENC = ROOT / "data" / "encrypted" / "data" / "silver_shop_history.json.enc"
PUBLIC = ROOT / "data" / "silver_shop.json"
IBJA_RATE = ROOT / "data" / "silver_rate.json"
FLAGS = ROOT / "flags.js"
FLAG = "silver_shop_price"
SOURCE = "Malabar Gold & Diamonds, listed rate for 999 silver"
PURITY = "999"
UNITS = {"G", "GM", "GMS", "GRMS", "GRAM"}
IST = ZoneInfo("Asia/Kolkata")
FIRST_READ = time(10, 0)  # the day's rate was stamped 10:11 on 2026-12-29 and 10:13 on 2026-11-30
MAX_AGE_DAYS = 4  # an older listed rate is not shown
# A listed rate this far from IBJA's rate for the same metal is another unit or purity, not a price.
MIN_RATIO, MAX_RATIO = 0.85, 1.45
# As in ml/silver.py: a bigger step from the last stored rate needs IBJA's rate to have moved too.
MAX_STEP = 0.15
MIN_DAYS_FOR_GAP = 3  # a public log: the gap of one day would give that day's rate away
_FILTER = '{"filter":{"metal_type":"silver","country":"India"}}'
URL = (
    "https://www.malabargoldanddiamonds.com/graphql-magento"
    f"?query={quote(_QUERY)}"
    f"&variables={quote(_FILTER)}"
)

logger = logging.getLogger(__name__)


def parse(payload: Any) -> dict[str, Any]:
    """{"date", "time", "per_g"} of the newest 999 entry. Raises SourceStructureError on anything unexpected."""
    try:
        items = payload["data"]["getMetalRate"]["items"]
        rows = [i for i in items if i["purity"] == PURITY and str(i["unit"]).upper() in UNITS]
    except (KeyError, TypeError) as exc:
        raise SourceStructureError("malabar silver: the expected fields are missing") from exc
    if not rows:
        raise SourceStructureError("malabar silver: no 999 rate per gram in the answer")
    row = max(rows, key=lambda i: (str(i.get("entry_date")), str(i.get("entry_time"))))
    try:
        day = str(row["entry_date"]).split(" ", 1)[0]
        stamp = datetime.strptime(f"{day} {row['entry_time']}", "%Y-%m-%d %H:%M:%S")
        rate = float(row["rate"])
    except (KeyError, TypeError, ValueError) as exc:
        raise SourceStructureError("malabar silver: a date or a rate could not be read") from exc
    if not 0 < rate < 10_000:
        raise SourceStructureError("malabar silver: the rate is not a price per gram")
    return {"date": stamp.date().isoformat(), "time": stamp.strftime("%H:%M"), "per_g": rate}


def fetch() -> dict[str, Any]:
    try:
        resp = polite_request(
            "GET", URL, source="malabar", headers={"Referer": _REFERER}, timeout=20
        )
        return parse(resp.json())
    except ValueError as exc:
        raise SourceStructureError("malabar silver: the answer is not JSON") from exc


def ibja_per_g(path: Path) -> tuple[str, float] | None:
    """(date, rupees per gram) of IBJA's latest rate, as the page shows it."""
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return str(d["date"]), float(d["per_kg"]) / 1000
    except (OSError, ValueError, KeyError, TypeError):
        return None


def problems(
    row: dict[str, Any],
    today: date,
    ibja: tuple[str, float] | None,
    history: list[dict[str, Any]],
) -> list[str]:
    """Why ``row`` must not be used. An empty list means it passed every check."""
    out = []
    age = (today - date.fromisoformat(row["date"])).days
    if age < 0:
        out.append("dated in the future")
    if age > MAX_AGE_DAYS:
        out.append(f"{age} days old")
    if ibja is None:
        out.append("no IBJA rate to compare with")
        return out
    ratio = row["per_g"] / ibja[1]
    if not MIN_RATIO <= ratio <= MAX_RATIO:
        out.append("too far from IBJA's rate")
    before = [h for h in history if h["date"] < row["date"] and h.get("ibja_per_g")]
    if before:
        last = before[-1]
        step = row["per_g"] / last["per_g"] - 1
        if abs(step - (ibja[1] / last["ibja_per_g"] - 1)) > MAX_STEP:
            out.append("a step of over 15% that IBJA's rate did not make")
    return out


def flag_on(flags: Path = FLAGS) -> bool:
    """The flag as the page reads it. Anything unclear means off."""
    try:
        text = flags.read_text(encoding="utf-8")
    except OSError:
        return False
    return re.findall(rf"^\s*{FLAG}:\s*(\w+),", text, re.MULTILINE) == ["true"]


def load(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows = json.loads(path.read_text(encoding="utf-8"))["rows"]
    if not isinstance(rows, list):
        raise ValueError("the shop-rate store has no list of rows")
    return rows


def _write(path: Path, data: dict[str, Any]) -> None:
    text = json.dumps(data, separators=(",", ":")) + "\n"
    if not path.exists() or path.read_text(encoding="utf-8") != text:
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(text, encoding="utf-8", newline="\n")
        tmp.replace(path)


def publish(rows: list[dict[str, Any]], today: date, public: Path, show: bool) -> None:
    """The page's file: the newest stored rate while it is fresh and the flag is on, else no file."""
    fresh = rows and (today - date.fromisoformat(rows[-1]["date"])).days <= MAX_AGE_DAYS
    if not show or not fresh:
        public.unlink(missing_ok=True)
        return
    last = {k: rows[-1][k] for k in ("date", "time", "per_g")}
    _write(public, {"schema": 1, "source": SOURCE, "purity": PURITY, **last})


def tally(rows: list[dict[str, Any]], today: date) -> str:
    """The daily line: days stored of days passed, and the usual gap to IBJA's rate. No rate."""
    if not rows:
        return "0 day(s) stored"
    first = date.fromisoformat(rows[0]["date"])
    said = f"{len(rows)} day(s) stored of {(today - first).days + 1} since {first}"
    gaps = [r["per_g"] / r["ibja_per_g"] - 1 for r in rows if r.get("ibja_per_g")]
    if len(gaps) >= MIN_DAYS_FOR_GAP:
        said += f"; median gap to IBJA's rate {median(gaps):+.0%}"
    return said


def update(now: datetime, store: Path, public: Path, ibja_file: Path, show: bool) -> str:
    """One run. Returns what happened, in words that carry no rate."""
    now = now.astimezone(IST)
    today = now.date()
    rows = load(store)
    if rows and rows[-1]["date"] >= today.isoformat():
        said = "today's rate is already stored; no request made"
    elif now.time() < FIRST_READ:
        said = "before the time the day's rate is set; no request made"
    else:
        row = fetch()
        ibja = ibja_per_g(ibja_file)
        bad = problems(row, today, ibja, rows)
        if bad:
            said = f"rate not used: {'; '.join(bad)}"
        elif rows and row["date"] <= rows[-1]["date"]:
            said = "no newer rate listed"
        else:
            assert ibja is not None  # problems() refuses a row without it
            rows.append(
                {
                    **row,
                    "ibja_date": ibja[0],
                    "ibja_per_g": round(ibja[1], 3),
                    "read_at": now.astimezone(UTC).isoformat(timespec="seconds"),
                }
            )
            _write(store, {"schema": 1, "source": SOURCE, "rows": rows})
            said = "a new rate stored"
    publish(rows, today, public, show)
    return f"{said}; {tally(rows, today)}"


def probe(now: datetime, ibja_file: Path) -> dict[str, Any]:
    """Read once and say how it went, without the rate: for a reliability check whose log is public."""
    out: dict[str, Any] = {
        "read_at": now.astimezone(UTC).isoformat(timespec="seconds"),
        "ok": False,
    }
    try:
        row = fetch()
    except (SourceNetworkError, SourceStructureError) as exc:
        return {**out, "error": f"{type(exc).__name__}: {exc}"[:200]}
    bad = problems(row, now.astimezone(IST).date(), ibja_per_g(ibja_file), [])
    return {**out, "ok": not bad, "listed": f"{row['date']} {row['time']} IST", "problems": bad}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="One jeweller's listed 999 silver rate")
    ap.add_argument(
        "--probe", action="store_true", help="read and check, print no rate, write nothing"
    )
    args = ap.parse_args(argv)
    if not is_enabled("malabar"):
        logger.info("silver shop rate: malabar is switched off; nothing read")
        PUBLIC.unlink(missing_ok=True)
        return 0
    now = datetime.now(UTC)
    if args.probe:
        print(json.dumps(probe(now, IBJA_RATE)))
        return 0
    if STORE_ENC.exists() and not STORE.exists():
        logger.warning("silver shop rate: the store was not decrypted in this run; nothing updated")
        return 1
    try:
        logger.info("silver shop rate: %s", update(now, STORE, PUBLIC, IBJA_RATE, flag_on()))
    except (SourceNetworkError, SourceStructureError, ValueError, KeyError) as exc:
        logger.warning("silver shop rate: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    raise SystemExit(main())
