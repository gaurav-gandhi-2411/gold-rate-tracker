"""ml.shadow_086 -- ADR 086: the shop price estimated from the latest IBJA fix and a learned markup, at run moments.

Shadow and measurement only. Nothing here reaches the live forecast, the page or any live model: the record is
written to its own encrypted file (ADR 060 registry), kept on the ``shadow-data`` branch by its workflow, and is read
by nobody before the success gate's read (tests/test_adr086_effect_guard.py). The frozen definitions are in
ml/experiment_family_086.py (hash checked on every run).

At each run moment R (now, floored to the minute; no back-dating) the writer uses only inputs known strictly before R
(ADR 062's frame: a Tanishq reading at its own timestamp, an IBJA fix at 06:30 / 11:30 UTC of its value date, an
hourly bar at its end) and records

  B1  the last Tanishq reading before R, and its age
  M0  I x k       I the latest IBJA 22K fix published before R (Rs/g), k the learned markup
  M1  M0 x (G(R) / G(fix)) ** 0.5   G = gold in USD x USD/INR on 1-hour bars; M1 = M0 (flagged) if a bar is missing

k is the EWMA (half-life 10 pairs) of ln(T / I_same) over the past pairs of a reading T and the fix of the same UTC
day it follows; fewer than 10 pairs: no estimate. Only stale runs (the last reading over 8 hours old) carry
estimates; a fresh run stores a minimal entry. On every run the targets of earlier entries are resolved: the first
reading stamped strictly after the entry's R, within 72 hours. This module computes no error, interval or test.
"""

from __future__ import annotations

import bisect
import json
import logging
import math
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ml import nextfix
from ml.experiment_family_086 import RULE, RULE_SHA256, rule_hash
from ml.leak_guard import KnownInput, assert_known_before

logger = logging.getLogger(__name__)

