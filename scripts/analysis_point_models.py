"""ADR 080 point-model backtest: E1, E2, E4 against P3 and hold on IBJA fixes (tests P1-P5).

Analysis-only (GitHub-hosted runner; IBJA data is decrypted there and never written out). The rules
(metric, test, family) are the frozen RULE of ml/experiment_family.py (hash 6c0f70fa...); this file
implements them. Where the frozen text leaves a modelling detail to the implementation, the choice is
stated in INTERPRETATION below and printed in the report; it is not an amendment. Contract of
analysis.yml: --list-shards | --shard KEY --out DIR | --aggregate DIR --out FILE.

Forecast of a fix F issued at T from the latest published fix `base` before T: pred = base x exp(ret).
  hold  ret = 0
  P3    ml.nextfix.predict_p3 (live champion): ret = b x world move of the decision day
  E1    ret = ln(k x G / base), G = world value gold_usd x usd_inr at the decision time, k = EWMA
        (half-life 10 resolved pairs) of fix/G over pairs whose target fix is already published
  E2    E1 with G read from the latest hourly bar at each E2 issue time and k kept per (fix, slot)
  E4    E1 with k multiplied by exp(drift): ridge drift on [k trend, duty-change proximity, festival
        window, wedding season, Budget window] fitted to past log(fix/(k G)); each feature is kept only
        if it lowers the walk-forward MAE over the last 60 resolved pairs (greedy forward selection)
Loss = absolute error in Rs/g of the predicted fix; one-sided HAC Diebold-Mariano, challenger better.
"""

from __future__ import annotations

import sys

# analysis.yml's `plan` job runs this with bare Python (no numpy/pandas) to list shards: answer
# before the heavy imports below (see analysis_range_methods.py).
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
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.analysis_range_intraday import BUCKETS, ISSUES, MAX_HOURS, bucket_of
from scripts.analysis_range_methods import hac_dm

K_HALF_LIFE = 10  # resolved pairs
K_SLOW_HALF_LIFE = 40
K_MIN_RESOLVED = 20
INNER_WINDOW = 60
RIDGE_ALPHA = 1.0
FEATURES = ("k_trend", "duty_recent", "festival", "wedding", "budget")
INTERPRETATION = {
    "P1/P2/P5 sample": "decision at the US close of an IBJA day, target = next IBJA day's PM fix (the P3 pair), "
    "full history from the 61st resolved pair, paired by decision day",
    "P3/P4 sample": "E2 slots (ADR 080 intraday issue times) on days with hourly bars; P3 test compares E2 at the "
    "PM after-close slot with P3 on the same target fix; P4 averages the loss differential over the slots of a "
    "target fix (so overlapping slots count once) and compares E2 with hold",
    "E2": "E1 with the hourly bar value at each issue time and a per-(fix, slot) k",
    "E4": "ridge drift on k-trend and calendar features chosen by inner walk-forward MAE; zero drift if none helps",
    "loss": "absolute error in Rs/g of the predicted fix",
}


def ewma_last(values: np.ndarray, half_life: float) -> float:
    return float(pd.Series(values).ewm(halflife=half_life).mean().iloc[-1])


def ridge_fit_predict(
    x: np.ndarray, y: np.ndarray, xq: np.ndarray, alpha: float = RIDGE_ALPHA
) -> float:
    mu, sd = x.mean(0), x.std(0) + 1e-12
    z = (x - mu) / sd
    yc = y - y.mean()
    w = np.linalg.solve(z.T @ z + alpha * np.eye(z.shape[1]), z.T @ yc)
    return float(y.mean() + ((xq - mu) / sd) @ w)


def calendar_features(d0: pd.Timestamp) -> list[float]:
    from ml import calendar_events as ce

    q = d0.date() if isinstance(d0, pd.Timestamp) else d0
    return [
        float(ce.get_duty_event_proximity(q)["is_duty_event_recent"]),
        float(ce.get_festival_info(q)["is_festival_window"]),
        float(ce.get_wedding_season_info(q)["is_wedding_season"]),
        float(ce.get_budget_window_info(q)["is_budget_window"]),
    ]


def _inner_mae(x: np.ndarray, u: np.ndarray, cols: list[int]) -> float:
    """Walk-forward MAE of the ridge drift on the last INNER_WINDOW resolved pairs (cols empty: zero drift)."""
    n = len(u)
    errs = []
    for j in range(max(n - INNER_WINDOW, 30), n):
        pred = ridge_fit_predict(x[:j][:, cols], u[:j], x[j : j + 1, cols][0]) if cols else 0.0
        errs.append(abs(u[j] - pred))
    return float(np.mean(errs)) if errs else float("inf")


def select_features(x: np.ndarray, u: np.ndarray) -> list[int]:
    """Greedy forward selection: add the feature that lowers the inner MAE most; stop when none does."""
    chosen: list[int] = []
    best = _inner_mae(x, u, chosen)
    while True:
        cand = [(f, _inner_mae(x, u, [*chosen, f])) for f in range(x.shape[1]) if f not in chosen]
        if not cand:
            break
        f, m = min(cand, key=lambda t: t[1])
        if m < best:
            chosen.append(f)
            best = m
        else:
            break
    return chosen


