"""ml.shadow_090 -- ADR 090: Tanishq's last rate moved by Malabar's change since then, against the page's estimate.

Shadow only: nothing here reaches the page, the forecast or a live model. The frozen definitions are in
ml/experiment_family_090.py (hash checked on every run). The record is encrypted (ADR 060) and kept on the
``shadow-data`` branch by its workflow; nobody reads it before the one look (tests/test_adr090_effect_guard.py). This
module computes the two forecasts and never their errors. Logs carry counts only.
"""

from __future__ import annotations

import bisect
import json
import logging
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ml import nextfix
from ml.calibration import fit_calibration
from ml.experiment_family_090 import RULE, RULE_SHA256, rule_hash
from ml.fusion_snapshot_store import load_snapshots
from ml.retailers import is_enabled

logger = logging.getLogger(__name__)

RECORD = "adr090_shadow.json"
P = RULE["params"]
SOURCES = frozenset(P["readings"]["sources"])
AGES = [int(a) for a in P["ages_h"]]
MALABAR_MAX_AGE = timedelta(hours=int(P["malabar"]["max_age_h"]))
PM_PUBLISH = timedelta(
    hours=P["ibja"]["publish_utc"]["PM"][0], minutes=P["ibja"]["publish_utc"]["PM"][1]
)
SETTLE = timedelta(hours=int(P["settle_h"]))
WAIT_MAX = timedelta(days=int(P["wait_max_days"]))
REAL_GAP = timedelta(hours=int(P["real_gap_h"]))
REGISTERED_FROM = datetime.fromisoformat(RULE["registered_from"].replace("Z", "+00:00"))
IST = timedelta(hours=5, minutes=30)

Point = tuple[datetime, float]  # (known at, Rs/g)


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).isoformat().replace("+00:00", "Z")


def readings_from(raw: list[Any]) -> list[Point]:
    """Every real Tanishq 22K reading, oldest first; any other source tag or unusable row is left out."""
    out = []
    for r in raw:
        if not isinstance(r, dict) or r.get("source") not in SOURCES:
            continue
        v, ts = r.get("22k"), r.get("timestamp")
        if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v) or v <= 0:
            continue
        if isinstance(ts, str) and ts.endswith("Z"):
            out.append((datetime.fromisoformat(ts.replace("Z", "+00:00")), float(v)))
    return sorted(out)


def malabar_from(snap: pd.DataFrame) -> list[Point]:
    mine = snap[(snap["source"] == "malabar") & snap["rate_22k"].notna()]
    return sorted(
        (pd.Timestamp(c).to_pydatetime(), float(v))
        for c, v in zip(mine["capture_utc"], mine["rate_22k"], strict=True)
        if float(v) > 0
    )


def before(points: list[Point], t: datetime, max_age: timedelta | None = None) -> float | None:
    """The last value known strictly before ``t``; None if there is none or it is older than ``max_age``."""
    i = bisect.bisect_left([p[0] for p in points], t) - 1
    if i < 0 or (max_age is not None and t - points[i][0] > max_age):
        return None
    return points[i][1]


def page_estimate(known: list[Point], ibja: pd.DataFrame, fix: float, t: datetime) -> float | None:
    """The page's estimate, fitted on the readings ``known`` and the IBJA rates published before ``t``."""
    shop = pd.DataFrame(
        {"date": [r[0].strftime("%Y-%m-%d") for r in known], "22k": [r[1] for r in known]}
    ).drop_duplicates("date", keep="last")
    published = pd.DatetimeIndex(pd.to_datetime(ibja["date"], utc=True)) + pd.Timedelta(PM_PUBLISH)
    try:
        p = fit_calibration(
            ibja[np.asarray(published < pd.Timestamp(t))], shop, run_oos_validation=False
        )
    except ValueError:  # fewer than 30 pairs
        return None
    return p.slope * fix + p.intercept


def forecasts(
    readings: list[Point],
    malabar: list[Point],
    fixes: list[Point],
    ibja: pd.DataFrame,
    t: datetime,
    hidden: timedelta,
) -> dict[str, Any]:
    """Both forecasts of the reading at ``t`` with the readings after ``t - hidden`` left out (none left out at 0).

    Returns {"skip": reason} when either cannot be made."""
    cut = t - hidden
    known = [r for r in readings if r[0] < t and r[0] <= cut]
    if not known:
        return {"skip": "no_old_reading"}
    old_at, old = known[-1]
    now_m, then_m = before(malabar, t, MALABAR_MAX_AGE), before(malabar, old_at, MALABAR_MAX_AGE)
    if now_m is None or then_m is None:
        return {"skip": "no_malabar_now" if now_m is None else "no_malabar_then"}
    fix = before(fixes, t)
    estimate = None if fix is None else page_estimate(known, ibja, fix, cut)
    if estimate is None:
        return {"skip": "no_estimate"}
    return {
        "old_at": _iso(old_at),
        "old": old,
        "malabar_now": now_m,
        "malabar_then": then_m,
        "candidate": round(old + now_m - then_m, 2),
        "estimate": round(estimate, 2),
    }