DATA_DIR = nextfix.DATA_DIR
SHADOW_PATH = DATA_DIR / "adr086_shadow.json"
READINGS_FILE = "prices.json"
P = RULE["params"]
STALE_H = float(P["stale_threshold_h"])
TARGET_MAX_WAIT = timedelta(hours=float(P["target_max_wait_h"]))
READING_SOURCES = frozenset(P["readings"]["sources"])
HALF_LIFE = float(P["markup"]["half_life_pairs"])
MIN_PAIRS = int(P["markup"]["min_pairs"])
PAIR_LAG = timedelta(minutes=int(P["markup"]["pair_min_minutes_after_fix"]))
TICKERS: dict[str, str] = dict(P["bars"]["tickers"])
BAR_MINUTES = 60
BAR_INTERVAL = str(P["bars"]["interval"])
BAR_MAX_STALE = int(P["bars"]["max_stale_minutes"])
FETCH_PERIOD = str(P["bars"]["fetch_period"])
BETA = float(
    P["beta"]
)  # 0.5, implemented here; nothing of any other model's code or records is read
BAND_QUANTILE = float(P["descriptive"]["band_quantile"])
BAND_WINDOW, BAND_MIN = int(P["descriptive"]["band_window"]), int(P["descriptive"]["band_min"])
REGISTERED_FROM = datetime.fromisoformat(RULE["registered_from"].replace("Z", "+00:00"))
ESTIMATES = ("M0", "M1")


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _parse(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def run_moment(now: datetime) -> datetime:
    """R: ``now`` in UTC floored to the minute (the entry's key)."""
    return now.astimezone(UTC).replace(second=0, microsecond=0)


# -- readings --------------------------------------------------------------------------------------


def load_readings(path: Path) -> list[tuple[datetime, float]]:
    """(timestamp, 22K Rs/g) of every real Tanishq board reading, oldest first.

    Only the two source tags of RULE["params"]["readings"] count: the live scrape and the retired worker
    dispatch. History backfill rows, IBJA-calibrated rows and any other tag are ignored, as is a row without a
    UTC timestamp or a positive finite 22K value."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    out: list[tuple[datetime, float]] = []
    for r in raw:
        if not isinstance(r, dict) or r.get("source") not in READING_SOURCES:
            continue
        v, ts = r.get("22k"), r.get("timestamp")
        if (
            not isinstance(v, int | float)
            or isinstance(v, bool)
            or not math.isfinite(v)
            or v <= 0
            or not isinstance(ts, str)
            or not ts.endswith("Z")
        ):
            continue
        try:
            out.append((_parse(ts), float(v)))
        except ValueError:
            continue
    out.sort(key=lambda x: x[0])
    return out


# -- bars ------------------------------------------------------------------------------------------


def build_g(df: pd.DataFrame) -> pd.Series:
    """G = gold_usd x usd_inr, indexed by bar START (UTC), only where both series have that bar start."""
    both = df[["gold_usd", "usd_inr"]].dropna()
    both = both[(both["gold_usd"] > 0) & (both["usd_inr"] > 0)]
    g = (both["gold_usd"] * both["usd_inr"]).astype(float)
    g.index = pd.DatetimeIndex(pd.to_datetime(g.index, utc=True))
    return g[~g.index.duplicated(keep="last")].sort_index()


def usable_bar(g: pd.Series, t: datetime) -> tuple[datetime, float] | None:
    """(end, G) of the last bar whose END is at or before ``t``; None if none or older than the limit at ``t``."""
    if g.empty:
        return None
    ends = g.index + pd.Timedelta(minutes=BAR_MINUTES)
    j = int(ends.searchsorted(pd.Timestamp(t), side="right")) - 1
    if j < 0:
        return None
    end = ends[j].to_pydatetime()
    if t - end > timedelta(minutes=BAR_MAX_STALE):
        return None
    return end, float(g.iloc[j])


def pass_through(base: float, g_now: float, g_fix: float) -> float:
    """``base`` x (G now / G at the fix) ** BETA."""
    return base * (g_now / g_fix) ** BETA


# -- the markup ------------------------------------------------------------------------------------


def pairs(
    readings: list[tuple[datetime, float]], events: list, run: datetime
) -> list[tuple[datetime, float]]:
    """(reading time, ln(T / I_same)) for every pair, oldest first, from inputs known strictly before ``run``.

    One pair per fix: the FIRST reading stamped at least PAIR_LAG after the fix was published and before the next fix
    of that UTC day was published. The latest fix of T's UTC day published at or before T is its I_same, and T must
    be PAIR_LAG or more after it; a later reading in the same window is not a pair."""
    fixes = [e for e in events if e[0] < run and e[3] > 0]
    times = [e[0] for e in fixes]
    out: list[tuple[datetime, float]] = []
    paired: set[int] = set()
    for ts, value in readings:
        if ts >= run:
            break
        i = bisect.bisect_right(times, ts) - 1
        if i < 0:
            continue
        pub, _kind, _date, fix = fixes[i]
        if pub.date() != ts.date() or ts - pub < PAIR_LAG or i in paired:
            continue
        paired.add(i)  # one pair per fix: later readings in the same window are not pairs
        out.append((ts, math.log(value / fix)))
    return out


def ewma_markup(log_ratios: list[float]) -> float:
    """exp of the weighted mean of ``log_ratios`` (oldest first): the newest weighs 1, each HALF_LIFE pairs back
    halves the weight, and the weights are normalised by their sum."""
    n = len(log_ratios)
    w = 0.5 ** ((n - 1 - np.arange(n)) / HALF_LIFE)
    return float(math.exp(float(np.dot(w, np.asarray(log_ratios, dtype=float)) / w.sum())))


# -- bands -----------------------------------------------------------------------------------------


def rank_quantile(z: np.ndarray) -> float:
    """The ceil(q (n+1))-th smallest value (the conformal rank quantile), q = BAND_QUANTILE."""
    zs = np.sort(z)
    k = min(len(zs), math.ceil(round(BAND_QUANTILE * (len(zs) + 1), 9)))
    return float(zs[k - 1])


def band_for(
    entries: list[dict[str, Any]], name: str, run: datetime, value: float
) -> list[float] | None:
    """[lo, hi] = value x exp(-+q) from the last BAND_WINDOW resolved stale entries of estimate ``name`` whose
    target was stamped before ``run``; None with fewer than BAND_MIN of them."""
    past = [
        e
        for e in entries
        if e.get("stale")
        and e.get("target_status") == "resolved"
        and e.get(name) is not None
        and _parse(e["target_at"]) < run
    ]
    past.sort(key=lambda e: e["run_utc"])
    past = past[-BAND_WINDOW:]
    if len(past) < BAND_MIN:
        return None
    q = rank_quantile(np.array([abs(math.log(e["target"] / e[name])) for e in past]))
    return [round(value * math.exp(-q), 2), round(value * math.exp(q), 2)]


# -- one entry -------------------------------------------------------------------------------------


def build_entry(
    run: datetime,
    readings: list[tuple[datetime, float]],
    events: list,
    g: pd.Series | None,
    entries: list[dict[str, Any]],
    bars_failed: bool = False,
) -> dict[str, Any]:
    """The entry for run moment ``run`` from inputs known strictly before it (each input is filtered here).

    ``g`` is the hourly G series (None if the bars could not be fetched; ``bars_failed`` says it was a failed fetch)."""
    base: dict[str, Any] = {"id": _iso(run), "run_utc": _iso(run)}
    known = [r for r in readings if r[0] < run]
    if not known:
        return {**base, "skip": "no_reading"}
    last_at, last_v = known[-1]
    age_h = (run - last_at).total_seconds() / 3600
    if age_h <= STALE_H:
        return {**base, "stale": False, "last_reading_at": _iso(last_at), "age_h": round(age_h, 3)}
    fixes = [e for e in events if e[0] < run and e[3] > 0]
    if not fixes:
        return {**base, "skip": "no_fix"}
    fix_at, kind, fix_date, fix_v = fixes[-1]
    log_ratios = pairs(readings, events, run)
    if len(log_ratios) < MIN_PAIRS:
        return {**base, "skip": "pairs_lt_min"}
    k = ewma_markup([x[1] for x in log_ratios])
    m0 = fix_v * k
    at_run = None if g is None else usable_bar(g, run)
    at_fix = None if g is None else usable_bar(g, fix_at)
    if at_run is not None and at_fix is not None:
        m1, flag = pass_through(m0, at_run[1], at_fix[1]), "ok"
    else:
        m1 = m0
        flag = (
            "fetch_failed"
            if bars_failed
            else ("no_bar_at_run" if at_run is None else "no_bar_at_fix")
        )
    inputs = [
        KnownInput("last_reading", "tanishq", pd.Timestamp(last_at)),
        KnownInput("ibja_fix", "ibja", pd.Timestamp(fix_at)),
        KnownInput("latest_pair_reading", "tanishq", pd.Timestamp(log_ratios[-1][0])),
    ]
    # a bar that ends exactly at R is known at R (bar end <= R), hence the microsecond of room, as ADR 085
    bar_inputs = [
        KnownInput(f"{nm}_bar", "yahoo", pd.Timestamp(b[0]))
        for nm, b in (("run", at_run), ("fix", at_fix))
        if b is not None
    ]
    assert_known_before(run, inputs, context="ADR 086 entry")
    assert_known_before(pd.Timestamp(run) + pd.Timedelta(microseconds=1), bar_inputs)
    entry = {
        **base,
        "stale": True,
        "last_reading_at": _iso(last_at),
        "last_reading": round(last_v, 2),
        "age_h": round(age_h, 3),
        "fix": {
            "kind": kind.upper(),
            "date": fix_date.strftime("%Y-%m-%d"),
            "published_at": _iso(fix_at),
            "value": round(fix_v, 2),
        },
        "n_pairs": len(log_ratios),
        "k": round(k, 8),
        "M0": round(m0, 2),
        "M1": round(m1, 2),
        "m1_flag": flag,
        "bar_ends": {
            "run": None if at_run is None else _iso(at_run[0]),
            "fix": None if at_fix is None else _iso(at_fix[0]),
        },
        "target_status": "pending",
        "target_at": None,
        "target": None,
    }
    for name in ESTIMATES:
        entry[f"band_{name}"] = band_for(entries, name, run, entry[name])
    return entry


# -- the record ------------------------------------------------------------------------------------


def load_record(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {
            "schema_version": 1,
            "rule_sha256": RULE_SHA256,
            "registered_from": RULE["registered_from"],
            "entries": [],
        }
    rec = json.loads(
        path.read_text(encoding="utf-8")
    )  # an unreadable record raises: never overwritten
    if not isinstance(rec, dict) or rec.get("rule_sha256") != RULE_SHA256:
        raise ValueError(f"{path.name} is not an ADR 086 record for hash {RULE_SHA256}")
    return rec


def resolve_targets(
    entries: list[dict[str, Any]], readings: list[tuple[datetime, float]], now: datetime
) -> list[dict[str, Any]]:
    """Resolve every pending stale entry: the first reading stamped strictly after its R (and known before
    ``now``); 'no_target_72h' if that reading is more than TARGET_MAX_WAIT later or none came in that time."""
    known = [r for r in readings if r[0] < now]
    times = [r[0] for r in known]
    out = []
    for e in entries:
        if e.get("stale") and e.get("target_status") == "pending":
            r_e = _parse(e["run_utc"])
            i = bisect.bisect_right(times, r_e)
            if i < len(known) and known[i][0] - r_e <= TARGET_MAX_WAIT:
                e = {
                    **e,
                    "target_status": "resolved",
                    "target_at": _iso(known[i][0]),
                    "target": round(known[i][1], 2),
                }
            elif (i < len(known) and known[i][0] - r_e > TARGET_MAX_WAIT) or (
                now - r_e > TARGET_MAX_WAIT
            ):
                e = {**e, "target_status": "no_target_72h"}
        out.append(e)
    return out


def update(
    rec: dict[str, Any],
    readings: list[tuple[datetime, float]],
    events: list,
    g: pd.Series | None,
    now: datetime,
    bars_failed: bool = False,
) -> dict[str, Any]:
    """Resolve earlier targets, then add the entry for ``now``'s minute unless it exists (or is before the
    registration)."""
    run = run_moment(now)
    entries = resolve_targets(list(rec["entries"]), readings, now)
    if run >= REGISTERED_FROM and all(e["id"] != _iso(run) for e in entries):
        entries.append(build_entry(run, readings, events, g, entries, bars_failed))
    return {**rec, "entries": entries}


def count_summary(rec: dict[str, Any]) -> dict[str, Any]:
    """Counts only: entries by kind, skips by reason, targets by status, M1 flags."""
    kinds: Counter[str] = Counter()
    skips: Counter[str] = Counter()
    status: Counter[str] = Counter()
    flags: Counter[str] = Counter()
    for e in rec["entries"]:
        if e.get("skip"):
            skips[e["skip"]] += 1
        elif e.get("stale"):
            kinds["stale"] += 1
            status[e["target_status"]] += 1
            flags[e["m1_flag"]] += 1
        else:
            kinds["fresh"] += 1
    return {
        "entries": dict(sorted(kinds.items())),
        "skipped": dict(sorted(skips.items())),
        "targets": dict(sorted(status.items())),
        "m1_flags": dict(sorted(flags.items())),
    }


def fetch_bars(interval: str) -> pd.DataFrame | None:  # pragma: no cover - network
    """Yahoo ``GC=F`` and ``INR=X`` closes at ``interval`` (index = bar start, UTC); None if unavailable."""
    from ml import macro

    if macro.yf is None:
        return None
    raw = macro.yf.download(
        tickers=list(TICKERS.values()),
        period=FETCH_PERIOD,
        interval=interval,
        auto_adjust=True,
        progress=False,
        threads=False,
    )
    if raw.empty:
        return None
    raw.index = pd.to_datetime(raw.index, utc=True)
    return macro._extract_close(raw, TICKERS)


def run(
    now: datetime | None = None,
    data_dir: Path = DATA_DIR,
    fetch: Callable[[str], pd.DataFrame | None] = fetch_bars,
) -> int:
    """Update the record in ``data_dir``. Returns the number of entries. Never touches the live forecast."""
    now = now or datetime.now(UTC)
    if rule_hash() != RULE_SHA256:
        raise RuntimeError(
            "ADR 086 rule no longer hashes to its registered value; nothing is logged"
        )
    ibja_path = data_dir / nextfix.IBJA_PATH.name
    readings_path = data_dir / READINGS_FILE
    path = data_dir / SHADOW_PATH.name
    rec = load_record(path)  # raises on an unreadable or foreign record, before anything is written
    if not ibja_path.exists() or not readings_path.exists():
        logger.info("ADR 086 shadow: an input file is missing; nothing computed")
        return len(rec["entries"])
    events = nextfix.fix_events(nextfix.load_ibja_full(ibja_path))
    readings = load_readings(readings_path)
    g: pd.Series | None = None
    failed = False
    try:
        df = fetch(BAR_INTERVAL)
    except Exception as exc:  # the message may quote a request: log the type only
        why = type(exc).__name__
        df = None
    else:
        why = "empty"
    if df is None or df.empty:
        failed = True
        # a workflow annotation (type name only, no data): visible on the run page, the run still succeeds
        print(
            f"::warning title=ADR 086 shadow::hourly bars unavailable ({why}); "
            "the entry takes M1 = M0 and says so"
        )
        logger.warning("ADR 086 shadow: hourly bars unavailable (%s)", why)
    else:
        g = build_g(df)
    rec = update(rec, readings, events, g, now, failed)
    from ml.demotion import atomic_write_text

    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, json.dumps(rec, indent=1) + "\n")
    # Counts only: no prices, no errors (ADR 086: nothing is read before its read).
    c = count_summary(rec)
    logger.info(
        "ADR 086 shadow: entries %s, skipped %s, targets %s, m1 flags %s",
        c["entries"],
        c["skipped"],
        c["targets"],
        c["m1_flags"],
    )
    return len(rec["entries"])


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    run()


if __name__ == "__main__":
    main()
