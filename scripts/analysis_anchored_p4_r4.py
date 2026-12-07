"""ADR 081 confirmatory backtest: the anchored forecast P4 and the premium-aware band R4 (tests Q1-Q4).

Analysis-only (GitHub-hosted runner; IBJA data is decrypted there and never written out; only derived
numbers leave it). Rules: the frozen RULE of ml/experiment_family_081.py (hash 6222db29...); this file
implements them. Where the frozen text leaves a detail open, the choice is in INTERPRETATION and printed
in the report; it is not an amendment. Contract of analysis.yml: --list-shards | --shard KEY --out DIR |
--aggregate DIR --out FILE. Scoring starts only after the PR carrying ADR 081 has merged (GG, 2026-12-07).

For a target fix F issued at T, L = last fix published at or before T (value pL):
  y       = ln(pF / pL),  W_pre = ln(G(T)/G(tL)),  W_post = ln(G(tF)/G(T)),  R = y - W_pre - W_post
  P4      centre c = beta x W_pre (beta: least squares through the origin of y on W_pre over the last 120
          resolved origins of the same fix, at least 40, clipped to [0, 1.5]); forecast pL x exp(c)
  e       = y - c
  E3c     half-width q x sigma x sqrt(hours),  sigma = max(slow, fast, GVZ-hourly)
  R4      half-width q x sqrt(sigma^2 x hours + s_R^2),  s_R^2 = EWMA (half-life 10 resolved fixes of the same kind) of R^2
  q       80% conformal quantile of |e| / scale over the last 60 resolved origins of the same hours-to-fix bucket (>= 20)
Common target of the band tests (PM targets with a live fold): Y = ln(pF / pm0), pm0 = PM fix of the previous
IBJA day, the live fold's own target, so the live band is scored on the same quantity.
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

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.analysis_range_intraday import (
    BUCKETS,
    GVZ_HOURLY_DIV,
    HL_FAST,
    HL_SLOW,
    ISSUES,
    MAX_HOURS,
    MAX_STALE_H,
    bucket_of,
    ewma_valid,
)
from scripts.analysis_range_methods import ALPHA, NOMINAL, hac_dm, wilson

BETA_WINDOW, BETA_MIN, BETA_MAX = 120, 40, 1.5
CONF_WINDOW, CONF_MIN = 60, 20
SR_HALF_LIFE = 10  # resolved fixes of the same kind
MIN_SR_FIXES = 3
PER_10K = 1e4
INTERPRETATION = {
    "Q1 sample": "PM target, after-close issue (22:15Z of the previous calendar day), where the last fix is the PM fix of the "
    "P3 decision day d0 and the bars are fresh; P3 errors come from analysis_point_models.daily_arm (same pairs as ADR 080)",
    "Q2": "per target fix, the loss differential (hold minus P4, absolute error in Rs/g) is averaged over that fix's scored slots, "
    "then one-sided HAC Diebold-Mariano over the fixes in time order",
    "Q3/Q4 sample": "PM targets that have a live fold band (analysis_range_diagnosis.walk_forward_rows) for their d0; all methods "
    "scored on Y = ln(pF/pm0), the live fold's own target; the live band is the fold's own, unchanged for every later slot",
    "current band in log units": "interval [ln(1 + pred - half), ln(1 + pred + half)] of the fold's simple-return band, "
    "asymmetric; Winkler computed on that interval",
    "s_R per resolved fix": "R of the fix's last issue slot before it (the one with the most information), taken once per fix",
    "conformal window": "origins of both fixes pooled within the hours-to-fix bucket; each resolved origin enters with the e and "
    "scale it had at its own issue time (its own beta, its own s_R)",
    "scored origins": "those with beta, both bands and s_R defined; the earlier ones are not scored",
}


def winkler_interval(
    lo: np.ndarray, hi: np.ndarray, y: np.ndarray, alpha: float = ALPHA
) -> np.ndarray:
    return (hi - lo) + (2.0 / alpha) * (np.maximum(lo - y, 0.0) + np.maximum(y - hi, 0.0))


def hourly_features(known_ts: np.ndarray, logp: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    r = np.diff(logp, prepend=logp[0])
    dt_h = np.diff(known_ts, prepend=known_ts[0]) / 3600
    valid = (dt_h > 0) & (dt_h <= MAX_STALE_H)
    valid[0] = False
    return ewma_valid(r, valid, HL_SLOW), ewma_valid(r, valid, HL_FAST)


def _bar(known_ts: np.ndarray, t: float) -> int | None:
    j = int(np.searchsorted(known_ts, t, side="right")) - 1
    if j < 0 or (t - known_ts[j]) / 3600 > MAX_STALE_H:
        return None
    return j


def build_origins(
    events: list,
    known_ts: np.ndarray,
    logp: np.ndarray,
    slow: np.ndarray,
    fast: np.ndarray,
    gvz_ts: np.ndarray,
    gvz_val: np.ndarray,
) -> list[dict[str, Any]]:
    """Every (target fix, issue slot) with its known-at features. Known-at: only fixes and bars at or before T."""
    times = [e[0].timestamp() for e in events]
    pm_dates = [pd_ts for (_, k, pd_ts, _) in events if k == "pm"]
    pm_val = {pd_ts: v for (_, k, pd_ts, v) in events if k == "pm"}
    out: list[dict[str, Any]] = []
    for ft_dt, kind, d, value in events:
        key = kind.upper()
        ft = ft_dt.timestamp()
        jf = _bar(known_ts, ft)
        if jf is None:
            continue
        pm0 = pm0_date = None
        if key == "PM":
            k = pm_dates.index(d)
            if k > 0:
                pm0_date = pm_dates[k - 1]
                pm0 = pm_val[pm0_date]
        for slot, (off, ih, im) in enumerate(ISSUES[key]):
            day = d.to_pydatetime() + timedelta(days=off)
            t = datetime(day.year, day.month, day.day, ih, im, tzinfo=UTC).timestamp()
            hours = (ft - t) / 3600
            b = bucket_of(hours)
            if b is None or hours > MAX_HOURS:
                continue
            i = bisect.bisect_right(times, t) - 1
            if i < 0 or times[i] >= ft:
                continue
            lt, _, _, pl = events[i]
            ji, jl = _bar(known_ts, t), _bar(known_ts, lt.timestamp())
            if ji is None or jl is None or jf <= ji or pl <= 0 or value <= 0:
                continue
            if not (np.isfinite(slow[ji]) and np.isfinite(fast[ji])):
                continue
            gk = int(np.searchsorted(gvz_ts, t, side="right")) - 1
            if gk < 0:
                continue
            gvz = float(gvz_val[gk]) / GVZ_HOURLY_DIV
            y = math.log(value / pl)
            wpre = float(logp[ji] - logp[jl])
            wpost = float(logp[jf] - logp[ji])
            out.append(
                {
                    "t": t,
                    "ft": ft,
                    "fix": key,
                    "slot": slot,
                    "bucket": b,
                    "hours": hours,
                    "d": d,
                    "pl": pl,
                    "pf": value,
                    "y": y,
                    "wpre": wpre,
                    "wpost": wpost,
                    "r": y - wpre - wpost,
                    "sig": max(float(slow[ji]), float(fast[ji]), gvz),
                    "pm0_date": pm0_date,
                    "base": math.log(pl / pm0)
                    if pm0
                    else None,  # ln(pL / pm0): L relative to the live fold's pm0
                }
            )
    out.sort(key=lambda o: (o["t"], o["ft"]))
    return out


def _quantile_rank(z: np.ndarray) -> float:
    zs = np.sort(z)
    k = min(len(zs), math.ceil(NOMINAL * (len(zs) + 1)))
    return float(zs[k - 1])


def sr2_series(origins: list[dict[str, Any]]) -> dict[str, tuple[list[float], list[float]]]:
    """Per fix kind: (fix times, running EWMA of R^2 over those fixes in time order). R is taken from each fix's last slot."""
    last: dict[tuple[str, float], dict[str, Any]] = {}
    for o in origins:  # origins are sorted by t, so the last write per fix is its last slot
        last[(o["fix"], o["ft"])] = o
    res: dict[str, tuple[list[float], list[float]]] = {}
    lam = 0.5 ** (1.0 / SR_HALF_LIFE)
    for kind in ("AM", "PM"):
        fts = sorted(ft for (k, ft) in last if k == kind)
        s2: list[float] = []
        cur = float("nan")
        for ft in fts:
            r2 = last[(kind, ft)]["r"] ** 2
            cur = r2 if math.isnan(cur) else lam * cur + (1 - lam) * r2
            s2.append(cur)
        res[kind] = (fts, s2)
    return res


