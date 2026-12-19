"""ml.shadow_085 -- ADR 085: forecasts issued in the last 3 hours before each fix, by minutes to the fix.

Shadow and measurement only. Nothing here reaches the live forecast, the page or any live model: the record is
written to its own encrypted file (ADR 060 registry), kept on the ``shadow-data`` branch by its workflow, and is read
by nobody before its first read (tests/test_adr085_effect_guard.py). The frozen definitions are in
ml/experiment_family_085.py (hash checked on every run).

For each weekday target fix and each of six slots in the 3 hours before its nominal publication, three forecasts are
recorded, none with a fitted parameter:

  H   the last fix
  L1  last fix x (G(S) / G(fix)) ** 0.5 on 1-hour bars
  L5  the same on 5-minute bars

G = gold in USD x USD/INR for a bar start present in both series (no fill); a bar is known at its END. One daily run
computes every missing slot of the last 7 weekdays once the target fix is published, from bars whose end is at or
before the slot. Because nothing is fitted, such an entry is the number it would have been at the slot, except where
Yahoo revised a bar afterwards (each entry records ``fetched_at`` and the bar ends it used).
"""

from __future__ import annotations

import bisect
import json
import logging
import math
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ml import nextfix
from ml.experiment_family_085 import RULE, RULE_SHA256, rule_hash
from ml.leak_guard import KnownInput, find_leaks

logger = logging.getLogger(__name__)

