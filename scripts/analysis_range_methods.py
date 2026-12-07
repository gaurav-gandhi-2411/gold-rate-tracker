"""ADR 080 range backtest: current band vs B1, E3 (B2) and E5 on daily world gold x USD/INR parity.

Analysis-only (GitHub-hosted runner, nothing committed, aggregates only). The rules (formulas, windows,
metrics, gates, test) are the frozen ``RULE`` of ml/experiment_family.py (ADR 080); this file implements
them and must not change them. Contract of .github/workflows/analysis.yml:
  --list-shards | --shard KEY --out DIR | --aggregate DIR --out FILE

Every origin t uses data known at t only (a daily bar of date d is known at d 22:00Z). Forecast centre is 0
(random walk on the parity), interval [-w, +w], w = q x sigma x sqrt(h); q is the 80% quantile of the
standardised absolute error over the last 60 RESOLVED origins (t' + h <= t, which is the embargo).
"""

from __future__ import annotations

import sys

# analysis.yml's `plan` job runs this with bare Python (no numpy) to list shards: answer before the
# heavy imports below, or the whole run fails before any shard starts (first dispatch, 2026-12-07).
if "--list-shards" in sys.argv:
    print('["main"]')
    raise SystemExit(0)

import argparse
import json
import math
import os
from pathlib import Path
from typing import Any

import numpy as np

HORIZONS = (1, 2, 3, 5)  # business days
NOMINAL = 0.80
ALPHA = 0.2
CONF_WINDOW = 60
CONF_MIN = 20
E5_WINDOW = 500
E5_MIN = 250
HL_SLOW, HL_FAST = 10, 3
METHODS = ("current", "B1", "E3", "E5")
CHALLENGERS = ("B1", "E3", "E5")


def ewma_vol(r: np.ndarray, half_life: float) -> np.ndarray:
    """EWMA daily volatility; the value at index t uses returns[0..t] only; seeded with the first 20 returns."""
    lam = 0.5 ** (1.0 / half_life)
    v = np.empty(len(r))
    seed = float(np.mean(r[:20] ** 2)) if len(r) >= 20 else float(np.mean(r**2))
    prev = seed
    for i, x in enumerate(r):
        prev = lam * prev + (1 - lam) * x * x
        v[i] = prev
    return np.sqrt(v)


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def winkler_sym(w: np.ndarray, y: np.ndarray, alpha: float = ALPHA) -> np.ndarray:
    """Winkler score of the interval [-w, +w]."""
    miss = np.maximum(np.abs(y) - w, 0.0)
    return 2 * w + (2.0 / alpha) * miss


def conformal_q(z: np.ndarray, t: int, h: int) -> float:
    """80% conformal quantile of z over the last CONF_WINDOW resolved origins (t' + h <= t); nan if too few."""
    hi = t - h  # last resolved origin index
    if hi < 0:
        return float("nan")
    lo = max(0, hi - CONF_WINDOW + 1)
    s = z[lo : hi + 1]
    s = s[np.isfinite(s)]
    n = len(s)
    if n < CONF_MIN:
        return float("nan")
    k = min(n, math.ceil(NOMINAL * (n + 1)))
    return float(np.sort(s)[k - 1])


def bands_for_horizon(logp: np.ndarray, gvz_daily: np.ndarray, h: int) -> dict[str, np.ndarray]:
    """Half-widths w[method][t] (nan where undefined) and the realised y for one horizon."""
    n = len(logp)
    r = np.diff(logp, prepend=logp[0])  # r[0] = 0: no return before the first bar
    r1 = r[1:]
    slow = np.concatenate([[np.nan], ewma_vol(r1, HL_SLOW)])
    fast = np.concatenate([[np.nan], ewma_vol(r1, HL_FAST)])
    y = np.full(n, np.nan)
    y[: n - h] = logp[h:] - logp[: n - h]
    sig = {
        "current": slow,
        "B1": np.fmax(slow, fast),
        "E3": np.fmax(np.fmax(slow, fast), gvz_daily),
    }
    root_h = math.sqrt(h)
    out: dict[str, np.ndarray] = {}
    for m, s in sig.items():
        z = np.abs(y) / (s * root_h)
        w = np.full(n, np.nan)
        for t in range(n):
            if np.isfinite(s[t]):
                q = conformal_q(z, t, h)
                if np.isfinite(q):
                    w[t] = q * s[t] * root_h
        out[m] = w
    out["E5"] = e5_bands(slow, fast, gvz_daily, y, h)
    out["_y"] = y
    out["_slow"] = slow
    return out