def score(origins: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Walk forward in issue-time order; attach beta, centre, e and the E3c / R4 half-widths. Returns scored rows."""
    sr = sr2_series(origins)
    n = len(origins)
    beta_i = np.full(n, np.nan)
    e = np.full(n, np.nan)
    sr2 = np.full(n, np.nan)
    wE = np.full(n, np.nan)
    wR = np.full(n, np.nan)
    for i, o in enumerate(origins):
        resolved = [j for j in range(i) if origins[j]["ft"] <= o["t"]]
        same_fix = [j for j in resolved if origins[j]["fix"] == o["fix"]][-BETA_WINDOW:]
        if len(same_fix) >= BETA_MIN:
            x = np.array([origins[j]["wpre"] for j in same_fix])
            yy = np.array([origins[j]["y"] for j in same_fix])
            den = float(np.dot(x, x))
            beta_i[i] = min(max(float(np.dot(x, yy) / den), 0.0), BETA_MAX) if den > 0 else 1.0
            e[i] = o["y"] - beta_i[i] * o["wpre"]
        fts, s2 = sr[o["fix"]]
        m = bisect.bisect_right(fts, o["t"])  # fixes with ft <= t
        if m >= MIN_SR_FIXES:
            sr2[i] = s2[m - 1]
        if not (np.isfinite(e[i]) and np.isfinite(sr2[i])):
            continue
        win = [
            j
            for j in resolved
            if origins[j]["bucket"] == o["bucket"] and np.isfinite(e[j]) and np.isfinite(sr2[j])
        ][-CONF_WINDOW:]
        if len(win) < CONF_MIN:
            continue
        zE = np.array(
            [abs(e[j]) / (origins[j]["sig"] * math.sqrt(origins[j]["hours"])) for j in win]
        )
        zR = np.array(
            [
                abs(e[j]) / math.sqrt(origins[j]["sig"] ** 2 * origins[j]["hours"] + sr2[j])
                for j in win
            ]
        )
        wE[i] = _quantile_rank(zE) * o["sig"] * math.sqrt(o["hours"])
        wR[i] = _quantile_rank(zR) * math.sqrt(o["sig"] ** 2 * o["hours"] + sr2[i])
    rows = []
    for i, o in enumerate(origins):
        if np.isfinite(wE[i]) and np.isfinite(wR[i]):
            beta = float(beta_i[i])
            rows.append(
                {**o, "beta": beta, "e": float(e[i]), "wE": float(wE[i]), "wR": float(wR[i])}
            )
    return rows


def point_errors(rows: list[dict[str, Any]]) -> None:
    """Rs/g absolute errors of hold, P4 and the fixed-beta variants, added in place."""
    for o in rows:
        o["err_hold"] = abs(o["pl"] - o["pf"])
        for name, b in (("P4", o["beta"]), ("P4_b1", 1.0), ("P4_b05", 0.5)):
            o[f"err_{name}"] = abs(o["pl"] * math.exp(b * o["wpre"]) - o["pf"])


def per_fix_mean(
    rows: list[dict[str, Any]], key: str
) -> tuple[list[tuple[str, float]], np.ndarray]:
    groups: dict[tuple[str, float], list[float]] = {}
    for o in rows:
        groups.setdefault((o["fix"], o["ft"]), []).append(o[key])
    keys = sorted(groups, key=lambda k: k[1])
    return [(f"{k[0]}@{k[1]:.0f}", k[1]) for k in keys], np.array(
        [float(np.mean(groups[k])) for k in keys]
    )


def dm(d: np.ndarray, label: str) -> dict[str, Any]:
    r = hac_dm(np.asarray(d, float), 1)
    r["test"] = label
    return r


def tests_q2(rows: list[dict[str, Any]]) -> dict[str, Any]:
    for o in rows:
        o["d_hold_p4"] = o["err_hold"] - o["err_P4"]
    _, d = per_fix_mean(rows, "d_hold_p4")
    return dm(d, "Q2 P4 vs hold (MAE, per target fix)")


def tests_q1(rows: list[dict[str, Any]], daily: Any) -> dict[str, Any]:
    """P4 at the PM after-close slot vs P3 on the same target fix (daily: DataFrame with d0, d1, err_P3)."""
    p3 = {(pd_ts_key(r.d0), pd_ts_key(r.d1)): float(r.err_P3) for r in daily.itertuples()}
    d = []
    for o in rows:
        if o["fix"] != "PM" or o["slot"] != 0 or o["pm0_date"] is None:
            continue
        k = (pd_ts_key(o["pm0_date"]), pd_ts_key(o["d"]))
        # the last fix must be the PM fix of d0: its value equals pm0 (base == 0)
        if k in p3 and abs(o["base"]) < 1e-12:
            d.append(p3[k] - o["err_P4"])
    out = dm(np.array(d), "Q1 P4 vs P3 (MAE, PM after-close slot)")
    out["pairs"] = len(d)
    return out


def pd_ts_key(ts: Any) -> str:
    return str(ts)[:10]


def band_tables(rows: list[dict[str, Any]], live: dict[str, dict[str, float]]) -> dict[str, Any]:
    """Q3/Q4 and the width/coverage tables on PM targets with a live fold band."""
    sample = []
    for o in rows:
        fold = (
            live.get(pd_ts_key(o["pm0_date"]))
            if o["fix"] == "PM" and o["pm0_date"] is not None
            else None
        )
        if not fold:
            continue
        y_full = o["base"] + o["y"]  # Y = ln(pF/pm0) = ln(pL/pm0) + ln(pF/pL)
        lo = math.log(max(1.0 + fold["pred"] - fold["half"], 1e-9))
        hi = math.log(1.0 + fold["pred"] + fold["half"])
        e = o["e"]
        wk_cur = float(winkler_interval(np.array([lo]), np.array([hi]), np.array([y_full]))[0])
        wk_E = float(2 * o["wE"] + (2 / ALPHA) * max(abs(e) - o["wE"], 0.0))
        wk_R = float(2 * o["wR"] + (2 / ALPHA) * max(abs(e) - o["wR"], 0.0))
        sample.append(
            {
                **o,
                "w_cur": hi - lo,
                "hit_cur": bool(lo <= y_full <= hi),
                "wk_cur": wk_cur,
                "wk_E": wk_E,
                "wk_R": wk_R,
                "hit_E": abs(e) <= o["wE"],
                "hit_R": abs(e) <= o["wR"],
            }
        )
    out: dict[str, Any] = {"origins": len(sample)}
    if not sample:
        return out
    for o in sample:
        o["d_cur_R"] = o["wk_cur"] - o["wk_R"]
        o["d_E_R"] = o["wk_E"] - o["wk_R"]
    _, d3 = per_fix_mean(sample, "d_cur_R")
    _, d4 = per_fix_mean(sample, "d_E_R")
    out["tests"] = {
        "Q3_R4_vs_current": dm(d3, "Q3 R4 vs current (Winkler, per target fix)"),
        "Q4_R4_vs_E3_centered_P4": dm(d4, "Q4 R4 vs E3 centered on P4 (Winkler, per target fix)"),
    }
    tab: dict[str, Any] = {}
    for label, sel in [("all", sample)] + [
        (b, [o for o in sample if o["bucket"] == b]) for b, _, _ in BUCKETS
    ]:
        if not sel:
            continue
        cell: dict[str, Any] = {"n": len(sel)}
        for m, hit, wid, wk in (
            ("current", "hit_cur", None, "wk_cur"),
            ("E3_centered_P4", "hit_E", "wE", "wk_E"),
            ("R4", "hit_R", "wR", "wk_R"),
        ):
            k = sum(1 for o in sel if o[hit])
            lo_w, hi_w = wilson(k, len(sel))
            width = (
                float(np.mean([o["w_cur"] for o in sel]))
                if wid is None
                else float(np.mean([2 * o[wid] for o in sel]))
            )
            cell[m] = {
                "coverage": k / len(sel),
                "wilson": [lo_w, hi_w],
                "mean_width_rs_per_10k": width * PER_10K,
                "mean_winkler": float(np.mean([o[wk] for o in sel])),
            }
        tab[label] = cell
    out["tables"] = tab
    cur_w = tab["all"]["current"]["mean_width_rs_per_10k"]
    out["gates"] = {
        m: {
            "coverage_in_0.72_0.88": bool(0.72 <= tab["all"][m]["coverage"] <= 0.88),
            "wilson_contains_0.80": bool(
                tab["all"][m]["wilson"][0] <= NOMINAL <= tab["all"][m]["wilson"][1]
            ),
            "width_le_1.10x_current": bool(tab["all"][m]["mean_width_rs_per_10k"] <= 1.10 * cur_w),
        }
        for m in ("E3_centered_P4", "R4")
    }
    return out


def point_tables(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "origins": len(rows),
        "mean_beta": float(np.mean([o["beta"] for o in rows])),
    }
    for label, sel in [("all", rows)] + [
        (b, [o for o in rows if o["bucket"] == b]) for b, _, _ in BUCKETS
    ]:
        if sel:
            out[label] = {
                "n": len(sel),
                **{
                    f"mae_{m}": float(np.mean([o[f"err_{m}"] for o in sel]))
                    for m in ("hold", "P4", "P4_b1", "P4_b05")
                },
            }
    return out


def live_bands(folds: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    from scripts.analysis_range_diagnosis import walk_forward_rows

    rows = walk_forward_rows(folds)
    by = {str(f["d0"]): f for f in folds}
    out: dict[str, dict[str, float]] = {}
    for r in rows:
        f = by[str(r["d0"])]
        out[str(r["d0"])[:10]] = {"half": float(r["half"]), "pred": math.exp(f["ret"]) - 1.0}
    return out


def evaluate(
    events: list,
    known_ts: np.ndarray,
    logp: np.ndarray,
    gvz_ts: np.ndarray,
    gvz_val: np.ndarray,
    daily: Any,
    live: dict[str, dict[str, float]],
) -> dict[str, Any]:
    slow, fast = hourly_features(known_ts, logp)
    origins = build_origins(events, known_ts, logp, slow, fast, gvz_ts, gvz_val)
    rows = score(origins)
    point_errors(rows)
    out: dict[str, Any] = {
        "interpretation": INTERPRETATION,
        "origins_built": len(origins),
        "origins_scored": len(rows),
    }
    if rows:
        out["points"] = point_tables(rows)
        out["tests"] = {"Q1_P4_vs_P3": tests_q1(rows, daily), "Q2_P4_vs_hold": tests_q2(rows)}
        out["bands"] = band_tables(rows, live)
        out["tests"].update(out["bands"].get("tests", {}))
    return out


def shard_main() -> dict[str, Any]:  # pragma: no cover - needs decrypted data and network
    from ml import nextfix as nf
    from ml.macro import load_macro_features
    from scripts.analysis_point_models import daily_arm
    from scripts.analysis_range_intraday import load_hourly

    full = nf.load_ibja_full()
    events = nf.fix_events(full)
    known, logp, gvz_ts, gvz, meta = load_hourly()
    pairs = nf.build_pairs(
        full.dropna(subset=["pm"]).reset_index(drop=True), nf.global_series(load_macro_features())
    )
    daily = daily_arm(pairs)
    folds = nf.load_oos()
    res = evaluate(events, known, logp, gvz_ts, gvz, daily, live_bands(folds))
    res["data"] = {
        **meta,
        "ibja_days": len(full),
        "p3_pairs": len(daily),
        "live_folds": len(folds),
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
            "script": "scripts/analysis_anchored_p4_r4.py",
        }
        Path(a.out).write_text(json.dumps(rep, indent=1), encoding="utf-8")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
