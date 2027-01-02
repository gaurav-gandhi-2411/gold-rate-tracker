"""ml.published_record -- what visitors were shown each evening, scored beside P3's re-computed record (ADR 091).

P3's record (``folds`` in data/nextfix_p3_oos.json) is built when the official rate arrives: it computes the forecast
again from the day's settlement price (13:30 in New York). The page showed a forecast made after 22:15 UTC from a later
gold price. Over the 49 evenings to 2026-12-31 the first forecast shown missed by Rs.103.4 per gram and the re-computed
one by Rs.112.2 (docs/analysis/P3_LIVE_DIAGNOSIS_2027-01.md). From ``PUBLISHED_FROM`` on, the live record scores the FIRST
forecast the page showed for the evening; the re-computed series stays in the same file, unchanged.

``published`` in that file: {"from": day, "entries": [{d0, logged_at, base, pred, half_width, p_up}], "pending": entry}.
The run that makes a forecast only proposes it (``pending``). It becomes an entry when data/forecast.json, the page's
file, carries that same forecast (``confirm``, after the file is written and again at the next run). Both files are in
one commit, so a run whose data never reaches master leaves no entry. The first entry of an evening is never replaced.

Read by: the demotion monitors, the "How accurate is it?" section and the past-days chart. NOT read by: the
forecast and its range, rule v7 (ADR 072), W2 (ADR 074) and the looks of ADR 082, which keep the re-computed series.
"""

from __future__ import annotations

import json
import logging
import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

PUBLISHED_FROM = "2027-01-04"  # the first decision day scored as published (GG, 2027-01-01)
WINDOW_OPENS = (22, 15)  # ml.nextfix.US_CLOSE_UTC; a test pins the two equal
MODE = "after_us_close"


def load(path: Path) -> dict[str, Any]:
    """{"from": day or None, "entries": [...]}. A file without the key, or no file: nothing published yet. A
    malformed one raises: the monitor then fails closed to the hold figure (rule 98a)."""
    if not path.exists():
        return {"from": None, "entries": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    pub = data.get("published") if isinstance(data, dict) else None
    if pub is None:
        return {"from": None, "entries": []}
    date.fromisoformat(pub["from"])
    for e in pub["entries"]:
        date.fromisoformat(e["d0"])
        sane = all(math.isfinite(e[k]) and e[k] > 0 for k in ("base", "pred", "half_width"))
        if not sane or not 0 <= e["p_up"] <= 1:
            raise ValueError("malformed published entry")
    return pub


def start(pub: dict[str, Any], now: datetime) -> dict[str, Any]:
    """Fix the first day once: PUBLISHED_FROM, or the first evening not yet begun if this code runs later than
    that. An evening already under way may have been shown before this code could record it."""
    if pub["from"] is not None:
        return pub
    utc = now.astimezone(UTC)
    begun = (utc.hour, utc.minute) >= WINDOW_OPENS
    first = (utc.date() + timedelta(days=int(begun))).isoformat()
    return {**pub, "from": max(PUBLISHED_FROM, first)}


def propose(pub: dict[str, Any], fc: dict[str, Any], version: str, now: datetime) -> dict[str, Any]:
    """Put this run's forecast forward if it can be the first one P3 shows for its evening."""
    pub = {k: v for k, v in pub.items() if k != "pending"}
    p4 = fc.get("p4")
    if (
        fc.get("active") is not True
        or fc.get("mode") != MODE
        or fc.get("model_version") != version
        or (isinstance(p4, dict) and p4.get("live") is True)  # P4's own record scores that one
        or pub["from"] is None
        or fc["base_date"] < pub["from"]
        or any(e["d0"] == fc["base_date"] for e in pub["entries"])
    ):
        return pub
    entry = {
        "d0": fc["base_date"],
        "logged_at": now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "base": float(fc["base"]),
        "pred": float(fc["pred"]),
        "half_width": float(fc["half_width"]),
        "p_up": float(fc["p_up"]),
    }
    return {**pub, "pending": entry}


def confirm(pub: dict[str, Any], page: Any) -> dict[str, Any]:
    """Turn the proposed forecast into an entry if ``page`` (data/forecast.json) shows it, else drop it."""
    e = pub.get("pending")
    if e is None:
        return pub
    pub = {k: v for k, v in pub.items() if k != "pending"}
    nf = page.get("next_fix") if isinstance(page, dict) else None
    if (
        not isinstance(nf, dict)
        or nf.get("active") is not True
        or nf.get("mode") != MODE
        or (nf.get("base_date"), nf.get("predicted_ibja")) != (e["d0"], e["pred"])
        or any(x["d0"] == e["d0"] for x in pub["entries"])
    ):
        return pub
    return {**pub, "entries": sorted([*pub["entries"], e], key=lambda x: x["d0"])}


def live_series(folds: list[dict], pub: dict[str, Any]) -> list[dict]:
    """The record as visitors saw it. Before ``from``: each fold as it is. From then on: the first published
    forecast and range; an evening without one keeps its re-computed fold, marked as a re-run (not shown = not
    live). A day already marked as a re-run stays one: the unpublished-days file wins over an entry. The official
    rates are always the fold's own."""
    if pub["from"] is None:
        return folds
    shown = {e["d0"]: e for e in pub["entries"]}
    out = []
    for f in folds:
        e = shown.get(f["d0"])
        if f["d0"] < pub["from"]:
            out.append(f)
        elif e is None:
            out.append({**f, "retro": True})
        else:
            new = {"ret": math.log(e["pred"] / f["pm0"]), "p_up": e["p_up"]}
            new["retro"] = f.get("retro") is not False
            out.append({**f, **new, "pred": e["pred"], "half_width": e["half_width"]})
    return out


def shown_hit(f: dict) -> bool | None:
    """Did the official rate land inside the range that was SHOWN? None for a fold that is not a published one."""
    if "half_width" not in f:
        return None
    return abs(f["pm1"] - f["pred"]) <= f["half_width"]


def window_hits(series: list[dict], hits: list[bool] | None) -> list[bool] | None:
    """ADR 068's range rule: ``hits`` (``evaluate``'s list, one per fold, oldest first, ending at the last fold)
    with the published evenings judged on the range that was shown."""
    if hits is None:
        return None
    tail = series[len(series) - len(hits) :]
    return [h if (s := shown_hit(f)) is None else s for f, h in zip(tail, hits, strict=True)]


def missing(folds: list[dict], pub: dict[str, Any]) -> list[str]:
    """Evenings since ``from`` with an official rate and no published forecast (days only, for the run log)."""
    have = {e["d0"] for e in pub["entries"]}
    return [
        f["d0"] for f in folds if pub["from"] and f["d0"] >= pub["from"] and f["d0"] not in have
    ]
