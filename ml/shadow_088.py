"""ml.shadow_088 -- ADR 088: the silver forecast's forward shadow. Nothing here reaches the page.

Every definition is in ml/experiment_family_088.py (frozen; its hash is checked on every run). Each entry also carries
``second``: the half-widths of addendum 1's range (ml/experiment_family_088b.py, frozen the same way). The record is encrypted
(ADR 060) and kept on the ``shadow-data`` branch by its workflow; nobody reads it before the one look
(tests/test_adr088_effect_guard.py). Logs carry counts only.
"""

from __future__ import annotations

import bisect
import itertools
import json
import logging
import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ml.experiment_family_088 import RULE, RULE_SHA256, rule_hash
from ml.experiment_family_088b import RULE_B, RULE_B_SHA256
from ml.experiment_family_088b import rule_hash as rule_b_hash

logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
RATES = "ibja_silver.parquet"
RECORD = "adr088_shadow.json"
P = RULE["params"]
SLOTS: list[tuple[int, int]] = [tuple(s) for s in P["slots_utc"]]
PUBLISH: dict[str, tuple[int, int]] = {k: tuple(v) for k, v in P["nominal_publish_utc"].items()}
MAX_TO_TARGET = timedelta(days=int(P["max_days_to_target"]))
MAX_STALE = timedelta(hours=int(P["max_stale_hours"]))
BAR = timedelta(hours=1)
# A weekday rate missing from the record is a holiday, or a reading that is still to come. It counts as a
# holiday once the record has rates of this many later days: IBJA's page repeats the last four days.
SETTLED_AFTER = 3
REGISTERED_FROM = datetime.fromisoformat(RULE["registered_from"].replace("Z", "+00:00"))
BETAS: dict[str, float | None] = {"fit": None, "one": 1.0, "half": 0.5}


@dataclass(frozen=True)
class Fix:
    at: datetime  # nominal publication time, UTC
    kind: str  # AM or PM
    day: date
    rate: float


def _at(d: date, hm: tuple[int, int]) -> datetime:
    return datetime(d.year, d.month, d.day, *hm, tzinfo=UTC)


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).isoformat().replace("+00:00", "Z")


def fixes_from(rows: pd.DataFrame) -> list[Fix]:
    """The rate record (columns date, silver999_am, silver999_pm) as fixes in time order."""
    out = []
    for r in rows.to_dict("records"):
        d = date.fromisoformat(str(r["date"])[:10])
        for kind, col in (("AM", "silver999_am"), ("PM", "silver999_pm")):
            v = r.get(col)
            if v is not None and pd.notna(v) and float(v) > 0:
                out.append(Fix(_at(d, PUBLISH[kind]), kind, d, float(v)))
    return sorted(out, key=lambda f: f.at)


