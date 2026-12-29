"""ml.silver_live -- the silver page's forecast (ADR 088). OFF until the one look passes.

``PROMOTED`` names the version that passed and which of the two registered ranges it is shown with (ADR 088's
own, or that of its addendum 1). It is None here: ``main`` then reads nothing, fetches nothing and writes nothing. ``scripts/apply_adr088_look.py`` sets it from a committed look, together with the page's flag.

Switched on, every price run (check-price.yml, right after the silver rate):

  1. notes how the forecasts already shown turned out, and demotes the forecast if ADR 088 point 8 says so;
  2. forecasts IBJA's next rate at the latest registered issue time, with the shadow's own function
     (``ml.shadow_088``), so the number shown is the number that was tested.

Files, both public. The second holds no rate, only ratios: the takedown of ADR 059 must not have to reach it.
  * ``data/silver_forecast.json``: the forecast, its range and the look's measured record; ``forecast`` is null
    when there is none to show;
  * ``data/silver_forecast_live.json``: one entry per day, the last forecast shown before that day's afternoon
    rate, and the demotion, which is final.
"""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from ml import shadow_088 as sh

logger = logging.getLogger(__name__)

# ("fit", "one" or "half", "first" or "second"), set only by scripts/apply_adr088_look.py
PROMOTED: tuple[str, str] | None = None

ROOT = Path(__file__).resolve().parent.parent
LOOK = Path("reports") / "adr088" / "look.json"
FORECAST = "silver_forecast.json"
LIVE = "silver_forecast_live.json"
POINT_DAYS = 20  # RULE["demotion"]["point"]
# A rate that is due may still be on its way: until then no forecast is made that would treat it as skipped.
# The page hides a forecast when that time is over as well.
WAIT = timedelta(hours=6)
# IBJA publishes nothing on central government holidays. These are the ones with a fixed date; the others are not
# known here in advance, and before one the forecast is made for a rate that will not come.
HOLIDAYS = {(1, 26), (8, 15), (10, 2), (12, 25)}


def issue_time(now: datetime) -> datetime:
    """The latest registered issue time at or before ``now``."""
    return max(
        s
        for back in range(5)
        for hm in sh.SLOTS
        if (s := sh._at(now.date() - timedelta(days=back), hm)) <= now and s.weekday() < 5
    )


def _publications(around: datetime) -> list[tuple[datetime, str]]:
    days = [around.date() + timedelta(days=k) for k in range(-5, 6)]
    return sorted(
        (sh._at(d, hm), k)
        for d in days
        if d.weekday() < 5 and (d.month, d.day) not in HOLIDAYS
        for k, hm in sh.PUBLISH.items()
    )


def forecast(
    fixes: list[sh.Fix], bars: pd.DataFrame, now: datetime, promoted: tuple[str, str]
) -> dict[str, Any] | None:
    """The promoted forecast of the next rate, in ln price against the last one; None when there is none."""
    model, band = promoted
    s = issue_time(now)
    known = [f for f in fixes if f.at <= s]
    if not known:
        return None
    last = known[-1]
    due = max(p for p in _publications(s) if p[0] <= s)
    if last.at < due[0] and now - due[0] < WAIT:
        return None
    at, kind = min(p for p in _publications(s) if p[0] > s)
    world = sh.World(bars)
    # A day ahead, because the shadow, which runs later, also learns from the rates of the issue day itself.
    done = [
        e
        for e in sh.build(known, world, now + timedelta(days=1))
        if not e["void"] and e["skip"] is None
    ]
    # Its own rate is not known yet: the last one stands in, and only the unused error ``z`` depends on it.
    target = sh.Fix(at, kind, at.date(), last.rate)
    e = sh._entry(s, last, target, sh.beta_pairs(known, world), world, done)
    if e["skip"] is not None:
        return None
    half = {"first": e[model]["half"], "second": e["second"][model]}[band]
    if half is None or e["hold"]["half"] is None:
        return None
    return {
        "issued_at": e["slot_utc"],
        "base": {"date": last.day.isoformat(), "fix": last.kind.lower()},
        "target": {"date": at.date().isoformat(), "fix": kind.lower()},
        "target_at": e["target_at"],
        "until": sh._iso(at + WAIT),
        "last": last.rate,
        "centre": e[model]["centre"],
        "half": half,
        "hold_half": e["hold"]["half"],
    }


# -- the live record -------------------------------------------------------------------------------


def note_outcomes(live: dict[str, Any], fixes: list[sh.Fix]) -> None:
    """Add to the last forecast shown before each day's afternoon rate how far that rate moved (ln)."""
    rate = {(f.day.isoformat(), f.kind.lower()): f.rate for f in fixes}
    for day, e in live["days"].items():
        base = (e["base"]["date"], e["base"]["fix"])
        if e["move"] is None and (day, "pm") in rate and base in rate:
            e["move"] = math.log(rate[day, "pm"] / rate[base])


