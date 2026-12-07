"""ADR 080 (amendment 2/3) intraday arm: range methods by HOURS to the IBJA fix, on hourly world parity.

Analysis-only (GitHub-hosted runner, aggregates only). The rules are RULE["intraday_arm"] of
ml/experiment_family.py; this file implements them and must not change them. Same CLI contract as
analysis.yml: --list-shards | --shard KEY --out DIR | --aggregate DIR --out FILE.

Unit: for a fix F (AM 06:30Z, PM 11:30Z) and an issue time T < F, y = ln P(F) - ln P(T), P = GC=F x USDINR=X,
forecast centre 0, interval [-w, +w], w = q x sigma_hourly x sqrt(hours to fix). A bar stamped t is known at
t + 1h; the value at time X is the last bar known at X.
"""

from __future__ import annotations

import sys

# analysis.yml's `plan` job runs this with bare Python (no numpy) to list shards: answer before the
# heavy imports below (see analysis_range_methods.py).
if "--list-shards" in sys.argv:
    print('["main"]')
    raise SystemExit(0)

import argparse
import json
import math
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.analysis_range_methods import ALPHA, NOMINAL, wilson, winkler_sym

FIXES = {"AM": (6, 30), "PM": (11, 30)}
ISSUES = {
    "AM": [(-1, 22, 15), (0, 1, 0), (0, 3, 30), (0, 5, 30)],  # (day offset, hour, minute) UTC
    "PM": [(-1, 22, 15), (0, 6, 30), (0, 8, 30), (0, 10, 30)],
}
BUCKETS = (("[1,3]", 1.0, 3.0), ("(3,6]", 3.0, 6.0), ("(6,10]", 6.0, 10.0), ("(10,14]", 10.0, 14.0))
MAX_HOURS = 14.0
MAX_STALE_H = 3.0  # an origin is dropped if the last bar known at issue or fix is older than this
BAR_KNOWN_LAG_H = 1.0
HL_SLOW, HL_FAST = 240, 72  # in valid hourly bars
CONF_WINDOW, CONF_MIN = 60, 20
E5_WINDOW, E5_MIN = 300, 150
GVZ_HOURLY_DIV = math.sqrt(252) * math.sqrt(23)
METHODS = ("current", "B1", "E3", "E5")


def bucket_of(hours: float) -> str | None:
    for name, lo, hi in BUCKETS:
        if (lo <= hours <= hi) if name == "[1,3]" else (lo < hours <= hi):
            return name
    return None


def ewma_valid(r: np.ndarray, valid: np.ndarray, half_life: float) -> np.ndarray:
    """EWMA volatility over VALID bar returns only; value at i uses returns[0..i]; nan until 20 valid returns."""
    lam = 0.5 ** (1.0 / half_life)
    out = np.full(len(r), np.nan)
    var = 0.0
    n_valid = 0
    seed: list[float] = []
    for i, x in enumerate(r):
        if valid[i]:
            n_valid += 1
            if n_valid <= 20:
                seed.append(x * x)
                var = float(np.mean(seed))
            else:
                var = lam * var + (1 - lam) * x * x
        if n_valid >= 20:
            out[i] = math.sqrt(var)
    return out


def build_origins(
    known_ts: np.ndarray,  # seconds since epoch, bar known-at times, sorted
    logp: np.ndarray,
    slow: np.ndarray,
    fast: np.ndarray,
    gvz_ts: np.ndarray,
    gvz_val: np.ndarray,  # daily GVZ/100, known at its date 22:00Z
) -> list[dict[str, Any]]:
    """All scorable origins with their data-known-at-issue features (no later data used)."""
    first = datetime.fromtimestamp(known_ts[0], UTC).date()
    last = datetime.fromtimestamp(known_ts[-1], UTC).date()
    origins: list[dict[str, Any]] = []
    d = first + timedelta(days=1)
    while d <= last:
        for fix, (fh, fm) in FIXES.items():
            f = datetime(d.year, d.month, d.day, fh, fm, tzinfo=UTC)
            ft = f.timestamp()
            jf = int(np.searchsorted(known_ts, ft, side="right")) - 1
            if jf < 0 or (ft - known_ts[jf]) / 3600 > MAX_STALE_H:
                continue
            for off, ih, im in ISSUES[fix]:
                day = d + timedelta(days=off)
                t = datetime(day.year, day.month, day.day, ih, im, tzinfo=UTC)
                tt = t.timestamp()
                hours = (ft - tt) / 3600
                b = bucket_of(hours)
                if b is None or hours > MAX_HOURS:
                    continue
                ji = int(np.searchsorted(known_ts, tt, side="right")) - 1
                if ji < 0 or (tt - known_ts[ji]) / 3600 > MAX_STALE_H or jf <= ji:
                    continue
                if not (np.isfinite(slow[ji]) and np.isfinite(fast[ji])):
                    continue
                gk = int(np.searchsorted(gvz_ts, tt, side="right")) - 1
                if gk < 0:
                    continue
                origins.append(
                    {
                        "t": tt,
                        "fix_t": ft,
                        "fix": fix,
                        "hours": hours,
                        "bucket": b,
                        "y": float(logp[jf] - logp[ji]),
                        "slow": float(slow[ji]),
                        "fast": float(fast[ji]),
                        "gvz": float(gvz_val[gk]) / GVZ_HOURLY_DIV,
                    }
                )
        d += timedelta(days=1)
    origins.sort(key=lambda o: (o["t"], o["fix_t"]))
    return origins