def daily_arm(pairs: pd.DataFrame, min_train: int = 60) -> pd.DataFrame:
    """One row per resolved decision day: errors (Rs/g) and returns of hold, P3, E1, E4."""
    from ml import nextfix as nf

    res = pairs[pairs["d1"].notna()].reset_index(drop=True)
    g0 = res["g0"].to_numpy(float)
    pm0 = res["pm0"].to_numpy(float)
    pm1 = res["pm1"].to_numpy(float)
    ratio = pm1 / g0
    # causal EWMAs: kf[j] uses ratio[0..j] only. Pair j is resolved at decision day i iff j < i
    # (d1_j is the next IBJA day after d0_j, so d1_j <= d0_{j+1} <= d0_i); checked in the loop.
    kf = pd.Series(ratio).ewm(halflife=K_HALF_LIFE).mean().to_numpy()
    ks = pd.Series(ratio).ewm(halflife=K_SLOW_HALF_LIFE).mean().to_numpy()
    cal = np.array([calendar_features(d) for d in res["d0"]])
    rows = []
    for i in range(min_train, len(res)):
        row = res.iloc[i]
        idx = np.flatnonzero((res["d1"] <= row["d0"]).to_numpy())
        if not np.array_equal(idx, np.arange(i)):
            raise ValueError(f"resolved set is not the prefix at pair {i}")
        k = float(kf[i - 1])
        ret = {
            "hold": 0.0,
            "P3": float(nf.predict_p3(res.iloc[:i], row).ret),
            "E1": math.log(k * g0[i] / pm0[i]),
        }
        # E4: drift on the error of E1's k over pairs 1..i-1, features known before each pair
        u = np.log(ratio[1:i] / kf[: i - 1])
        x = np.column_stack([np.log(kf[: i - 1] / ks[: i - 1]), cal[1:i]])
        chosen: list[int] = []
        drift = 0.0
        if len(u) > 80:
            chosen = select_features(x, u)
            xq = np.r_[math.log(k / ks[i - 1]), cal[i]]
            drift = ridge_fit_predict(x[:, chosen], u, xq[chosen]) if chosen else 0.0
        ret["E4"] = math.log(k * math.exp(drift) * g0[i] / pm0[i])
        rec: dict[str, Any] = {"d0": row["d0"], "d1": row["d1"], "n_features": len(chosen)}
        for m, r in ret.items():
            rec[f"err_{m}"] = abs(pm0[i] * math.exp(r) - pm1[i])
            rec[f"ret_{m}"] = r
        rec["actual"] = math.log(pm1[i] / pm0[i])
        rows.append(rec)
    return pd.DataFrame(rows)


def hourly_arm(events: list, bars: pd.Series) -> pd.DataFrame:
    """One row per (target fix, E2 slot): E2 and hold errors, hours to the fix."""
    from ml import nextfix_intraday as ni

    rows: list[dict[str, Any]] = []
    hist: dict[
        tuple[str, int], list[tuple[datetime, float]]
    ] = {}  # (kind, slot) -> [(fix time, ratio)]
    for ft, kind, d, value in events:
        key_kind = kind.upper()
        for slot, (off, ih, im) in enumerate(ISSUES[key_kind]):
            day = d.to_pydatetime() + timedelta(days=off)
            t = datetime(day.year, day.month, day.day, ih, im, tzinfo=UTC)
            hours = (ft - t).total_seconds() / 3600
            b = bucket_of(hours)
            if b is None or hours > MAX_HOURS:
                continue
            past = [e for e in events if e[0] <= t]
            g = ni.value_at(bars, t)
            if not past or g is None:
                continue
            base = past[-1][3]
            resolved = [r for (rt, r) in hist.get((key_kind, slot), []) if rt <= t]
            if len(resolved) >= K_MIN_RESOLVED and base > 0 and g[0] > 0:
                k = ewma_last(np.array(resolved), K_HALF_LIFE)
                pred = k * g[0]
                rows.append(
                    {
                        "fix": key_kind,
                        "slot": slot,
                        "bucket": b,
                        "fix_date": pd.Timestamp(d),
                        "t": t,
                        "hours": hours,
                        "err_E2": abs(pred - value),
                        "err_hold": abs(base - value),
                        "dir_E2": float(np.sign(pred - base) == np.sign(value - base))
                        if value != base
                        else np.nan,
                        "ret_E2": math.log(pred / base),
                        "actual": math.log(value / base),
                    }
                )
            if g[0] > 0:
                hist.setdefault((key_kind, slot), []).append((ft, value / g[0]))
    return pd.DataFrame(rows)


def dm_row(d: np.ndarray, label: str) -> dict[str, Any]:
    r = hac_dm(np.asarray(d, float), 1)
    r["test"] = label
    return r