def _closed_before(t: datetime) -> float:
    """Closed hours (Friday 22:00 to Sunday 23:00 UTC) between a fixed Friday 22:00 and ``t``."""
    week0 = datetime(2020, 1, 3, 22, 0, tzinfo=UTC)  # a Friday
    h = (t - week0).total_seconds() / 3600
    return (h // 168) * 49 + min(h % 168, 49)


def open_hours(a: datetime, b: datetime) -> float:
    return (b - a).total_seconds() / 3600 - (_closed_before(b) - _closed_before(a))


class World:
    """G = silver in USD x USD/INR on 1-hour bars; every lookup uses only bars that have ended by then."""

    def __init__(self, bars: pd.DataFrame) -> None:
        both = bars[["silver_usd", "usd_inr"]].dropna()
        both = both[(both["silver_usd"] > 0) & (both["usd_inr"] > 0)]
        g = both["silver_usd"] * both["usd_inr"]
        g.index = pd.to_datetime(g.index, utc=True)
        g = g[~g.index.duplicated(keep="last")].sort_index()
        self.ends: list[datetime] = [t.to_pydatetime() + BAR for t in g.index]
        self.ln = np.log(g.to_numpy(float))
        hourly = [
            i for i in range(1, len(self.ends)) if self.ends[i] - self.ends[i - 1] == BAR
        ]  # returns between bars exactly 1 h apart
        self._ret_ends = [self.ends[i] for i in hourly]
        decay = 0.5 ** (1 / P["sigma_half_life"])
        num = den = 0.0
        self._var: list[float] = []
        for i in hourly:
            num = num * decay + float(self.ln[i] - self.ln[i - 1]) ** 2
            den = den * decay + 1.0
            self._var.append(num / den)

    def at(self, t: datetime) -> tuple[datetime, float] | None:
        """(end, ln G) of the last bar that ended at or before ``t``; None if none, or older than the limit."""
        j = bisect.bisect_right(self.ends, t) - 1
        if j < 0 or t - self.ends[j] > MAX_STALE:
            return None
        return self.ends[j], float(self.ln[j])

    def sigma(self, t: datetime) -> float | None:
        j = bisect.bisect_right(self._ret_ends, t)
        if j < P["sigma_min_returns"]:
            return None
        return math.sqrt(self._var[j - 1])


def fit_beta(pairs: list[tuple[datetime, float, float]], t: datetime) -> tuple[float, float] | None:
    """(beta, noise s) from the pairs (later publication, x, y) known at ``t``; None with too few."""
    known = [p for p in pairs if p[0] <= t][-int(P["beta_window"]) :]
    if len(known) < P["beta_min"]:
        return None
    x = np.array([p[1] for p in known])
    y = np.array([p[2] for p in known])
    xx = float(x @ x)
    if xx <= 0:
        return None
    beta = float(np.clip(float(x @ y) / xx, *P["beta_clip"]))
    return beta, 1.4826 * float(np.median(np.abs(y - beta * x)))


def beta_pairs(fixes: list[Fix], world: World) -> list[tuple[datetime, float, float]]:
    pm = [f for f in fixes if f.kind == "PM"]
    out = []
    for a, b in itertools.pairwise(pm):
        ga, gb = world.at(a.at), world.at(b.at)
        if b.at - a.at <= MAX_TO_TARGET and ga and gb:
            out.append((b.at, gb[1] - ga[1], math.log(b.rate / a.rate)))
    return out


def rank_quantile(z: list[float]) -> float:
    zs = sorted(z)
    return zs[min(len(zs), math.ceil(round(P["nominal"] * (len(zs) + 1), 9))) - 1]


def build(fixes: list[Fix], world: World, now: datetime) -> list[dict[str, Any]]:
    """Every issue time whose target is published by ``now``'s date, oldest first, each from what was known then.

    Centres and widths are ln-price offsets from the last rate. ``z`` is each forecast's own error over its scale; it
    is used for later issue times only, once the target is published."""
    if not fixes:
        return []
    pairs = beta_pairs(fixes, world)
    times = [f.at for f in fixes]
    done: list[dict[str, Any]] = []
    out = []
    d = fixes[0].day
    while d <= now.date():
        for hm in SLOTS if d.weekday() < 5 else ():
            s = _at(d, hm)
            i = bisect.bisect_right(times, s)  # fixes[i] is the first one published after s
            if s > now:
                continue
            target = fixes[i] if i < len(fixes) and fixes[i].at - s <= MAX_TO_TARGET else None
            if target is None:
                if now - s > MAX_TO_TARGET:
                    out.append({"slot_utc": _iso(s), "void": True})
                continue
            if target.day >= now.date():
                continue  # its date has not passed: a missed morning rate could still be filled in
            e = _entry(s, fixes[i - 1] if i else None, target, pairs, world, done)
            out.append(e)
            if e["skip"] is None:
                done.append(e)
        d += timedelta(days=1)
    return out


def _entry(
    s: datetime,
    last: Fix | None,
    target: Fix,
    pairs: list[tuple[datetime, float, float]],
    world: World,
    done: list[dict[str, Any]],
) -> dict[str, Any]:
    e: dict[str, Any] = {
        "slot_utc": _iso(s),
        "void": False,
        "target_kind": target.kind,
        "target_date": target.day.isoformat(),
        "target_at": _iso(target.at),
        "target": target.rate,
        "skip": None,
    }
    if last is None or s - last.at > MAX_TO_TARGET:
        return {**e, "skip": "no_last_rate"}
    now_bar, fix_bar, sigma = world.at(s), world.at(last.at), world.sigma(s)
    if now_bar is None or fix_bar is None or sigma is None:
        return {**e, "skip": "stale_bars"}
    fit = fit_beta(pairs, s)
    if fit is None:
        return {**e, "skip": "no_beta"}
    beta, noise = fit
    move = now_bar[1] - fix_bar[1]
    y = math.log(target.rate / last.rate)
    e.update(
        last=last.rate,
        last_at=_iso(last.at),
        bar_end=_iso(now_bar[0]),
        fix_bar_end=_iso(fix_bar[0]),
        beta=beta,
    )
    # A published target is what a later issue time may learn from: never one published after ``s``.
    known = [p for p in done if p["target_at"] <= e["slot_utc"]]
    recent = set(sorted({p["target_at"] for p in known})[-int(P["conf_targets"]) :])
    known = [p for p in known if p["target_at"] in recent]
    near = math.sqrt(sigma**2 * open_hours(s, target.at) + noise**2)
    far = math.sqrt(sigma**2 * open_hours(last.at, target.at) + noise**2)
    models = {name: ((beta if b is None else b) * move, near) for name, b in BETAS.items()}
    models["hold"] = (0.0, far)
    for name, (centre, scale) in models.items():
        half = None
        if len(recent) >= P["conf_min"]:
            half = rank_quantile([p[name]["z"] for p in known]) * scale
        e[name] = {"centre": centre, "half": half, "z": abs(y - centre) / scale}
    e["second"] = second_range(sigma, open_hours(s, target.at), open_hours(last.at, target.at))
    return e


def second_range(sigma: float, h: float, since_last: float) -> dict[str, float]:
    """Addendum 1's half-widths in ln price: ``h`` open hours to the rate, ``since_last`` from the last one to it."""
    world = (RULE_B["q_world"] * sigma) ** 2 * h
    out = {name: math.sqrt(world + RULE_B["premium"][name] ** 2) for name in BETAS}
    return {**out, "hold": RULE_B["q_hold"] * sigma * math.sqrt(since_last)}


# -- the record ------------------------------------------------------------------------------------


def load_record(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {
            "schema_version": 1,
            "rule_sha256": RULE_SHA256,
            "rule_b_sha256": RULE_B_SHA256,
            "registered_from": RULE["registered_from"],
            "entries": [],
        }
    rec = json.loads(path.read_text(encoding="utf-8"))  # unreadable: raises, never overwritten
    if not isinstance(rec, dict) or rec.get("rule_sha256") != RULE_SHA256:
        raise ValueError(f"{path.name} is not an ADR 088 record for hash {RULE_SHA256}")
    if rec.get("rule_b_sha256") != RULE_B_SHA256:
        raise ValueError(f"{path.name} was not made with addendum 1, hash {RULE_B_SHA256}")
    return rec


def first_unsettled(fixes: list[Fix], now: datetime) -> datetime | None:
    """The earliest weekday rate that is missing and may still be filled in; None when there is none."""
    have = {(f.day, f.kind) for f in fixes}
    days = sorted({f.day for f in fixes})
    d = days[-SETTLED_AFTER] if len(days) >= SETTLED_AFTER else days[0]
    while d < now.date():
        for kind in ("AM", "PM") if d.weekday() < 5 else ():
            if (d, kind) not in have:
                return _at(d, PUBLISH[kind])
        d += timedelta(days=1)
    return None


def update(
    rec: dict[str, Any], fixes: list[Fix], bars: pd.DataFrame, now: datetime
) -> dict[str, Any]:
    """Add the issue times from the registration on that are not logged yet. A logged one never changes.

    So nothing after a rate that may still be filled in is logged: with it, its last rate or its target could be
    another one. Later runs log it, with the numbers of its issue time."""
    hole = first_unsettled(fixes, now) if fixes else None
    have = {e["slot_utc"] for e in rec["entries"]}
    first = _iso(REGISTERED_FROM)
    new = [
        {**e, "fetched_at": _iso(now)}
        for e in build(fixes, World(bars), now)
        if e["slot_utc"] >= first
        and e["slot_utc"] not in have
        and (hole is None or (not e["void"] and e["target_at"] < _iso(hole)))
    ]
    return {**rec, "entries": sorted([*rec["entries"], *new], key=lambda e: e["slot_utc"])}


def count_summary(rec: dict[str, Any]) -> dict[str, Any]:
    """Counts only. ``dates``: target dates with an issue time on which every forecast has a range."""
    skips: dict[str, int] = {}
    dates = set()
    for e in rec["entries"]:
        if e["void"]:
            continue
        if e["skip"]:
            skips[e["skip"]] = skips.get(e["skip"], 0) + 1
        elif all(e[m]["half"] is not None for m in (*BETAS, "hold")):
            dates.add(e["target_date"])
        else:
            skips["no_band"] = skips.get("no_band", 0) + 1
    return {
        "entries": sum(not e["void"] for e in rec["entries"]),
        "dates": len(dates),
        "needed": RULE["look"]["min_dates"],
        "skipped": dict(sorted(skips.items())),
        "void": sum(e["void"] for e in rec["entries"]),
    }


def fetch_bars() -> pd.DataFrame | None:  # pragma: no cover - network
    """Yahoo SI=F and INR=X 1-hour closes (index = bar start, UTC), as far back as it gives them."""
    from ml import macro

    if macro.yf is None:
        return None
    tickers = P["tickers"]
    raw = macro.yf.download(
        tickers=list(tickers.values()),
        period="729d",
        interval="1h",
        auto_adjust=True,
        progress=False,
        threads=False,
    )
    if raw.empty:
        return None
    raw.index = pd.to_datetime(raw.index, utc=True)
    return macro._extract_close(raw, tickers)


def run(
    now: datetime | None = None,
    data_dir: Path = DATA_DIR,
    fetch: Callable[[], pd.DataFrame | None] = fetch_bars,
) -> dict[str, Any] | None:
    """Update the record in ``data_dir``; returns the counts, or None when nothing could be computed."""
    now = now or datetime.now(UTC)
    if rule_hash() != RULE_SHA256:
        raise RuntimeError("the ADR 088 rule no longer hashes to its registered value")
    if rule_b_hash() != RULE_B_SHA256:
        raise RuntimeError("ADR 088's addendum no longer hashes to its registered value")
    rates = data_dir / RATES
    if not rates.exists():
        print("::warning title=ADR 088 shadow::no silver record; nothing computed this run")
        return None
    path = data_dir / RECORD
    rec = load_record(path)
    try:
        bars = fetch()
        why = "empty"
    except Exception as exc:  # the message may quote a request: name the type only
        bars, why = None, type(exc).__name__
    if bars is None or bars.empty:
        print(f"::warning title=ADR 088 shadow::bars unavailable ({why}); nothing computed")
        return None
    rec = update(rec, fixes_from(pd.read_parquet(rates)), bars, now)
    from ml.demotion import atomic_write_text

    atomic_write_text(path, json.dumps(rec, indent=1) + "\n")
    counts = count_summary(rec)
    logger.info("ADR 088 shadow: %s", json.dumps(counts))
    return counts


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    run()


if __name__ == "__main__":
    main()