def ready(t: datetime, malabar: list[Point], fixes: list[Point], now: datetime) -> bool:
    """A target is written once no input before it can still arrive: a later rate of both sources is stored."""
    if now - t < SETTLE:
        return False
    later = all(p and p[-1][0] >= t for p in (malabar, fixes))
    return later or now - t >= WAIT_MAX


def update(
    rec: dict[str, Any],
    readings: list[Point],
    malabar: list[Point],
    fixes: list[Point],
    ibja: pd.DataFrame,
    now: datetime,
) -> dict[str, Any]:
    """Add every target from the registration on that is ready and not stored yet. A stored entry never changes."""
    have = {e["target_at"] for e in rec["entries"]}
    new = []
    for i, (t, y) in enumerate(readings):
        if t < REGISTERED_FROM or _iso(t) in have or not ready(t, malabar, fixes, now):
            continue
        args = (readings, malabar, fixes, ibja, t)
        e: dict[str, Any] = {"target_at": _iso(t), "target": y, "written_at": _iso(now)}
        e["ages"] = {str(a): forecasts(*args, timedelta(hours=a)) for a in AGES}
        if i and t - readings[i - 1][0] >= REAL_GAP:
            e["real"] = forecasts(*args, timedelta(0))
        new.append(e)
        have.add(_iso(t))  # two rows with one stamp are one target
    return {**rec, "entries": sorted([*rec["entries"], *new], key=lambda e: e["target_at"])}


def ist_day(target_at: str) -> str:
    return (datetime.fromisoformat(target_at.replace("Z", "+00:00")) + IST).strftime("%Y-%m-%d")


def count_summary(rec: dict[str, Any]) -> dict[str, Any]:
    """Counts only: days with a complete target, real stale episodes, and why targets were left out."""
    days, episodes = set(), 0
    skips: dict[str, int] = {}
    for e in rec["entries"]:
        why = next((c["skip"] for c in e["ages"].values() if "skip" in c), None)
        if why is None:
            days.add(ist_day(e["target_at"]))
        else:
            skips[why] = skips.get(why, 0) + 1
        episodes += "real" in e and "skip" not in e["real"]
    return {
        "targets": len(rec["entries"]),
        "days": len(days),
        "needed": RULE["look"]["min_days"],
        "episodes": episodes,
        "episodes_needed": RULE["look"]["min_real_episodes"],
        "skipped": dict(sorted(skips.items())),
    }


def load_record(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"schema_version": 1, "rule_sha256": RULE_SHA256, "entries": []}
    rec = json.loads(path.read_text(encoding="utf-8"))  # unreadable: raises, never overwritten
    if not isinstance(rec, dict) or rec.get("rule_sha256") != RULE_SHA256:
        raise ValueError(f"{path.name} is not an ADR 090 record for hash {RULE_SHA256}")
    return rec


def run(now: datetime | None = None, data_dir: Path = nextfix.DATA_DIR) -> dict[str, Any] | None:
    """Update the record in ``data_dir``; returns the counts, or None when nothing was computed."""
    now = now or datetime.now(UTC)
    if rule_hash() != RULE_SHA256:
        raise RuntimeError("the ADR 090 rule no longer hashes to its registered value")
    if not (is_enabled("malabar") and is_enabled("tanishq")):
        logger.info("ADR 090 shadow: a shop is switched off; nothing read")
        return None
    ibja_path, snap_path = data_dir / nextfix.IBJA_PATH.name, data_dir / "fusion_snapshots.parquet"
    if not ibja_path.exists() or not snap_path.exists():
        print("::warning title=ADR 090 shadow::an input was not decrypted; nothing computed")
        return None
    path = data_dir / RECORD
    rec = load_record(path)
    raw = json.loads((data_dir / "prices.json").read_text(encoding="utf-8"))
    fixes = [
        (e[0], e[3]) for e in nextfix.fix_events(nextfix.load_ibja_full(ibja_path)) if e[3] > 0
    ]
    readings = readings_from(raw)
    rec = update(
        rec,
        readings,
        malabar_from(load_snapshots(snap_path)),
        fixes,
        pd.read_parquet(ibja_path),
        now,
    )
    from ml.demotion import atomic_write_text

    atomic_write_text(path, json.dumps(rec, indent=1) + "\n")
    # readings seen: 0 when every row's source tag has changed, which would otherwise look like quiet days
    counts = count_summary(rec) | {"readings": sum(t >= REGISTERED_FROM for t, _ in readings)}
    logger.info("ADR 090 shadow: %s", json.dumps(counts))
    return counts


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    run()


if __name__ == "__main__":
    main()
