"""ml.live_accuracy -- "How accurate is it?": what each forecast window has done since it went live.

Per window, from its own live record only: the live days, the average miss, what "no change" (the last official
rate stays) would have missed by, and how often the official rate landed inside the 80% range of that forecast. Rs per gram of 22K,
official (IBJA) rate. A window is left out until it has MIN_DAYS live days (GG, 2026-12-30), and nothing at all is
published while the flag ``accuracy_by_window`` in flags.js is off.

It adds up what the live monitors already hold (ml/live_monitor.py, ml/hourly_live.py, ml/adr082_live.py) and decides
nothing. No shadow record is read.
"""

from __future__ import annotations

import logging
import math
import re
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

FLAG = "accuracy_by_window"
FLAGS_JS = Path(__file__).resolve().parent.parent / "flags.js"
MIN_DAYS = 10
WINDOWS = ("after_us_close", "after_morning_rate", "after_afternoon_rate")


def flag_on(flags_js: Path = FLAGS_JS) -> bool:
    """The flag as the page reads it. Anything unclear means off."""
    try:
        text = flags_js.read_text(encoding="utf-8")
    except (OSError, ValueError):  # a file that is not text raises a ValueError
        return False
    return re.findall(rf"^\s*{FLAG}:\s*(\w+),", text, re.MULTILINE) == ["true"]


def window_summary(misses: list[tuple[float, float]], hits: list[bool]) -> dict[str, int] | None:
    """``misses``: (|rate - forecast|, |rate - last rate|) per live day. None below MIN_DAYS."""
    n = len(misses)
    if not all(math.isfinite(a) and math.isfinite(b) for a, b in misses):
        raise ValueError("a live miss is not a number")
    if n < MIN_DAYS or len(hits) < MIN_DAYS:
        return None
    return {
        "days": n,
        "miss": round(sum(a for a, _ in misses) / n),
        "miss_no_change": round(sum(b for _, b in misses) / n),
        "range_days": len(hits),
        "range_held": sum(hits),
    }


def _as_shown(folds: list[dict]) -> dict[str, int] | None:
    """A window whose folds carry the forecast and the range that were shown."""
    from ml import hourly_live

    return window_summary(
        [(abs(f["pm1"] - f["pred"]), abs(f["pm1"] - f["pm0"])) for f in folds],
        hourly_live.range_hits(folds),
    )


def saved_daytime(entries: list[dict]) -> dict[str, dict[str, int]]:
    """The hourly model's windows over every saved forecast, where that differs from the ones shown."""
    from ml import adr082_live, hourly_live

    out = {}
    for w in hourly_live.WINDOWS:
        every = hourly_live.build_folds(entries, w, saved=True)
        if w in adr082_live.PROMOTED_P4 or every == hourly_live.build_folds(entries, w):
            continue
        if one := _as_shown(every):
            out[w] = one
    return out


def summary(live_folds: list[dict], entries: list[dict]) -> dict[str, dict[str, int]]:
    """Every window with enough live days. ``live_folds``: the evening model's record; ``entries``: the live record
    of the hourly model and of P4, which takes over a window once it is promoted there (ADR 082)."""
    from ml import adr082_live, hourly_live, live_monitor

    out: dict[str, dict[str, int]] = {}
    for window in WINDOWS:
        if window in adr082_live.PROMOTED_P4:
            folds = adr082_live.build_folds(entries, window)
        elif window in hourly_live.WINDOWS:
            folds = hourly_live.build_folds(entries, window)
        else:
            days = live_monitor.live_days(live_folds)
            misses = [
                (abs(f["pm1"] - f["pm0"] * math.exp(f["ret"])), abs(f["pm1"] - f["pm0"]))
                for f in days
            ]
            one = window_summary(misses, live_monitor.live_range_hits(live_folds))
            if one:
                out[window] = one
            continue
        if one := _as_shown(folds):
            out[window] = one
    return out


def public_block(
    live_folds: list[dict] | None,
    ctx: dict[str, Any] | None,
    flags_js: Path = FLAGS_JS,
    recomputed: list[dict] | None = None,
) -> dict[str, Any] | None:
    """What ``forecast.json`` carries, or None: flag off, an unreadable live record, or any error. Never raises.

    ``live_folds``: the evening model's record as visitors saw it (ADR 091). ``recomputed``: the same days
    computed again from the settlement price, published beside it under its own name and not shown on the page."""
    try:
        if live_folds is None or not flag_on(flags_js) or ctx is None or ctx.get("failed"):
            return None
        out = {
            "schema": 1,
            "min_days": MIN_DAYS,
            "windows": summary(live_folds, ctx.get("entries") or []),
        }
        if recomputed is not None and recomputed != live_folds:
            out["recomputed_series"] = {
                "note": "the evening forecast computed again from the 13:30 New York price (ADR 091)",
                **(summary(recomputed, []).get("after_us_close") or {}),
            }
        if saved := saved_daytime(ctx.get("entries") or []):
            out["saved_daytime_series"] = {
                "note": "every daytime forecast saved, also those the page never showed (ADR 091)",
                **saved,
            }
        return out
    except Exception as exc:
        logger.error("live accuracy not published (%s)", type(exc).__name__)
        return None
