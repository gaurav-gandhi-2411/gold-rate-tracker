"""forecast.json -> "narrowing": the data the narrowing-range card reads (#4682, brief A3).

The card (app.js, NARROWING-RANGE CARD section) is behind the flag ``narrowing_range`` in flags.js,
which stays OFF until an ADR 082 band passes its promotion rule (GG pre-approved turning it on then).
This module is the producer, behind the same flag: ``attach`` adds the block only when

1. flags.js has ``narrowing_range: true`` (one source of truth for the page and the producer), and
2. a source file exists (``data/narrowing_source.json``), written by the promoted band's writer.

Neither holds today, so ``attach`` returns the forecast unchanged and forecast.json is byte-identical
to what it was (pinned by tests/test_narrowing_block.py). The source writer is deliberately NOT here:
the ADR 082 effect guard (tests/test_adr082_effect_guard.py) forbids any module but the shadow writer
from reading the shadow before its look, so connecting the promoted band to this file belongs to the
promotion PR (brief A2), which changes that guard by GG's decision, never this one.

Source file (all prices are IBJA's 916 (22K) rate in rupees per gram, the unit of next_fix.base_ibja):

    {"band": "E3c" | "R4c", "target_kind": "am" | "pm", "target_fix_at": ISO,
     "slots": [{"issue_at": ISO, "lo": n, "hi": n, "centre": n}, ...],   # ascending, may be []
     "next_issue_at": ISO | null,
     "live_days": [{"lo": n, "hi": n, "fix": n}, ...]}   # one per live day: the latest range shown
                                                          # before that day's fix, and the fix

``centre`` is P4's point value. The source leaves it out until P4 passes its own rule (GG, 2026-12-26:
the card shows the range only), and the block and the page then carry none.

The block is validated against the same rules as app.js ``narrowingValidate`` before it is written;
an invalid block is never written (logged instead), because the page would refuse it anyway.
"""

from __future__ import annotations

import json
import logging
import math
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, TypeGuard

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
FLAGS_JS = ROOT / "flags.js"
SOURCE_NAME = "narrowing_source.json"
FLAG = "narrowing_range"

# Mirrors of app.js (NARROWING_* constants); tests/test_narrowing_block.py reads app.js and pins them.
MAX_AGE = timedelta(hours=3)
FUTURE_SKEW = timedelta(minutes=5)
MAX_HORIZON_H = 48.0
HOURS_TOLERANCE_H = 0.25
MAX_SLOTS = 12
BANDS = ("E3c", "R4c")
UNIT = "rs_per_g_22k"
ISO_UTC = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})$")


def flag_on(flags_js: str) -> bool:
    """True only if flags.js sets ``narrowing_range: true``; absent or anything else is off."""
    m = re.search(rf"\b{FLAG}\s*:\s*(true|false)\b", flags_js)
    return bool(m and m.group(1) == "true")


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(s: Any) -> datetime | None:
    if not isinstance(s, str) or not ISO_UTC.match(s):
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def _num(x: Any) -> TypeGuard[float]:
    return isinstance(x, int | float) and not isinstance(x, bool) and math.isfinite(x)