def evaluate(daily: pd.DataFrame, hourly: pd.DataFrame) -> dict[str, Any]:
    out: dict[str, Any] = {"interpretation": INTERPRETATION}
    if len(daily):
        out["daily"] = {
            "n": len(daily),
            "first_d0": str(daily["d0"].iloc[0].date()),
            "last_d0": str(daily["d0"].iloc[-1].date()),
            "mae_rs_per_g": {
                m: float(daily[f"err_{m}"].mean()) for m in ("hold", "P3", "E1", "E4")
            },
            "direction_accuracy": {
                m: float(
                    (np.sign(daily[f"ret_{m}"]) == np.sign(daily["actual"]))[
                        daily["actual"] != 0
                    ].mean()
                )
                for m in ("P3", "E1", "E4")
            },
            "e4_mean_features_kept": float(daily["n_features"].mean()),
            "tests": {
                "P1_E1_vs_P3": dm_row((daily["err_P3"] - daily["err_E1"]).to_numpy(), "E1 vs P3"),
                "P2_E1_vs_hold": dm_row(
                    (daily["err_hold"] - daily["err_E1"]).to_numpy(), "E1 vs hold"
                ),
                "P5_E4_vs_E1": dm_row((daily["err_E1"] - daily["err_E4"]).to_numpy(), "E4 vs E1"),
            },
        }
    if len(hourly):
        by_bucket = {}
        for b, _, _ in BUCKETS:
            s = hourly[hourly["bucket"] == b]
            if len(s):
                by_bucket[b] = {
                    "n": len(s),
                    "mae_E2": float(s["err_E2"].mean()),
                    "mae_hold": float(s["err_hold"].mean()),
                    "direction_accuracy_E2": float(s["dir_E2"].mean()),
                }
        per_fix = hourly.groupby(["fix", "fix_date"]).apply(
            lambda s: pd.Series({"d": float((s["err_hold"] - s["err_E2"]).mean())}),
            include_groups=False,
        )
        out["hourly"] = {
            "n_origins": len(hourly),
            "n_target_fixes": len(per_fix),
            "by_hours_to_fix": by_bucket,
            "by_slot": {
                f"{f}_slot{s}": {
                    "n": len(x),
                    "mean_hours": float(x["hours"].mean()),
                    "mae_E2": float(x["err_E2"].mean()),
                    "mae_hold": float(x["err_hold"].mean()),
                }
                for (f, s), x in hourly.groupby(["fix", "slot"])
            },
            "tests": {"P4_E2_vs_hold": dm_row(per_fix["d"].to_numpy(), "E2 vs hold")},
        }
        if len(daily):
            pm0 = hourly[(hourly["fix"] == "PM") & (hourly["slot"] == 0)].copy()
            pm0["d1"] = pm0["fix_date"]
            m = pm0.merge(daily[["d1", "err_P3"]], on="d1", how="inner").sort_values("d1")
            if len(m):
                out["hourly"]["tests"]["P3_E2_vs_P3"] = dm_row(
                    (m["err_P3"] - m["err_E2"]).to_numpy(), "E2 (PM after-close slot) vs P3"
                )
                out["hourly"]["p3_pairs"] = len(m)
    return out


def yahoo_hourly_bars() -> pd.Series:  # pragma: no cover - network
    """G = gold_usd x usd_inr per hourly bar, indexed by bar END (UTC), as ml.nextfix_intraday.value_at expects."""
    from scripts.analysis_range_intraday import load_hourly

    known, logp, _gvz_ts, _gvz, _meta = load_hourly()
    return pd.Series(np.exp(logp), index=pd.to_datetime(known, unit="s", utc=True))


def shard_main() -> dict[str, Any]:  # pragma: no cover - needs decrypted data
    from ml import nextfix as nf
    from ml.macro import load_macro_features

    full = nf.load_ibja_full()
    pairs = nf.build_pairs(
        full.dropna(subset=["pm"]).reset_index(drop=True), nf.global_series(load_macro_features())
    )
    if (
        pairs["g0_src"] > pairs["d0"]
    ).any():  # known-at: a decision-day value from a later row is a leak
        raise SystemExit("leak guard: a world value is dated after its decision day")
    daily = daily_arm(pairs)
    bars = yahoo_hourly_bars()
    hourly = hourly_arm(nf.fix_events(full), bars)
    res = evaluate(daily, hourly)
    res["data"] = {
        "ibja_days": len(full),
        "bars_first": None if bars.empty else str(bars.index[0]),
        "bars_source": "Yahoo hourly GC=F x USDINR=X (the intraday arm's loader); the repo's own "
        "macro_intraday.parquet is not in CI and only covers the weeks since the shadow started",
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
            "adr": "080",
            "script": "scripts/analysis_point_models.py",
        }
        Path(a.out).write_text(json.dumps(rep, indent=1), encoding="utf-8")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