DATA_DIR = nextfix.DATA_DIR
SHADOW_PATH = DATA_DIR / "adr085_shadow.json"
P = RULE["params"]
SLOTS: dict[str, list[tuple[int, int]]] = {
    k: [tuple(s) for s in v] for k, v in P["slots_utc"].items()
}
PUBLISH: dict[str, tuple[int, int]] = {k: tuple(v) for k, v in P["nominal_publish_utc"].items()}
MINUTES_TO_FIX: list[int] = list(P["minutes_to_fix"])
RESOLUTIONS: dict[str, dict[str, Any]] = P["resolutions"]
TICKERS: dict[str, str] = dict(P["tickers"])
BETA = float(P["beta"])
BAND_QUANTILE = float(P["band_quantile"])
BAND_WINDOW, BAND_MIN = int(P["band_window"]), int(P["band_min"])
LOOKBACK_WEEKDAYS = int(P["lookback_weekdays"])
VOID_AFTER = timedelta(days=int(P["void_after_days"]))
FINALIZE_AFTER = timedelta(days=int(P["finalize_after_days"]))
REGISTERED_FROM = datetime.fromisoformat(RULE["registered_from"].replace("Z", "+00:00"))
FETCH_PERIOD = (
    "21d"  # 7 weekdays back plus weekends and the fix before it; Yahoo serves 5m bars to 60 days
)


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _parse(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def _hhmm(slot: tuple[int, int]) -> str:
    return f"{slot[0]:02d}{slot[1]:02d}"


def entry_id(kind: str, d: date, slot: tuple[int, int]) -> str:
    return f"{kind}|{d.isoformat()}|{_hhmm(slot)}"


def slot_time(d: date, slot: tuple[int, int]) -> datetime:
    return datetime(d.year, d.month, d.day, slot[0], slot[1], tzinfo=UTC)


def publish_time(d: date, kind: str) -> datetime:
    return slot_time(d, PUBLISH[kind])


def recent_weekdays(now: datetime) -> list[date]:
    """The last LOOKBACK_WEEKDAYS weekdays up to and including ``now``'s date, oldest first."""
    out: list[date] = []
    day = now.astimezone(UTC).date()
    while len(out) < LOOKBACK_WEEKDAYS:
        if day.weekday() < 5:
            out.append(day)
        day -= timedelta(days=1)
    return out[::-1]


# -- bars ------------------------------------------------------------------------------------------


def build_g(df: pd.DataFrame) -> pd.Series:
    """G = gold_usd x usd_inr, indexed by bar START (UTC), only where both series have that bar start."""
    both = df[["gold_usd", "usd_inr"]].dropna()
    both = both[(both["gold_usd"] > 0) & (both["usd_inr"] > 0)]
    g = (both["gold_usd"] * both["usd_inr"]).astype(float)
    idx = pd.DatetimeIndex(pd.to_datetime(g.index, utc=True))
    g.index = idx
    g = g[~g.index.duplicated(keep="last")].sort_index()
    return g


def usable_bar(
    g: pd.Series, minutes: int, t: datetime, max_stale_minutes: int
) -> tuple[datetime, float] | None:
    """(end, G) of the last bar whose END is at or before ``t``, or None if there is none or it is older than
    ``max_stale_minutes`` at ``t``. A bar is known at its end, never earlier."""
    if g.empty:
        return None
    ends = g.index + pd.Timedelta(minutes=minutes)
    j = int(ends.searchsorted(pd.Timestamp(t), side="right")) - 1
    if j < 0:
        return None
    end = ends[j].to_pydatetime()
    if t - end > timedelta(minutes=max_stale_minutes):
        return None
    return end, float(g.iloc[j])


def pass_through(last_fix: float, g_now: float, g_fix: float) -> float:
    """The live model's form: last fix x (G now / G at the fix) ** BETA."""
    return last_fix * (g_now / g_fix) ** BETA


# -- bands -----------------------------------------------------------------------------------------


def rank_quantile(z: np.ndarray) -> float:
    """The ceil(q (n+1))-th smallest value (the conformal rank quantile), q = BAND_QUANTILE."""
    zs = np.sort(z)
    k = min(len(zs), math.ceil(round(BAND_QUANTILE * (len(zs) + 1), 9)))
    return float(zs[k - 1])


def band_for(
    entries: list[dict[str, Any]], name: str, kind: str, hhmm: str, s_time: datetime, f: float
) -> list[float] | None:
    """[lo, hi] = f x exp(-+q) from the last BAND_WINDOW entries of the same forecast, kind and slot whose
    target was published before ``s_time``; None with fewer than BAND_MIN of them."""
    same = [
        e
        for e in entries
        if e["kind"] == kind
        and e["slot_utc"][11:13] + e["slot_utc"][14:16] == hhmm
        and not e.get("void")
        and e.get(name) is not None
        and e.get("target") is not None
        and e.get("target_published_at") is not None
        and _parse(e["target_published_at"]) < s_time
    ]
    same.sort(key=lambda e: e["slot_utc"])
    same = same[-BAND_WINDOW:]
    if len(same) < BAND_MIN:
        return None
    q = rank_quantile(np.array([abs(math.log(e["target"] / e[name])) for e in same]))
    return [round(f * math.exp(-q), 2), round(f * math.exp(q), 2)]


# -- one entry -------------------------------------------------------------------------------------


def build_entry(
    kind: str,
    d: date,
    slot: tuple[int, int],
    events: list,
    bars: dict[str, pd.Series],
    entries: list[dict[str, Any]],
    fetched_at: datetime,
    target: tuple[datetime, float],
) -> dict[str, Any]:
    """The entry for one slot of one published target fix, from inputs known at the slot."""
    s_time = slot_time(d, slot)
    pub = publish_time(d, kind)
    base: dict[str, Any] = {
        "id": entry_id(kind, d, slot),
        "kind": kind,
        "target_date": d.isoformat(),
        "slot_utc": _iso(s_time),
        "minutes_to_fix": int((pub - s_time).total_seconds() // 60),
        "last_fix": None,
        "last_fix_at": None,
        "fine": None,
        "hourly": None,
        "H": None,
        "L1": None,
        "L5": None,
        "band_L1": None,
        "band_L5": None,
        "skip": None,
        "target": round(target[1], 2),
        "target_published_at": _iso(target[0]),
        "fetched_at": _iso(fetched_at),
        "computed_after_target": True,
        "void": False,
    }
    times = [e[0] for e in events]
    i = bisect.bisect_right(times, s_time) - 1
    if i < 0 or events[i][3] <= 0:
        base["skip"] = "no_last_fix"
        return base
    fix_at, _, _, last_fix = events[i]
    base["last_fix"] = round(last_fix, 2)
    base["last_fix_at"] = _iso(fix_at)
    inputs = [KnownInput("last_fix", "ibja", pd.Timestamp(fix_at))]
    forecasts: dict[str, float | None] = {}
    for res, spec in RESOLUTIONS.items():
        mins, stale = int(spec["minutes"]), int(spec["max_stale_minutes"])
        at_s = usable_bar(bars[res], mins, s_time, stale)
        at_fix = usable_bar(bars[res], mins, fix_at, stale)
        key = "L5" if res == "fine" else "L1"
        if at_s is None or at_fix is None:
            base[res] = {"skip": f"stale_{res}"}
            forecasts[key] = None
            continue
        base[res] = {"s_bar_end": _iso(at_s[0]), "fix_bar_end": _iso(at_fix[0])}
        inputs.append(KnownInput(f"{res}_bar_at_slot", "yahoo", pd.Timestamp(at_s[0])))
        inputs.append(KnownInput(f"{res}_bar_at_fix", "yahoo", pd.Timestamp(at_fix[0])))
        forecasts[key] = round(pass_through(last_fix, at_s[1], at_fix[1]), 2)
    # An input known exactly at the slot counts as known (a bar that ends at S is usable): hence +1 microsecond.
    if find_leaks(pd.Timestamp(s_time) + pd.Timedelta(microseconds=1), inputs):
        base["fine"] = base["hourly"] = None
        base["last_fix"] = base["last_fix_at"] = None
        base["skip"] = "leak_guard"
        return base
    base["H"] = round(last_fix, 2)
    hhmm = _hhmm(slot)
    for key, value in forecasts.items():
        base[key] = value
        if value is not None:
            base[f"band_{key}"] = band_for(entries, key, kind, hhmm, s_time, value)
    return base


def void_entry(kind: str, d: date, slot: tuple[int, int], fetched_at: datetime) -> dict[str, Any]:
    """A slot of a target fix never published within VOID_AFTER of its nominal time (a holiday)."""
    s_time = slot_time(d, slot)
    return {
        "id": entry_id(kind, d, slot),
        "kind": kind,
        "target_date": d.isoformat(),
        "slot_utc": _iso(s_time),
        "minutes_to_fix": int((publish_time(d, kind) - s_time).total_seconds() // 60),
        "target": None,
        "fetched_at": _iso(fetched_at),
        "computed_after_target": False,
        "void": True,
    }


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
        raise ValueError(f"{path.name} is not an ADR 085 record for hash {RULE_SHA256}")
    return rec


def update(
    rec: dict[str, Any],
    events: list,
    bars: dict[str, pd.Series],
    now: datetime,
) -> dict[str, Any]:
    """Add every slot of the recent target fixes that is not yet in the record (oldest slot first, so a later
    slot's band can use an earlier one's resolved entry)."""
    entries = list(rec["entries"])
    at = {e["id"]: i for i, e in enumerate(entries)}
    by_fix = {(e[1].upper(), e[2].strftime("%Y-%m-%d")): e for e in events}
    todo: list[tuple[datetime, str, date, tuple[int, int]]] = []
    for d in recent_weekdays(now):
        for kind, slots in SLOTS.items():
            for slot in slots:
                s_time = slot_time(d, slot)
                if s_time < REGISTERED_FROM or s_time > now:
                    continue
                old = at.get(entry_id(kind, d, slot))
                # a provisional entry (a skip) is looked at again while its slot is young; all others are final
                if old is None or (is_provisional(entries[old]) and now - s_time < FINALIZE_AFTER):
                    todo.append((s_time, kind, d, slot))
    for _s, kind, d, slot in sorted(todo):
        pub = publish_time(d, kind)
        hit = by_fix.get((kind, d.isoformat()))
        old = at.get(entry_id(kind, d, slot))
        if hit is not None and now >= pub:
            new = build_entry(kind, d, slot, events, bars, entries, now, (pub, hit[3]))
            if old is None:
                entries.append(new)
                at[new["id"]] = len(entries) - 1
            elif {k: v for k, v in new.items() if k != "fetched_at"} != {
                k: v for k, v in entries[old].items() if k != "fetched_at"
            }:
                entries[old] = new  # replaced in place; an identical result keeps the old entry
        elif old is not None:
            continue
        elif hit is None and now - pub > VOID_AFTER:
            entries.append(void_entry(kind, d, slot, now))
        # otherwise the target is not published yet: left for a later run
    return {**rec, "entries": entries}


def is_provisional(e: dict[str, Any]) -> bool:
    """An entry with a stale resolution, no last fix or a leak-guard skip may be recomputed (ADR 085 item 6)."""
    if e.get("void"):
        return False
    return bool(e.get("skip")) or any(
        isinstance(e.get(res), dict) and "skip" in e[res] for res in RESOLUTIONS
    )


def count_summary(rec: dict[str, Any]) -> dict[str, Any]:
    """Counts only: entries per kind, skips by reason, voids."""
    per_kind: dict[str, int] = {}
    skips: dict[str, int] = {}
    voids = 0
    for e in rec["entries"]:
        if e.get("void"):
            voids += 1
            continue
        per_kind[e["kind"]] = per_kind.get(e["kind"], 0) + 1
        for res in ("fine", "hourly"):
            if isinstance(e.get(res), dict) and "skip" in e[res]:
                skips[e[res]["skip"]] = skips.get(e[res]["skip"], 0) + 1
        if e.get("skip"):
            skips[e["skip"]] = skips.get(e["skip"], 0) + 1
    return {
        "entries": dict(sorted(per_kind.items())),
        "skipped": dict(sorted(skips.items())),
        "void": voids,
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
            "ADR 085 rule no longer hashes to its registered value; nothing is logged"
        )
    ibja_path = data_dir / nextfix.IBJA_PATH.name
    if not ibja_path.exists():
        logger.info("ADR 085 shadow: no IBJA record")
        return 0
    events = nextfix.fix_events(nextfix.load_ibja_full(ibja_path))
    path = data_dir / SHADOW_PATH.name
    rec = load_record(path)
    bars: dict[str, pd.Series] = {}
    for res, spec in RESOLUTIONS.items():
        try:
            df = fetch(spec["interval"])
        except Exception as exc:  # the message may quote a request: log the type only
            why = type(exc).__name__
            df = None
        else:
            why = "empty"
        if df is None or df.empty:
            # a workflow annotation (type name only, no data): visible on the run page, the run still succeeds
            print(
                f"::warning title=ADR 085 shadow::{res} bars unavailable ({why}); nothing computed this run"
            )
            logger.warning("ADR 085 shadow: %s bars unavailable (%s); nothing computed", res, why)
            return len(rec["entries"])
        bars[res] = build_g(df)
    before = rec
    rec = update(rec, events, bars, now)
    fixes = {(e[1].upper(), e[2].strftime("%Y-%m-%d")) for e in events}
    published = sum(
        1 for d in recent_weekdays(now) for kind in SLOTS if (kind, d.isoformat()) in fixes
    )
    if rec["entries"] == before["entries"] and published:
        print(
            f"::notice title=ADR 085 shadow::no entry added or replaced; {published} target fix(es) "
            f"published in the window, {len(rec['entries'])} entries stored"
        )
    from ml.demotion import atomic_write_text

    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, json.dumps(rec, indent=1) + "\n")
    # Counts only: no prices, no errors (ADR 085: nothing is read before its first read).
    c = count_summary(rec)
    logger.info(
        "ADR 085 shadow: entries %s, skipped %s, void %d", c["entries"], c["skipped"], c["void"]
    )
    return len(rec["entries"])


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    run()


if __name__ == "__main__":
    main()
