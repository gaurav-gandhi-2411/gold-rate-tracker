"""How well would another jeweller's listed 22K rate stand in for Tanishq's while the laptop is off? (GG, 2026-12-30)

    gh workflow run analysis.yml --ref <branch> -f analysis=shop_fallback

Stored history only. Three questions:

* tracking: how far Malabar's listed 22K rate is from Tanishq's when both were read the same day;
* availability: how often the cloud read of Malabar's rate worked;
* stand-in: for every Tanishq reading, forget the readings of the last 12, 24, 48 or 72 hours and ask what the page
  could have shown just before it: Malabar's rate, Malabar's rate plus the gap between the two when Tanishq's was last
  read, the page's estimate from the IBJA rate (refitted on what was known then), the two estimates ADR 086 defines (last markup, and the same moved by the world price), or the old reading.

The stand-in part stops where ADR 086's forward record starts, so it cannot show that record's result early. No
shadow record is read. The output holds averages over days, never one day's gap: with Tanishq's published rate that
would give Malabar's rate away.
"""

from __future__ import annotations

import argparse
import bisect
import json
import math
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

SHARDS = ("all",)
if __name__ == "__main__" and sys.argv[1:] == ["--list-shards"]:
    print(json.dumps(SHARDS))  # the workflow's first job has no packages installed
    raise SystemExit(0)

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SOURCES = frozenset(
    {"https://www.tanishq.co.in/gold-rate.html?lang=en_IN", "repository_dispatch"}
)  # real board readings; every other tag is a backfill or an estimate
CUTOFF = datetime(2026, 12, 21, tzinfo=UTC)  # ADR 086 records from here on
AGES_H = (12, 24, 48, 72)
IST = timedelta(hours=5, minutes=30)
HALF_LIFE, MIN_PAIRS, PAIR_LAG = 10.0, 10, timedelta(minutes=30)  # ADR 086's markup
BAR_MAX_AGE = timedelta(hours=3)
MIN_DAYS = 5  # no average over fewer days leaves the runner
SEED, REPS, BLOCK = 42, 10_000, 5
NAMES = (
    "malabar",
    "malabar_plus_gap",
    "page_estimate",
    "ibja_markup",
    "ibja_markup_world",
    "old_reading",
)

Reading = tuple[datetime, float]
Fix = tuple[datetime, float]


def last_before(rows: list[Any], t: datetime) -> Any | None:
    i = bisect.bisect_left([r[0] for r in rows], t) - 1
    return rows[i] if i >= 0 else None


def markup(readings: list[Reading], fixes: list[Fix]) -> float | None:
    """ADR 086: one pair per rate (the first reading 30 minutes or more after it, the same UTC day), newest first."""
    times = [f[0] for f in fixes]
    logs: dict[int, float] = {}
    for ts, value in readings:
        i = bisect.bisect_right(times, ts) - 1
        if i < 0 or i in logs or times[i].date() != ts.date() or ts - times[i] < PAIR_LAG:
            continue
        logs[i] = math.log(value / fixes[i][1])
    x = np.array([logs[i] for i in sorted(logs)])
    if len(x) < MIN_PAIRS:
        return None
    w = 0.5 ** (np.arange(len(x) - 1, -1, -1) / HALF_LIFE)
    return float(np.exp(w @ x / w.sum()))


def bar_at(bars: list[Reading], t: datetime) -> float | None:
    """The last hourly value whose END is at or before ``t``, if it is at most three hours old."""
    i = bisect.bisect_right([b[0] for b in bars], t) - 1
    return bars[i][1] if i >= 0 and t - bars[i][0] <= BAR_MAX_AGE else None


def page_estimate(readings: list[Reading], ibja: pd.DataFrame, fix: float, t: datetime) -> float:
    """The live fallback (ml/calibration.py), fitted on the days known before ``t``."""
    from ml.calibration import fit_calibration

    shop = pd.DataFrame(
        {"date": [r[0].strftime("%Y-%m-%d") for r in readings], "22k": [r[1] for r in readings]}
    ).drop_duplicates("date", keep="last")
    published = pd.DatetimeIndex(pd.to_datetime(ibja["date"], utc=True)) + pd.Timedelta(minutes=690)
    known = ibja[np.asarray(published < pd.Timestamp(t))]
    p = fit_calibration(known, shop, run_oos_validation=False)
    return p.slope * fix + p.intercept