def e5_bands(
    slow: np.ndarray, fast: np.ndarray, gvz: np.ndarray, y: np.ndarray, h: int
) -> np.ndarray:
    from sklearn.linear_model import QuantileRegressor

    n = len(y)
    root_h = math.sqrt(h)
    z = np.abs(y) / (slow * root_h)
    f1 = np.log(fast / slow)
    f2 = np.log(gvz / slow)
    x = np.column_stack([f1, f2])
    w = np.full(n, np.nan)
    for t in range(n):
        hi = t - h
        if hi < 0 or not (np.isfinite(slow[t]) and np.isfinite(f1[t]) and np.isfinite(f2[t])):
            continue
        lo = max(0, hi - E5_WINDOW + 1)
        zz, xx = z[lo : hi + 1], x[lo : hi + 1]
        ok = np.isfinite(zz) & np.isfinite(xx).all(axis=1)
        if ok.sum() < E5_MIN:
            continue
        model = QuantileRegressor(quantile=NOMINAL, alpha=0.0, solver="highs")
        model.fit(xx[ok], zz[ok])
        pred = float(model.predict(x[t : t + 1])[0])
        w[t] = max(pred, 0.0) * slow[t] * root_h
    return w


def hac_dm(d: np.ndarray, max_h: int) -> dict[str, float]:
    """One-sided Diebold-Mariano on d = loss(baseline) - loss(challenger) (positive favours the challenger).

    Newey-West (Bartlett) long-run variance, lag floor(4 (n/100)^(2/9)), Harvey-Leybourne-Newbold correction,
    Student t with n-1 df.
    """
    from scipy import stats

    d = d[np.isfinite(d)]
    n = len(d)
    if n < 30:
        return {"n": n, "stat": float("nan"), "p": float("nan"), "mean_diff": float("nan")}
    lag = math.floor(4 * (n / 100) ** (2 / 9))
    dm = d - d.mean()
    lrv = float(np.dot(dm, dm) / n)
    for j in range(1, lag + 1):
        g = float(np.dot(dm[j:], dm[:-j]) / n)
        lrv += 2 * (1 - j / (lag + 1)) * g
    if lrv <= 0:
        return {
            "n": n,
            "stat": float("nan"),
            "p": float("nan"),
            "mean_diff": float(d.mean()),
            "lag": lag,
        }
    stat = float(d.mean() / math.sqrt(lrv / n))
    hln = math.sqrt((n + 1 - 2 * max_h + max_h * (max_h - 1) / n) / n)
    stat *= hln
    p = float(1 - stats.t.cdf(stat, n - 1))
    return {"n": n, "stat": stat, "p": p, "mean_diff": float(d.mean()), "lag": lag}


def volatile_flag(slow: np.ndarray, min_past: int = 250) -> np.ndarray:
    """True where sigma_slow[t] exceeds the 67th percentile of sigma_slow over data strictly before t."""
    n = len(slow)
    flag = np.full(n, np.nan)
    for t in range(min_past, n):
        past = slow[1:t]
        past = past[np.isfinite(past)]
        if len(past) >= min_past and np.isfinite(slow[t]):
            flag[t] = 1.0 if slow[t] > np.quantile(past, 0.67) else 0.0
    return flag


