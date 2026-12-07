"""ADR 081 exploratory item: split each IBJA fix-to-fix move into the world-gold-in-INR move and the premium residual.

Analysis-only (GitHub-hosted runner; IBJA data is decrypted there and never written out; only derived
numbers leave it). Rules: the frozen RULE of ml/experiment_family_081.py (hash 6222db29...); this file
implements `exploratory_premium_decomposition`. It is NOT in the confirmatory family and is never promoted on.
Contract of analysis.yml: --list-shards | --shard KEY --out DIR | --aggregate DIR --out FILE.

For a target fix F issued at T, with L the last fix published at or before T and G = gold_usd x usd_inr:
  y      = ln(pF / pL)
  W_pre  = ln(G(T) / G(tL))        known at T
  W_post = ln(G(tF) / G(T))        unknown at T
  R      = y - W_pre - W_post      the premium residual
Error of a forecast that passes the world move through fully (beta = 1) is e = W_post + R, so the share of
mean(e^2) due to W_post, R and their cross term shows where a range has to widen. For the live P3 folds
(decision at the US close of d0, target the next IBJA PM fix) the same split is applied to each missed band.
"""

from __future__ import annotations

import sys

# analysis.yml's `plan` job runs this with bare Python (no numpy/pandas) to list shards.
if "--list-shards" in sys.argv:
    print('["main"]')
    raise SystemExit(0)

import argparse
import bisect
import json
import math
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.analysis_range_intraday import (
    BUCKETS,
    HL_SLOW,
    ISSUES,
    MAX_HOURS,
    MAX_STALE_H,
    bucket_of,
)

PER_10K = 1e4  # a log move of x is about x x 10,000 Rs on every 10,000 Rs/g of price
VOL_PERCENTILE = 0.67
MIN_VOL_BARS = 20