def _sigma(o: dict[str, Any], method: str) -> float:
    if method == "current":
        return o["slow"]
    if method == "B1":
        return max(o["slow"], o["fast"])
    return max(o["slow"], o["fast"], o["gvz"])  # E3


def widths(origins: list[dict[str, Any]]) -> dict[str, np.ndarray]:
    """w per method per origin (nan where undefined); q and E5 fits use only RESOLVED origins (fix_t <= t)."""
    n = len(origins)
    out = {m: np.full(n, np.nan) for m in METHODS}
    for i, o in enumerate(origins):
        resolved = [p for p in origins[:i] if p["fix_t"] <= o["t"]]
        same = [p for p in resolved if p["bucket"] == o["bucket"]][-CONF_WINDOW:]
        rh = math.sqrt(o["hours"])
        if len(same) >= CONF_MIN:
            k = min(len(same), math.ceil(NOMINAL * (len(same) + 1)))
            for m in ("current", "B1", "E3"):
                z = np.sort([abs(p["y"]) / (_sigma(p, m) * math.sqrt(p["hours"])) for p in same])
                out[m][i] = float(z[k - 1]) * _sigma(o, m) * rh
        fit = resolved[-E5_WINDOW:]
        if len(fit) >= E5_MIN:
            out["E5"][i] = e5_width(fit, o, rh)
    return out


def e5_width(fit: list[dict[str, Any]], o: dict[str, Any], rh: float) -> float:
    from sklearn.linear_model import QuantileRegressor

    x = np.array([[math.log(p["fast"] / p["slow"]), math.log(p["gvz"] / p["slow"])] for p in fit])
    z = np.array([abs(p["y"]) / (p["slow"] * math.sqrt(p["hours"])) for p in fit])
    ok = np.isfinite(x).all(axis=1) & np.isfinite(z)
    if ok.sum() < E5_MIN:
        return float("nan")
    model = QuantileRegressor(quantile=NOMINAL, alpha=0.0, solver="highs").fit(x[ok], z[ok])
    xo = np.array([[math.log(o["fast"] / o["slow"]), math.log(o["gvz"] / o["slow"])]])
    return max(float(model.predict(xo)[0]), 0.0) * o["slow"] * rh


def summarise(origins: list[dict[str, Any]], w: dict[str, np.ndarray]) -> dict[str, Any]:
    """Coverage, Wilson, width and Winkler per method per bucket and fix, on origins where every method has a band."""
    ok = np.ones(len(origins), bool)
    for m in METHODS:
        ok &= np.isfinite(w[m])
    idx = np.flatnonzero(ok)
    y = np.array([origins[i]["y"] for i in idx])
    out: dict[str, Any] = {"origins_total": len(origins), "origins_scored": len(idx)}
    if len(idx) == 0:
        return out
    bucket = np.array([origins[i]["bucket"] for i in idx])
    fix = np.array([origins[i]["fix"] for i in idx])
    out["first_issue_utc"] = datetime.fromtimestamp(origins[idx[0]]["t"], UTC).isoformat()
    out["last_issue_utc"] = datetime.fromtimestamp(origins[idx[-1]]["t"], UTC).isoformat()
    tables: dict[str, Any] = {}
    for m in METHODS:
        wm = w[m][idx]
        hit = np.abs(y) <= wm
        wk = winkler_sym(wm, y, ALPHA)
        rows: dict[str, Any] = {}
        groups = [(b, bucket == b) for b, _, _ in BUCKETS]
        groups += [(f"{b}|{f}", (bucket == b) & (fix == f)) for b, _, _ in BUCKETS for f in FIXES]
        groups.append(("all", np.ones(len(idx), bool)))
        for name, mask in groups:
            nn, kk = int(mask.sum()), int(hit[mask].sum())
            lo, hi = wilson(kk, nn)
            rows[name] = {
                "n": nn,
                "coverage": kk / nn if nn else None,
                "wilson": [lo, hi],
                "mean_width_pct": float(2 * wm[mask].mean() * 100) if nn else None,
                "winkler": float(wk[mask].mean()) if nn else None,
            }
        tables[m] = rows
    out["tables"] = tables
    gates: dict[str, Any] = {}
    for m in ("B1", "E3", "E5"):
        g: dict[str, Any] = {}
        for b, _, _ in BUCKETS:
            r, c = tables[m][b], tables["current"][b]
            if not r["n"]:
                continue
            g[b] = {
                "coverage_in_0.72_0.88": bool(0.72 <= r["coverage"] <= 0.88),
                "wilson_contains_0.80": bool(r["wilson"][0] <= NOMINAL <= r["wilson"][1]),
                "width_le_1.10x_current": bool(r["mean_width_pct"] <= 1.10 * c["mean_width_pct"]),
            }
        gates[m] = g
    out["gates_by_bucket"] = gates
    return out