def evaluate(logp: np.ndarray, gvz_daily: np.ndarray) -> dict[str, Any]:
    """Full evaluation on one aligned series; returns derived numbers only."""
    per_h = {h: bands_for_horizon(logp, gvz_daily, h) for h in HORIZONS}
    slow = per_h[HORIZONS[0]]["_slow"]
    vflag = volatile_flag(slow)
    n = len(logp)
    # common sample: origins where every method has a band at every horizon, with a regime flag
    common = np.isfinite(vflag)
    for h in HORIZONS:
        for m in METHODS:
            common &= np.isfinite(per_h[h][m])
        common &= np.isfinite(per_h[h]["_y"])
    idx = np.flatnonzero(common)
    out: dict[str, Any] = {"n_bars": int(n), "common_origins": len(idx)}
    if len(idx) == 0:
        return out
    out["origins_first_last_index"] = [int(idx[0]), int(idx[-1])]
    loss: dict[tuple[str, int], np.ndarray] = {}
    tables: dict[str, Any] = {}
    for m in METHODS:
        rows: dict[str, Any] = {}
        pooled_hits = pooled_n = 0
        for h in HORIZONS:
            w, y = per_h[h][m][idx], per_h[h]["_y"][idx]
            loss[(m, h)] = winkler_sym(w, y)
            hits = np.abs(y) <= w
            vol = vflag[idx] == 1.0
            for name, mask in (("all", np.ones(len(idx), bool)), ("volatile", vol), ("calm", ~vol)):
                k, nn = int(hits[mask].sum()), int(mask.sum())
                lo, hi = wilson(k, nn)
                rows[f"h{h}_{name}"] = {
                    "n": nn,
                    "coverage": k / nn if nn else None,
                    "wilson": [lo, hi],
                    "mean_width_pct": float(2 * np.mean(w[mask]) * 100) if nn else None,
                    "winkler": float(np.mean(loss[(m, h)][mask])) if nn else None,
                }
            pooled_hits += int(hits.sum())
            pooled_n += len(idx)
        lo, hi = wilson(pooled_hits, pooled_n)
        rows["pooled_all"] = {
            "n": pooled_n,
            "coverage": pooled_hits / pooled_n,
            "wilson": [lo, hi],
            "mean_width_pct": float(
                np.mean([2 * np.mean(per_h[h][m][idx]) * 100 for h in HORIZONS])
            ),
            "winkler": float(np.mean([np.mean(loss[(m, h)]) for h in HORIZONS])),
        }
        tables[m] = rows
    out["tables"] = tables
    tests: dict[str, Any] = {}
    for c in CHALLENGERS:
        d = np.mean(
            [loss[("current", h)] - loss[(c, h)] for h in HORIZONS], axis=0
        )  # per origin, mean over h
        res = hac_dm(d, max(HORIZONS))
        cur, ch = tables["current"]["pooled_all"], tables[c]["pooled_all"]
        gates = {
            "coverage_in_0.72_0.88": bool(0.72 <= ch["coverage"] <= 0.88),
            "wilson_contains_0.80": bool(ch["wilson"][0] <= NOMINAL <= ch["wilson"][1]),
            "width_le_1.10x_current": bool(ch["mean_width_pct"] <= 1.10 * cur["mean_width_pct"]),
        }
        tests[c] = {**res, "gates": gates, "all_gates": all(gates.values())}
    out["tests_vs_current"] = tests
    return out


def load_series() -> tuple[Any, Any]:  # pragma: no cover - network
    import pandas as pd
    import yfinance as yf

    frames = {}
    for tk in ("GC=F", "USDINR=X", "^GVZ"):
        last = None
        for _ in range(3):
            try:
                df = yf.download(tk, start="2000-01-01", progress=False, auto_adjust=False)
                if len(df):
                    last = df
                    break
            except Exception as exc:
                print(f"download {tk} failed: {exc}")
        if last is None:
            raise RuntimeError(f"no data for {tk}")
        col = last["Close"]
        s = col.iloc[:, 0] if hasattr(col, "columns") else col
        frames[tk] = s.rename(tk)
    df = pd.concat(frames.values(), axis=1)
    df.index = pd.to_datetime(df.index)
    df = df.dropna(subset=["GC=F"])
    df["USDINR=X"] = df["USDINR=X"].ffill(limit=3)
    df["^GVZ"] = df["^GVZ"].ffill(limit=3)
    df = df.dropna(subset=["USDINR=X"])
    return df, pd


def shard_main(out_dir: Path) -> dict[str, Any]:  # pragma: no cover - network
    df, _pd = load_series()
    gvz = df["^GVZ"].to_numpy(float) / 100.0 / math.sqrt(252)
    logp = np.log(df["GC=F"].to_numpy(float) * df["USDINR=X"].to_numpy(float))
    res = evaluate(logp, gvz)
    res["data"] = {
        "first_date": str(df.index[0].date()),
        "last_date": str(df.index[-1].date()),
        "gvz_first_date": str(df["^GVZ"].first_valid_index().date()),
        "rows": len(df),
        "note": "world-price parity only (no Indian premium); origins limited to those where GVZ and all methods exist",
    }
    return res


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
            json.dumps(shard_main(out), indent=1), encoding="utf-8"
        )
        return 0
    if a.aggregate:
        src = Path(a.aggregate)
        files = sorted(src.glob("*.json"))
        if [f.stem for f in files] != ["main"]:
            raise SystemExit(f"expected shard files ['main'], found {[f.stem for f in files]}")
        rep = json.loads(files[0].read_text(encoding="utf-8"))
        rep["provenance"] = {
            "run_id": os.environ.get("GITHUB_RUN_ID"),
            "sha": os.environ.get("GITHUB_SHA"),
            "adr": "080",
            "script": "scripts/analysis_range_methods.py",
        }
        Path(a.out).write_text(json.dumps(rep, indent=1), encoding="utf-8")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