def _int(x: Any) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def is_valid(block: Any, now: datetime) -> bool:
    """The rules of app.js ``narrowingValidate``, in Python (same order, same bounds)."""
    if not isinstance(block, dict):
        return False
    issued = _parse(block.get("issued_at"))
    if issued is None:
        return False
    age = now - issued
    if age > MAX_AGE or age < -FUTURE_SKEW:
        return False
    if block.get("target_kind") not in ("am", "pm"):
        return False
    fix = _parse(block.get("target_fix_at"))
    if fix is None or fix <= issued or fix - issued > timedelta(hours=MAX_HORIZON_H):
        return False
    if block.get("band") not in BANDS or block.get("unit") != UNIT:
        return False
    nxt = block.get("next_issue_at")
    if nxt is not None:
        nt = _parse(nxt)
        if nt is None or nt <= issued:
            return False
    if "live_record" not in block:
        return False
    lr = block["live_record"]
    if lr is not None:
        if not isinstance(lr, dict) or not _int(lr.get("n")) or not _int(lr.get("k")):
            return False
        if lr["n"] < 0 or lr["k"] < 0 or lr["k"] > lr["n"] or lr["n"] > 100000:
            return False
    slots = block.get("slots")
    if not isinstance(slots, list) or len(slots) > MAX_SLOTS:
        return False
    prev: datetime | None = None
    for s in slots:
        if not isinstance(s, dict):
            return False
        t = _parse(s.get("issue_at"))
        if t is None or (prev is not None and t <= prev) or t > fix:
            return False
        h = s.get("hours_to_fix")
        if not _num(h) or h < 0 or h > MAX_HORIZON_H:
            return False
        if abs(h - (fix - t).total_seconds() / 3600) > HOURS_TOLERANCE_H:
            return False
        lo, hi = s.get("lo"), s.get("hi")
        if not (_num(lo) and _num(hi)):
            return False
        if not (lo > 0 and hi > lo and hi < 1e6):
            return False
        if "centre" in s and not (_num(s["centre"]) and lo <= s["centre"] <= hi):
            return False
        prev = t
    return not (slots and _parse(slots[-1]["issue_at"]) != issued)


def live_record(live_days: list[dict[str, Any]]) -> dict[str, int] | None:
    """n = live days scored, k = days the fix landed inside the latest range shown before it
    (inclusive ends). None when there is no live day yet: the page then shows no coverage line."""
    days = [
        d
        for d in live_days
        if isinstance(d, dict) and all(_num(d.get(k)) for k in ("lo", "hi", "fix"))
    ]
    if not days:
        return None
    return {"n": len(days), "k": sum(1 for d in days if d["lo"] <= d["fix"] <= d["hi"])}


def build(source: dict[str, Any], now: datetime) -> dict[str, Any] | None:
    """The forecast.json block from a source record, or None if it would not pass the page's rules.

    ``issued_at`` is the last slot's issue time (the page requires that); with no slot yet it is
    ``now`` (the "empty" state, which the page shows with ``next_issue_at``). Prices are rounded to
    whole rupees, as every other price on the page."""
    try:
        fix = _parse(source["target_fix_at"])
        if fix is None:
            return None
        slots = []
        for s in source.get("slots", []):
            t = _parse(s["issue_at"])
            prices = [k for k in ("lo", "hi", "centre") if k != "centre" or k in s]
            if t is None or not all(_num(s.get(k)) for k in prices):
                return None  # a price must already be a number: no coercion of "11479" or True
            slots.append(
                {
                    "issue_at": _iso(t),
                    "hours_to_fix": round((fix - t).total_seconds() / 3600, 2),
                    **{k: round(float(s[k])) for k in prices},
                }
            )
        block = {
            "issued_at": slots[-1]["issue_at"] if slots else _iso(now),
            "target_kind": source["target_kind"],
            "target_fix_at": _iso(fix),
            "band": source["band"],
            "unit": UNIT,
            "slots": slots,
            "next_issue_at": source.get("next_issue_at"),
            "live_record": live_record(source.get("live_days", [])),
        }
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    return block if is_valid(block, now) else None


def attach(
    forecast: dict[str, Any],
    now: datetime,
    *,
    flags_js: str | None = None,
    source_path: Path | None = None,
) -> dict[str, Any]:
    """Return ``forecast`` with the ``narrowing`` block added when the flag is on and a valid source
    exists; otherwise ``forecast`` itself, unchanged (the same object). Never raises."""
    try:
        text = FLAGS_JS.read_text(encoding="utf-8") if flags_js is None else flags_js
        if not flag_on(text):
            return forecast
        path = source_path if source_path is not None else ROOT / "data" / SOURCE_NAME
        if not path.is_file():
            logger.info("narrowing: flag on but no %s yet; block not written", path.name)
            return forecast
        block = build(json.loads(path.read_text(encoding="utf-8")), now)
    except Exception as exc:  # a card's data must never stop the forecast from being written
        logger.warning("narrowing: block not written (%s)", exc)
        return forecast
    if block is None:
        logger.warning("narrowing: source fails the page's rules; block not written")
        return forecast
    return {**forecast, "narrowing": block}