def day_of(t: datetime) -> str:
    return (t + IST).strftime("%Y-%m-%d")


def mean_ci(by_day: dict[str, list[float]]) -> dict[str, Any] | None:
    """Mean over days of the day's mean, with a 95% moving-block bootstrap interval (blocks of 5 days)."""
    x = np.array([np.mean(by_day[d]) for d in sorted(by_day)])
    n = len(x)
    if n < MIN_DAYS:
        return None
    rng = np.random.default_rng(SEED)
    b = min(BLOCK, n)
    start = rng.integers(0, n - b + 1, size=(REPS, math.ceil(n / b)))
    idx = (start[:, :, None] + np.arange(b)).reshape(REPS, -1)[:, :n]
    lo, hi = np.quantile(x[idx].mean(axis=1), [0.025, 0.975])
    return {"mean": round(float(x.mean()), 1), "ci95": [round(float(lo), 1), round(float(hi), 1)]}


def tracking(
    readings: list[Reading], malabar: list[tuple[datetime, float, datetime]]
) -> dict[str, Any]:
    """Each Tanishq reading against the last Malabar rate read before it on the same Indian day."""
    signed: dict[str, list[float]] = {}
    for t, v in readings:
        m = last_before(malabar, t)
        if m is not None and day_of(m[0]) == day_of(t):
            signed.setdefault(day_of(t), []).append(m[1] - v)
    gaps = [g for d in signed.values() for g in d]
    days = len(signed)
    out: dict[str, Any] = {"days": days, "readings": len(gaps)}
    if days < MIN_DAYS:
        return out
    size = np.abs(gaps)
    last = np.abs([d[-1] for d in signed.values()])
    weekday: dict[str, list[float]] = {}
    for d, g in signed.items():
        weekday.setdefault(datetime.fromisoformat(d).strftime("%a"), []).append(
            float(np.mean(np.abs(g)))
        )
    return {
        **out,
        "signed_gap": mean_ci(signed),
        "size_of_gap": mean_ci({d: [abs(g) for g in v] for d, v in signed.items()}),
        "worst_gap": round(float(size.max())),
        "share_equal_within_1_rupee": round(float(np.mean(size <= 1)), 3),
        "share_within_25": round(float(np.mean(size <= 25)), 3),
        "share_within_100": round(float(np.mean(size <= 100)), 3),
        "days_equal_at_last_reading": int(np.sum(last <= 1)),
        "size_by_weekday": {
            k: [len(v), round(float(np.mean(v)), 1)]
            for k, v in sorted(weekday.items())
            if len(v) >= MIN_DAYS
        },
        "by_month": {
            m: [len(x), round(float(np.mean(x)), 1)]
            for m in sorted({d[:7] for d in signed})
            if len(x := [float(np.mean(np.abs(g))) for d, g in signed.items() if d[:7] == m])
            >= MIN_DAYS
        },
    }


def availability(snap: pd.DataFrame) -> dict[str, Any]:
    at = pd.to_datetime(snap["capture_utc"], utc=True)
    runs = sorted(set(at))
    mine = snap["source"] == "malabar"
    ok = sorted(set(at[mine]))
    stamp = pd.to_datetime(snap.loc[mine, "observed_at"], utc=True, errors="coerce")
    age = ((at[mine] - stamp).dt.total_seconds() / 3600).dropna()
    steps = np.diff([t.timestamp() for t in ok]) / 3600
    span = pd.date_range(ok[0].normalize(), ok[-1].normalize(), freq="D")
    return {
        "first": str(ok[0].date()),
        "last": str(ok[-1].date()),
        "stored_runs": len([t for t in runs if t >= ok[0]]),
        "stored_runs_with_malabar": len(ok),
        "days": len(span),
        "days_with_malabar": len({t.normalize() for t in ok}),
        "gaps_over_13h": int((steps > 13).sum()),
        "longest_gap_h": round(float(steps.max()), 1),
        "hours_since_malabar_set_it": {
            q: round(float(age.quantile(p)), 1)
            for q, p in (("median", 0.5), ("p90", 0.9), ("max", 1))
        },
    }