def evaluate(
    known_ts: np.ndarray,
    logp: np.ndarray,
    gvz_ts: np.ndarray,
    gvz_val: np.ndarray,
) -> dict[str, Any]:
    r = np.diff(logp, prepend=logp[0])
    dt_h = np.diff(known_ts, prepend=known_ts[0]) / 3600
    valid = (dt_h > 0) & (dt_h <= MAX_STALE_H)  # a return across a closure is not an hourly return
    valid[0] = False
    slow = ewma_valid(r, valid, HL_SLOW)
    fast = ewma_valid(r, valid, HL_FAST)
    origins = build_origins(known_ts, logp, slow, fast, gvz_ts, gvz_val)
    return summarise(origins, widths(origins))


def epoch_seconds(idx: Any) -> np.ndarray:
    """Seconds since the epoch of a UTC DatetimeIndex, whatever its unit (pandas 3 defaults to
    microseconds, so `astype("int64") / 1e9` is wrong there: the first CI run scored 0 origins)."""
    import pandas as pd

    sec = (idx - pd.Timestamp("1970-01-01", tz="UTC")) / pd.Timedelta(seconds=1)
    out = np.asarray(sec, dtype=float)
    if len(out) and not (
        9e8 < out[0] < 4.2e9
    ):  # fail closed on a unit mistake (1998..2103; GVZ starts 2008)
        raise ValueError(f"implausible epoch seconds {out[0]}")
    return out


def load_hourly() -> tuple[
    np.ndarray, np.ndarray, np.ndarray, np.ndarray, dict[str, Any]
]:  # pragma: no cover
    import pandas as pd
    import yfinance as yf

    def dl(tk: str, **kw: Any) -> Any:
        for _ in range(3):
            try:
                df = yf.download(tk, progress=False, auto_adjust=False, **kw)
                if len(df):
                    c = df["Close"]
                    return (c.iloc[:, 0] if hasattr(c, "columns") else c).dropna()
            except Exception as exc:
                print(f"download {tk} failed: {exc}")
        raise RuntimeError(f"no data for {tk}")

    gc = dl("GC=F", period="730d", interval="1h")
    fx = dl("USDINR=X", period="730d", interval="1h")
    gvz = dl("^GVZ", period="max", interval="1d")
    gc.index = pd.to_datetime(gc.index, utc=True)
    fx.index = pd.to_datetime(fx.index, utc=True)
    fx_al = fx.reindex(gc.index, method="ffill", tolerance=pd.Timedelta(hours=6))
    df = pd.concat([gc.rename("gc"), fx_al.rename("fx")], axis=1).dropna()
    known = epoch_seconds(df.index + pd.Timedelta(hours=BAR_KNOWN_LAG_H))
    logp = np.log(df["gc"].to_numpy(float) * df["fx"].to_numpy(float))
    gi = pd.to_datetime(gvz.index).tz_localize(None).normalize() + pd.Timedelta(hours=22)
    gvz_ts = epoch_seconds(gi.tz_localize("UTC"))
    meta = {
        "first_bar_utc": str(df.index[0]),
        "last_bar_utc": str(df.index[-1]),
        "bars": len(df),
        "note": "world-price parity only (no Indian premium); hourly bars from Yahoo, about 2 years",
    }
    return known, logp, gvz_ts, gvz.to_numpy(float) / 100.0, meta


def shard_main() -> dict[str, Any]:  # pragma: no cover - network
    known, logp, gvz_ts, gvz_val, meta = load_hourly()
    res = evaluate(known, logp, gvz_ts, gvz_val)
    res["data"] = meta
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
        (out / f"{a.shard}.json").write_text(json.dumps(shard_main(), indent=1), encoding="utf-8")
        return 0
    if a.aggregate:
        files = sorted(Path(a.aggregate).glob("*.json"))
        if [f.stem for f in files] != ["main"]:
            raise SystemExit(f"expected shard files ['main'], found {[f.stem for f in files]}")
        rep = json.loads(files[0].read_text(encoding="utf-8"))
        rep["provenance"] = {
            "run_id": os.environ.get("GITHUB_RUN_ID"),
            "sha": os.environ.get("GITHUB_SHA"),
            "adr": "080",
            "script": "scripts/analysis_range_intraday.py",
        }
        Path(a.out).write_text(json.dumps(rep, indent=1), encoding="utf-8")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
