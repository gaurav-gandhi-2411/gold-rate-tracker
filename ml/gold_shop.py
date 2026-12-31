"""Another jeweller's listed 22K rate for the page, for when Tanishq's has not been read (GG, 2026-12-30).

    python -m ml.gold_shop

Takes the newest Malabar rate that ``ml/shadow_fusion.py`` has just stored (no request of its own) and writes
``data/gold_shop.json``, ONLY while the flag ``gold_shop_fallback`` in flags.js is on. The page shows it in place of
the estimate when Tanishq's last reading is older than the freshness limit and older than this rate. It is a displayed
price only, never an input to any forecast.

Off, taken down in ``config/retailers.json`` (ADR 059), too old, or too far from the page's own figure: no file, and an
old one is removed.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from ml.fusion_snapshot_store import STORE_PATH, load_snapshots
from ml.retailers import is_enabled

ROOT = Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "data" / "gold_shop.json"
FORECAST = ROOT / "data" / "forecast.json"
FLAGS = ROOT / "flags.js"
FLAG = "gold_shop_fallback"
SOURCE = "Malabar Gold & Diamonds, listed rate for 22K gold"
MAX_AGE = timedelta(hours=36)  # RETAILER_READING_MAX_AGE_H in app.js
MAX_DEVIATION = 0.12  # TANISHQ_IBJA_MAX_DEVIATION in app.js

logger = logging.getLogger(__name__)


def flag_on(flags: Path = FLAGS) -> bool:
    """The flag as the page reads it. Anything unclear means off."""
    try:
        text = flags.read_text(encoding="utf-8")
    except OSError:
        return False
    return re.findall(rf"^\s*{FLAG}:\s*(\w+),", text, re.MULTILINE) == ["true"]


def newest(store: Path) -> tuple[datetime, float] | None:
    """(when the jeweller set it, rupees per gram) of the last stored Malabar rate that names its time. A row without
    one carries the moment of our read, with microseconds: its age is not known, so it is not used."""
    df = load_snapshots(store)
    df = df[(df["source"] == "malabar") & df["city"].isna()]
    rows = []
    for at, rate in zip(df["observed_at"], df["rate_22k"], strict=True):
        when = datetime.fromisoformat(str(at))
        if when.microsecond == 0:
            rows.append((when.astimezone(UTC), float(rate)))
    return max(rows) if rows else None


def page_figure(forecast: Path) -> float | None:
    try:
        value = json.loads(forecast.read_text(encoding="utf-8"))["current_22k"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return float(value) if isinstance(value, int | float) and value > 0 else None


def public_row(
    now: datetime, row: tuple[datetime, float] | None, figure: float | None
) -> tuple[dict[str, Any] | None, str]:
    """What the page gets, or None and why not. The words carry no rate."""
    if row is None:
        return None, "no stored rate"
    at, rate = row
    if not timedelta(0) <= now - at <= MAX_AGE:
        return None, "the stored rate is too old or dated in the future"
    if figure is None:
        return None, "no figure of our own to check it against"
    if not abs(rate - figure) / figure <= MAX_DEVIATION:  # not a number fails too
        return None, "too far from our own figure"
    listed = at.isoformat().replace("+00:00", "Z")
    return {
        "schema": 1,
        "source": SOURCE,
        "karat": "22k",
        "listed_at": listed,
        "per_g": rate,
    }, "published"


def main(
    public: Path = PUBLIC,
    store: Path = STORE_PATH,
    forecast: Path = FORECAST,
    now: datetime | None = None,
) -> int:
    if not is_enabled("malabar") or not flag_on():
        public.unlink(missing_ok=True)
        logger.info("gold shop rate: switched off")
        return 0
    row, said = public_row(now or datetime.now(UTC), newest(store), page_figure(forecast))
    if row is None:
        public.unlink(missing_ok=True)
    else:
        tmp = public.with_name(public.name + ".tmp")
        tmp.write_text(json.dumps(row) + "\n", encoding="utf-8", newline="\n")
        tmp.replace(public)
    logger.info("gold shop rate: %s", said)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    raise SystemExit(main())