def bar_volatility(bars: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    """(bar end times as int64 ns, slow EWMA hourly volatility after each bar); NaN until 20 valid returns.

    A return enters only if its bar follows the previous one by at most MAX_STALE_H hours (a return across a
    closure is not an hourly return). Half-life HL_SLOW bars, recursion seeded with the first 20 returns' variance."""
    idx = bars.index
    logp = np.log(bars.to_numpy(float))
    ts = idx.as_unit(
        "ns"
    ).asi8  # pandas 3 may hold microseconds: force ns so the units match regime_flags
    gap = np.diff(ts) / 3.6e12  # ns to hours
    lam = 0.5 ** (1.0 / HL_SLOW)
    var = float("nan")
    seed: list[float] = []
    out = np.full(len(bars), np.nan)
    for i in range(1, len(bars)):
        if gap[i - 1] > MAX_STALE_H:
            out[i] = math.sqrt(var) if not math.isnan(var) else float("nan")
            continue
        r = logp[i] - logp[i - 1]
        if math.isnan(var):
            seed.append(r * r)
            if len(seed) >= MIN_VOL_BARS:
                var = float(np.mean(seed))
        else:
            var = lam * var + (1 - lam) * r * r
        out[i] = math.sqrt(var) if not math.isnan(var) else float("nan")
    return ts, out


def regime_flags(ts: np.ndarray, vol: np.ndarray, t_ns: np.ndarray) -> np.ndarray:
    """'volatile' where the volatility known at t is above the 67th percentile of the volatility strictly before it."""
    res = np.full(len(t_ns), "", dtype=object)
    for k, t in enumerate(t_ns):
        pos = int(np.searchsorted(ts, t, side="right")) - 1
        if pos < 1 or math.isnan(vol[pos]):
            continue
        prior = vol[:pos]
        prior = prior[~np.isnan(prior)]
        if len(prior) < 100:
            continue
        res[k] = "volatile" if vol[pos] > float(np.quantile(prior, VOL_PERCENTILE)) else "calm"
    return res


def _at(bars: pd.Series, t: datetime) -> tuple[float, datetime] | None:
    """Last bar known at t, or None if it is older than MAX_STALE_H (market closed)."""
    from ml import nextfix_intraday as ni

    v = ni.value_at(bars, t)
    if v is None or (t - v[1]).total_seconds() / 3600 > MAX_STALE_H:
        return None
    return v


def origin_rows(events: list, bars: pd.Series) -> pd.DataFrame:
    """One row per (target fix, issue slot) with y, W_pre, W_post, R. Known-at: only fixes published by T."""
    times = [e[0] for e in events]
    rows: list[dict[str, Any]] = []
    for ft, kind, d, value in events:
        key = kind.upper()
        for slot, (off, ih, im) in enumerate(ISSUES[key]):
            day = d.to_pydatetime() + timedelta(days=off)
            t = datetime(day.year, day.month, day.day, ih, im, tzinfo=UTC)
            hours = (ft - t).total_seconds() / 3600
            b = bucket_of(hours)
            if b is None or hours > MAX_HOURS:
                continue
            i = bisect.bisect_right(times, t) - 1
            if i < 0 or times[i] >= ft:
                continue
            lt, _, _, pl = events[i]
            gl, g, gf = _at(bars, lt), _at(bars, t), _at(bars, ft)
            if gl is None or g is None or gf is None or pl <= 0 or value <= 0:
                continue
            y = math.log(value / pl)
            w_pre = math.log(g[0] / gl[0])
            w_post = math.log(gf[0] / g[0])
            rows.append(
                {
                    "fix": key,
                    "slot": slot,
                    "bucket": b,
                    "hours": hours,
                    "t": t,
                    "fix_date": pd.Timestamp(d),
                    "y": y,
                    "w_pre": w_pre,
                    "w_post": w_post,
                    "r": y - w_pre - w_post,
                }
            )
    return pd.DataFrame(rows)


def shares(w_post: np.ndarray, r: np.ndarray) -> dict[str, Any]:
    """Second-moment shares of the full-pass-through error e = W_post + R (they sum to 1)."""
    e = w_post + r
    tot = float(np.mean(e * e))
    if tot <= 0:
        return {"n": len(e)}
    return {
        "n": len(e),
        "rms_error_rs_per_10k": math.sqrt(tot) * PER_10K,
        "share_world_post": float(np.mean(w_post * w_post)) / tot,
        "share_premium_residual": float(np.mean(r * r)) / tot,
        "share_cross_term": float(2 * np.mean(w_post * r)) / tot,
        "mean_abs_world_post_rs_per_10k": float(np.mean(np.abs(w_post))) * PER_10K,
        "mean_abs_premium_residual_rs_per_10k": float(np.mean(np.abs(r))) * PER_10K,
        "mean_premium_residual_rs_per_10k": float(np.mean(r)) * PER_10K,
    }


def decompose(rows: pd.DataFrame) -> dict[str, Any]:
    """Shares for all origins, by regime, by hours-to-fix bucket and by fix. Origins of one fix overlap: pooled, descriptive."""
    out: dict[str, Any] = {"all": shares(rows["w_post"].to_numpy(), rows["r"].to_numpy())}
    for reg in ("calm", "volatile"):
        s = rows[rows["regime"] == reg]
        if len(s):
            out[reg] = shares(s["w_post"].to_numpy(), s["r"].to_numpy())
    for b, _, _ in BUCKETS:
        s = rows[rows["bucket"] == b]
        if len(s):
            out[f"bucket {b}"] = shares(s["w_post"].to_numpy(), s["r"].to_numpy())
            for reg in ("calm", "volatile"):
                ss = s[s["regime"] == reg]
                if len(ss):
                    out[f"bucket {b} {reg}"] = shares(ss["w_post"].to_numpy(), ss["r"].to_numpy())
    for k in ("AM", "PM"):
        s = rows[rows["fix"] == k]
        if len(s):
            out[f"fix {k}"] = shares(s["w_post"].to_numpy(), s["r"].to_numpy())
    return out


def fold_components(
    rows: list[dict[str, Any]],
    folds: list[dict[str, Any]],
    events: list,
    bars: pd.Series,
    vol_ts: np.ndarray,
    vol: np.ndarray,
) -> pd.DataFrame:
    """Live P3 folds with a band: split y into W_pre, W_post, R. Decision at 22:15Z of d0, last fix = PM fix of d0."""
    pm = {e[2]: e for e in events if e[1] == "pm"}
    pm_dates = sorted(pm)
    out: list[dict[str, Any]] = []
    by_d0 = {f["d0"]: f for f in folds}
    for row in rows:
        d0 = pd.Timestamp(row["d0"])
        if d0 not in pm or str(row["d0"]) not in by_d0:
            continue
        j = pm_dates.index(d0)
        if j + 1 >= len(pm_dates):
            continue
        d1 = pm_dates[j + 1]
        lt, _, _, pl = pm[d0]
        ft, _, _, pf = pm[d1]
        t = datetime(d0.year, d0.month, d0.day, 22, 15, tzinfo=UTC)
        gl, g, gf = _at(bars, lt), _at(bars, t), _at(bars, ft)
        if gl is None or g is None or gf is None:
            continue
        y = math.log(pf / pl)
        w_pre = math.log(g[0] / gl[0])
        w_post = math.log(gf[0] / g[0])
        t_ns = np.array([np.datetime64(t.replace(tzinfo=None), "ns").astype("int64")])
        out.append(
            {
                "d0": str(row["d0"]),
                "regime": regime_flags(vol_ts, vol, t_ns)[0],
                "hit": bool(row["hit"]),
                "half": float(row["half"]),
                "y": y,
                "w_pre": w_pre,
                "w_post": w_post,
                "r": y - w_pre - w_post,
                "y_matches_fold": abs(math.expm1(y) - (pf / pl - 1.0)) < 1e-9,
            }
        )
    return pd.DataFrame(out)


def miss_attribution(fc: pd.DataFrame) -> dict[str, Any]:
    """For each missed band: does |W_post| alone, |R| alone, both or neither exceed the half-width?"""
    res: dict[str, Any] = {"folds": len(fc)}
    if fc.empty:
        return res
    for label, s in (
        ("all", fc),
        ("calm", fc[fc["regime"] == "calm"]),
        ("volatile", fc[fc["regime"] == "volatile"]),
    ):
        if s.empty:
            continue
        miss = s[~s["hit"]]
        wp = miss["w_post"].abs() > miss["half"]
        rr = miss["r"].abs() > miss["half"]
        res[label] = {
            "folds": len(s),
            "hit_rate": float(s["hit"].mean()),
            "misses": len(miss),
            "world_post_alone": int((wp & ~rr).sum()),
            "premium_alone": int((~wp & rr).sum()),
            "both": int((wp & rr).sum()),
            "neither": int((~wp & ~rr).sum()),
            "shares_all_folds": shares(s["w_post"].to_numpy(), s["r"].to_numpy()),
            "mean_half_width_rs_per_10k": float(s["half"].mean()) * PER_10K,
        }
    res["y_parity_mismatches"] = int((~fc["y_matches_fold"]).sum())
    return res


def yahoo_hourly_bars() -> pd.Series:  # pragma: no cover - network
    from scripts.analysis_range_intraday import load_hourly

    known, logp, _gvz_ts, _gvz, _meta = load_hourly()
    return pd.Series(np.exp(logp), index=pd.to_datetime(known, unit="s", utc=True))


def shard_main() -> dict[str, Any]:  # pragma: no cover - needs decrypted data
    from ml import nextfix as nf
    from scripts.analysis_range_diagnosis import walk_forward_rows

    full = nf.load_ibja_full()
    events = nf.fix_events(full)
    bars = yahoo_hourly_bars()
    vol_ts, vol = bar_volatility(bars)
    rows = origin_rows(events, bars)
    t_ns = np.array(
        [np.datetime64(t.replace(tzinfo=None), "ns").astype("int64") for t in rows["t"]]
    )
    rows["regime"] = regime_flags(vol_ts, vol, t_ns)
    rows = rows[rows["regime"] != ""].reset_index(drop=True)
    folds = nf.load_oos()
    band_rows = walk_forward_rows(folds)
    fc = fold_components(band_rows, folds, events, bars, vol_ts, vol)
    return {
        "origins": {"n": len(rows), "decomposition": decompose(rows)},
        "live_folds": miss_attribution(fc[fc["regime"] != ""].reset_index(drop=True))
        if len(fc)
        else {"folds": 0},
        "data": {
            "ibja_days": len(full),
            "bars_first": None if bars.empty else str(bars.index[0]),
            "bars_last": None if bars.empty else str(bars.index[-1]),
        },
    }


def main() -> int:  # pragma: no cover - CLI
    ap = argparse.ArgumentParser()
    ap.add_argument("--list-shards", action="store_true")
    ap.add_argument("--shard")
    ap.add_argument("--aggregate")
    ap.add_argument("--out")
    a = ap.parse_args()
    if a.list_shards:
        print(json.dumps(["main"]))
        return 0
    if a.shard:
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{a.shard}.json").write_text(
            json.dumps(shard_main(), indent=1, default=str), encoding="utf-8"
        )
        return 0
    if a.aggregate:
        files = sorted(Path(a.aggregate).glob("*.json"))
        if [f.stem for f in files] != ["main"]:
            raise SystemExit(f"expected shard files ['main'], found {[f.stem for f in files]}")
        rep = json.loads(files[0].read_text(encoding="utf-8"))
        rep["provenance"] = {
            "run_id": os.environ.get("GITHUB_RUN_ID"),
            "sha": os.environ.get("GITHUB_SHA"),
            "adr": "081",
            "script": "scripts/analysis_premium_decomposition.py",
        }
        Path(a.out).write_text(json.dumps(rep, indent=1), encoding="utf-8")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