def stand_in(
    readings: list[Reading],
    malabar: list[tuple[datetime, float, datetime]],
    fixes: list[Fix],
    ibja: pd.DataFrame,
    bars: list[Reading],
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    start = malabar[0][0]
    targets = [r for r in readings if start < r[0] < CUTOFF]
    for age in AGES_H:
        err: dict[str, dict[str, list[float]]] = {n: {} for n in NAMES}
        moved = 0
        for t, y in targets:
            known = [r for r in readings if r[0] <= t - timedelta(hours=age)]
            m, fix = last_before(malabar, t), last_before(fixes, t)
            if not known or m is None or fix is None or t - m[0] > timedelta(hours=24):
                continue
            k = markup(known, [f for f in fixes if f[0] < t - timedelta(hours=age)])
            if k is None:
                continue
            now, then = bar_at(bars, t), bar_at(bars, fix[0])
            base = fix[1] * k
            world = base * (now / then) ** 0.5 if now and then else base
            moved += bool(now and then)
            try:
                page = page_estimate(known, ibja, fix[1], t - timedelta(hours=age))
            except ValueError:
                continue
            old_at, old = known[-1]
            m_then = last_before(malabar, old_at)
            if m_then is None or old_at - m_then[0] > timedelta(hours=24):
                continue
            shown = (m[1], m[1] + old - m_then[1], page, base, world, old)
            row = dict(zip(NAMES, shown, strict=True))
            for name, v in row.items():
                err[name].setdefault(day_of(t), []).append(abs(v - y))
        days = sorted(err["malabar"])
        cell: dict[str, Any] = {
            "days": len(days),
            "readings": sum(len(v) for v in err["malabar"].values()),
            "with_world_price": moved,
        }
        for name in NAMES:
            allv = [e for v in err[name].values() for e in v]
            if len(days) < MIN_DAYS:
                continue
            cell[name] = {**(mean_ci(err[name]) or {}), "worst": round(max(allv))}
            for other in ("malabar", "page_estimate"):
                if name != other:
                    pairs = {d: zip(err[other][d], err[name][d], strict=True) for d in days}
                    cell[name][f"{other}_minus_this"] = mean_ci(
                        {d: [a - b for a, b in p] for d, p in pairs.items()}
                    )
        out[f"{age}h"] = cell
    return out


def world_bars() -> list[Reading]:  # pragma: no cover - network
    """Gold in dollars times rupees per dollar, by the END of each hourly bar."""
    from ml import macro

    names = {"gold_usd": "GC=F", "usd_inr": "INR=X"}
    raw = macro.yf.download(
        tickers=list(names.values()),
        period="700d",
        interval="1h",
        auto_adjust=True,
        progress=False,
        threads=False,
    )
    raw.index = pd.to_datetime(raw.index, utc=True)
    df = macro._extract_close(raw, names)[["gold_usd", "usd_inr"]].dropna()
    g = df["gold_usd"] * df["usd_inr"]
    ends = (pd.DatetimeIndex(g.index) + pd.Timedelta(hours=1)).to_pydatetime()
    return [(t, float(v)) for t, v in zip(ends, g, strict=True) if v > 0]


def load() -> tuple[Any, ...]:  # pragma: no cover - the encrypted files exist on the runner only
    from ml import nextfix
    from ml.fusion_snapshot_store import load_snapshots

    raw = json.loads((ROOT / "data" / "prices.json").read_text(encoding="utf-8"))
    readings = sorted(
        (datetime.fromisoformat(r["timestamp"].replace("Z", "+00:00")), float(r["22k"]))
        for r in raw
        if r.get("source") in SOURCES and r.get("22k")
    )
    snap = load_snapshots()
    mine = snap[(snap["source"] == "malabar") & snap["rate_22k"].notna()]
    malabar = sorted(
        (pd.Timestamp(c).to_pydatetime(), float(v), pd.Timestamp(o).to_pydatetime())
        for c, v, o in zip(mine["capture_utc"], mine["rate_22k"], mine["observed_at"], strict=True)
    )
    fixes = [
        (e[0], e[3])
        for e in nextfix.fix_events(nextfix.load_ibja_full(nextfix.IBJA_PATH))
        if e[3] > 0
    ]
    return readings, malabar, fixes, pd.read_parquet(nextfix.IBJA_PATH), snap


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--shard", choices=SHARDS)
    ap.add_argument("--aggregate", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    if a.shard:
        readings, malabar, fixes, ibja, snap = load()
        res = {
            "tracking": tracking(readings, malabar),
            "availability": availability(snap),
            "stand_in": stand_in(readings, malabar, fixes, ibja, world_bars()),
        }
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "all.json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
        return 0
    text = next(a.aggregate.rglob("all.json")).read_text(encoding="utf-8")
    a.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