def demotion(days: dict[str, dict[str, Any]]) -> str | None:
    """Why the forecast must go (ADR 088, point 8), or None. Raises on a day that cannot be scored."""
    from ml import band_monitor

    scored = [e for _, e in sorted(days.items()) if e["move"] is not None]
    move = [e["move"] for e in scored]
    band = band_monitor.status(
        [
            {"err": y - e["centre"], "half": e["half"], "replaced_half": e["hold_half"]}
            for y, e in zip(move, scored, strict=True)
        ]
    )
    if band["breach"]:
        return "range"
    ours = sum(abs(y - e["centre"]) for y, e in zip(move, scored, strict=True))
    if len(scored) >= POINT_DAYS and ours >= sum(abs(y) for y in move):
        return "error"
    return None


def _load_live(path: Path, promoted: tuple[str, str]) -> dict[str, Any]:
    if not path.exists():
        return {
            "schema": 1, "rule_sha256": sh.RULE_SHA256, "model": promoted[0], "range": promoted[1],
            "demoted": None, "days": {},
        }  # fmt: skip
    live = json.loads(path.read_text(encoding="utf-8"))  # unreadable: raises, never started afresh
    if live["rule_sha256"] != sh.RULE_SHA256 or (live["model"], live["range"]) != promoted:
        raise ValueError(f"{path.name} belongs to another forecast")
    return live


def _record(look: dict[str, Any], promoted: tuple[str, str]) -> dict[str, Any]:
    """What the page says the test measured."""
    model, band = promoted
    if (
        look["promoted"] != {"version": model, "range": band}
        or look["rule_sha256"] != sh.RULE_SHA256
        or look["second"]["rule_b_sha256"] != sh.RULE_B_SHA256
    ):
        raise ValueError("the promoted version did not win the committed look")
    m = look["models"]
    held = m[model] if band == "first" else look["second"]["models"][model]
    return {
        "days": look["dates"],
        "miss_pct": round(m[model]["mae_pct"], 2),
        "no_change_miss_pct": round(m["hold"]["mae_pct"], 2),
        "held_pct": round(100 * held["coverage"]),
    }


def page_file(f: dict[str, Any] | None, record: dict[str, Any]) -> dict[str, Any]:
    shown = None
    if f is not None:
        rate = {
            k: round(f["last"] * math.exp(f["centre"] + d * f["half"]))
            for k, d in (("low", -1), ("per_kg", 0), ("high", 1))
        }
        base = {**f["base"], "per_kg": round(f["last"])}  # the page shows it beside this rate only
        shown = {**{k: f[k] for k in ("issued_at", "target", "until")}, "base": base, **rate}
    return {"schema": 1, "forecast": shown, "record": record}


def run(
    now: datetime,
    root: Path = ROOT,
    fetch: Callable[[], pd.DataFrame | None] = sh.fetch_bars,
    promoted: tuple[str, str] | None = None,
) -> str:
    """One price run; returns what it did. Any error leaves the page without a forecast and is raised."""
    from ml.demotion import atomic_write_text

    promoted = promoted or PROMOTED
    if promoted is None:
        return "off"
    page, live_path = root / "data" / FORECAST, root / "data" / LIVE

    def write(path: Path, d: dict[str, Any]) -> None:
        atomic_write_text(path, json.dumps(d, indent=1, sort_keys=True) + "\n")

    try:
        if sh.rule_hash() != sh.RULE_SHA256 or sh.rule_b_hash() != sh.RULE_B_SHA256:
            raise RuntimeError("an ADR 088 rule no longer hashes to its registered value")
        record = _record(json.loads((root / LOOK).read_text(encoding="utf-8")), promoted)
        live = _load_live(live_path, promoted)
        fixes = sh.fixes_from(pd.read_parquet(root / "data" / sh.RATES))
        note_outcomes(live, fixes)
        if live["demoted"] is None and (why := demotion(live["days"])):
            live["demoted"] = {"on": sh._iso(now), "why": why}
        if live["demoted"] is not None:
            write(live_path, live)
            write(page, page_file(None, record))
            return f"demoted ({live['demoted']['why']})"
        try:
            bars = fetch()
        except Exception as exc:  # Yahoo fails now and then; what is shown stays
            logger.warning("silver forecast: no bars (%s)", type(exc).__name__)
            bars = None
        f = None if bars is None or bars.empty else forecast(fixes, bars, now, promoted)
        if f is None:  # what is shown stays: the page hides it once a newer rate is out
            write(live_path, live)
            return "no new forecast"
        if f["target"]["fix"] == "pm" and now < sh._at(
            date.fromisoformat(f["target"]["date"]), sh.PUBLISH["PM"]
        ):
            kept = ("issued_at", "base", "centre", "half", "hold_half")
            live["days"][f["target"]["date"]] = {**{k: f[k] for k in kept}, "move": None}
        write(live_path, live)
        write(page, page_file(f, record))
        return f"forecast issued for {f['target']['date']} {f['target']['fix']}"
    except Exception:
        page.unlink(missing_ok=True)
        raise


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    logger.info("silver forecast: %s", run(datetime.now(UTC)))


if __name__ == "__main__":
    main()
