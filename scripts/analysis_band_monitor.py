"""ADR 082, Interpretation 3 (GG's A2c): thresholds and operating characteristics of ml.band_monitor.

Analysis-only (GitHub-hosted runner; IBJA data is decrypted there and never written out; the report holds
rates, ratios and counts only). It never opens the ADR 082 forward record: it rebuilds ADR 081's backtest
bands and uses only target fixes published BEFORE 2026-12-14, the shadow's registration.

Record: one value per target PM fix that has a live-model fold, for each band (E3c, R4c) and each of the
two kinds of day the live path can show: ``first`` (the after-close slot) and ``last`` (the last slot
before the fix). The replaced band is the fold's own band width around the same centre, as in
ml/adr082_live.py.

Procedure, fixed before the first run. 180 live days a path, 10,000 paths, seed 42, a look every day from
day 10, allowance 2.5% per check:

  1. Score check. The daily difference is centred to a true mean of zero (the band exactly as good as the
     one it replaced). variance_inflation = the smallest value on a 0.25 grid from 1.0 whose boundary
     demotion rate is within the allowance on EVERY calibration resampler of EVERY record (circular blocks
     of 10, 20, 40, 60; stationary bootstrap of mean 20).
  2. Coverage check. Threshold = the smallest on the grid whose rate at a true coverage of exactly 0.80 is
     within the allowance for independent hits and hits clustered at 0.20 and 0.30 (ADR 075's set).
  3. Confirmation on FRESH seeds and block lengths: rate within the allowance, Wilson upper bound within
     the allowance + 1 point. A failure is reported and exits 1; nothing is then re-tuned silently.
  4. Reported at the frozen numbers, block bootstrap of whole days: wrongful demotion of a band as good as
     its backtest, and of one whose width is rescaled to cover exactly 80%; detection when the width is
     rescaled so that true coverage is 70%, 60% or 50%, or is 1.5x or 2x too wide. Each for the monitor,
     for ADR 082's 30-day check alone, and for both together.

Contract of analysis.yml: --list-shards | --shard KEY --out DIR | --aggregate DIR --out FILE.
"""

from __future__ import annotations

import sys

# analysis.yml's `plan` job runs this with bare Python (no numpy/pandas) to list shards.
if "--list-shards" in sys.argv:
    print('["main"]')
    raise SystemExit(0)

import argparse
import json
import math
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ml import band_monitor as bm
from ml import live_monitor as lm
from ml import promotion as pr
from scripts import simulate_live_monitor as slm
from scripts.simulate_sequential_promotion import first_true, stationary_indices, wilson

DATA_CUTOFF = datetime(2026, 12, 14, 0, 0, tzinfo=UTC)
K_PM = 0.9359342026364773  # R4c's registered constant for PM targets (ADR 082)
SEED = 42
PATHS = 10_000
HORIZON = 180
K_GRID = tuple(float(x) for x in np.round(np.arange(1.0, 20.01, 0.25), 2))
THRESHOLDS = (20.0, 30.0, 40.0, 50.0, 60.0, 80.0, 100.0, 150.0, 200.0, 300.0, 400.0, 600.0, 1000.0)
DAYS = (10, 15, 20, 30, 45, 60, 90, 180)
# ml.adr082_live's 30-day check (a test pins the copies)
WINDOW, COV_LO, COV_HI, WIDTH_RATIO = 30, 0.60, 0.95, 1.25

Record = dict[str, np.ndarray]  # err, half, rep: one value per day


def scores(err: np.ndarray, half: np.ndarray) -> np.ndarray:
    return 2.0 * half + (2.0 / bm.BAND_LIVE_RULE["score_alpha"]) * np.maximum(
        np.abs(err) - half, 0.0
    )


def diff(r: Record) -> np.ndarray:
    return scores(r["err"], r["half"]) - scores(r["err"], r["rep"])


def records(rows: list[dict[str, Any]], live: dict[str, dict[str, float]]) -> dict[str, Record]:
    """Per band and day kind, one row per target PM fix before the cut-off with a live-model fold."""
    days: dict[float, list[dict[str, Any]]] = {}
    for o in rows:
        if o["fix"] != "PM" or o["pm0_date"] is None or o["ft"] >= DATA_CUTOFF.timestamp():
            continue
        fold = live.get(str(o["pm0_date"])[:10])
        if fold is None:
            continue
        rep = 0.5 * math.log(
            (1.0 + fold["pred"] + fold["half"]) / max(1.0 + fold["pred"] - fold["half"], 1e-9)
        )
        days.setdefault(o["ft"], []).append({**o, "rep": rep})
    out: dict[str, Record] = {}
    for kind, pick in (("first", 0), ("last", -1)):
        sel = [sorted(days[ft], key=lambda o: o["t"])[pick] for ft in sorted(days)]
        for band, key, k in (("E3c", "wE", 1.0), ("R4c", "wR", K_PM)):
            out[f"{band}_{kind}"] = {
                "err": np.array([o["e"] for o in sel], float),
                "half": np.array([k * o[key] for o in sel], float),
                "rep": np.array([o["rep"] for o in sel], float),
            }
    return out


# -- the checks on a batch of paths ---------------------------------------------------------------


def first_score(d: np.ndarray, k: float) -> np.ndarray:
    rule = {**lm.cs_rule(bm.BAND_LIVE_RULE), "variance_inflation": float(k)}
    return first_true(np.nan_to_num(pr.cs_lower_bounds(d, rule), nan=-1.0) > 0)


def first_coverage(hits: np.ndarray, threshold: float) -> np.ndarray:
    return slm.first_cross(slm.coverage_log_e(hits, bm.BAND_LIVE_RULE), threshold)


def first_window(hits: np.ndarray, half: np.ndarray, rep: np.ndarray) -> np.ndarray:
    """ADR 082's 30-day check, looked at every day from day 30."""

    def roll(x: np.ndarray) -> np.ndarray:
        c = np.concatenate([np.zeros((len(x), 1)), np.cumsum(x, axis=1)], axis=1)
        return c[:, WINDOW:] - c[:, :-WINDOW]

    cov = roll(hits.astype(float)) / WINDOW
    ratio = roll(half) / roll(rep)
    f = first_true((cov < COV_LO - 1e-9) | (cov > COV_HI + 1e-9) | (ratio > WIDTH_RATIO + 1e-12))
    return np.where(f >= 0, f + WINDOW - 1, -1)


def either(*firsts: np.ndarray) -> np.ndarray:
    m = np.min(np.stack([np.where(f < 0, HORIZON + 1, f) for f in firsts]), axis=0)
    return np.where(m > HORIZON, -1, m)


def summary(first: np.ndarray) -> dict[str, Any]:
    hit = first >= 0
    lo, hi = wilson(int(hit.sum()), len(first))
    return {
        "rate_180d": round(float(hit.mean()), 4),
        "ci95": [round(lo, 4), round(hi, 4)],
        "by_live_day": {str(d): round(float((hit & (first < d)).mean()), 4) for d in DAYS},
        "median_day_when_demoted": int(np.median(first[hit]) + 1) if hit.any() else None,
    }


def scale_for_coverage(r: Record, target: float) -> float:
    """Width multiplier at which this share of the record's own days would have been inside."""
    return float(np.quantile(np.abs(r["err"]) / r["half"], target))


def simulate(recs: dict[str, Record]) -> dict[str, Any]:
    rule = bm.BAND_LIVE_RULE
    allow = float(rule["false_demotion_allowance_per_check"])
    res: dict[str, Any] = {
        "rule_sha256": bm.rule_sha256(),
        "frozen": {"k": rule["variance_inflation"], "threshold": rule["coverage_threshold"]},
        "paths": PATHS,
        "live_days": HORIZON,
        "seed": SEED,
        "allowance_per_check": allow,
        "records": {},
    }
    centred: dict[str, np.ndarray] = {}
    for name, r in recs.items():
        d = diff(r)
        centred[name] = d - d.mean()
        inside = np.abs(r["err"]) <= r["half"]
        res["records"][name] = {
            "days": len(d),
            "coverage": round(float(inside.mean()), 3),
            "hit_autocorr": round(slm.acf1(inside.astype(float)), 3),
            "width_over_replaced": round(float(r["half"].sum() / r["rep"].sum()), 3),
            "score_over_replaced": round(
                float(scores(r["err"], r["half"]).mean() / scores(r["err"], r["rep"]).mean()), 3
            ),
            "score_diff_autocorr": round(slm.acf1(d), 3),
        }

    def idx(kind: str, seed: int, t_len: int, b: int) -> np.ndarray:
        rng = np.random.default_rng(seed)
        if kind == "block":
            return slm.block_indices(rng, PATHS, HORIZON, t_len, b)
        return stationary_indices(rng, PATHS, HORIZON, t_len, b)

    def boundary(sets: list[tuple[str, int, int]], k: float) -> dict[str, float]:
        return {
            f"{n}_{kind}{b}_seed{s}": float(
                (first_score(dc[idx(kind, s, len(dc), b)], k) >= 0).mean()
            )
            for n, dc in centred.items()
            for kind, b, s in sets
        }

    # 1. score check
    cal_sets = [("block", b, SEED) for b in (10, 20, 40, 60)] + [("stationary", 20, SEED)]
    k_chosen, table = None, {}
    for k in K_GRID:
        rates = boundary(cal_sets, k)
        table[f"{k:.2f}"] = round(max(rates.values()), 4)
        if max(rates.values()) <= allow:
            k_chosen = k
            break
    res["score_calibration"] = {"k_chosen": k_chosen, "worst_boundary_rate_by_k": table}

    # 2. coverage check
    p0 = float(rule["coverage_nominal"])

    def cov_rates(sets: list[tuple[float, int]], thr: tuple[float, ...]) -> dict[str, list[float]]:
        out = {}
        for rho, seed in sets:
            log_e = slm.coverage_log_e(slm.markov_hits(p0, rho, np.random.default_rng(seed)), rule)
            out[f"rho{rho:.2f}_seed{seed}"] = [
                round(float((slm.first_cross(log_e, t) >= 0).mean()), 4) for t in thr
            ]
        return out

    cov_cal = cov_rates([(0.0, 8), (0.20, SEED), (0.30, 7)], THRESHOLDS)
    worst = [max(v[i] for v in cov_cal.values()) for i in range(len(THRESHOLDS))]
    thr_chosen = next((t for t, w in zip(THRESHOLDS, worst, strict=True) if w <= allow), None)
    res["coverage_calibration"] = {
        "threshold_chosen": thr_chosen,
        "worst_rate_by_threshold": {f"{t:g}": w for t, w in zip(THRESHOLDS, worst, strict=True)},
    }
    if k_chosen is None or thr_chosen is None:
        res["ok"] = False
        return res
    res["constants_match"] = bool(
        abs(k_chosen - rule["variance_inflation"]) < 1e-9
        and abs(thr_chosen - rule["coverage_threshold"]) < 1e-9
    )

    # 3. fresh confirmation, at the calibrated numbers
    fresh = {
        **boundary([("block", 15, 11), ("block", 50, 12), ("stationary", 30, 13)], k_chosen),
        **{n: v[0] for n, v in cov_rates([(0.0, 13), (0.25, 11)], (thr_chosen,)).items()},
    }
    res["fresh_confirmation"] = {
        n: {
            "rate": round(r, 4),
            "pass": bool(r <= allow and wilson(round(r * PATHS), PATHS)[1] <= allow + 0.01),
        }
        for n, r in fresh.items()
    }

    # 4. operating characteristics
    oc: dict[str, Any] = {}
    for name, r in recs.items():
        ix = idx("block", SEED, len(r["err"]), 10)
        exact = scale_for_coverage(r, p0)
        cases = {
            "as_in_the_backtest": 1.0,
            "rescaled_to_cover_80pct": exact,
            **{
                f"truly_covers_{int(c * 100)}pct": scale_for_coverage(r, c) for c in (0.7, 0.6, 0.5)
            },
            "1.5x_too_wide": 1.5 * exact,
            "2x_too_wide": 2.0 * exact,
        }
        oc[name] = {}
        for case, mult in cases.items():
            half = mult * r["half"]
            hits = np.abs(r["err"]) <= half + 1e-15
            d = diff({"err": r["err"], "half": half, "rep": r["rep"]})
            f_cov = first_coverage(hits[ix], thr_chosen)
            f_score = first_score(d[ix], k_chosen)
            f_30 = first_window(hits[ix], half[ix], r["rep"][ix])
            oc[name][case] = {
                "width_multiplier": round(mult, 3),
                "coverage_check": summary(f_cov)["rate_180d"],
                "score_check": summary(f_score)["rate_180d"],
                "monitor": summary(either(f_cov, f_score)),
                "30_day_check_alone": summary(f_30),
                "monitor_and_30_day_check": summary(either(f_cov, f_score, f_30)),
            }
    res["operating_characteristics"] = oc
    res["ok"] = all(v["pass"] for v in res["fresh_confirmation"].values())
    return res


def shard_main() -> dict[str, Any]:  # pragma: no cover - needs decrypted data and network
    from ml import nextfix as nf
    from scripts import analysis_anchored_p4_r4 as ap
    from scripts.analysis_range_intraday import load_hourly

    events = nf.fix_events(nf.load_ibja_full())
    known, logp, gvz_ts, gvz, meta = load_hourly()
    slow, fast = ap.hourly_features(known, logp)
    rows = ap.score(ap.build_origins(events, known, logp, slow, fast, gvz_ts, gvz))
    recs = records(rows, ap.live_bands(nf.load_oos()))
    return {**simulate(recs), "cutoff": DATA_CUTOFF.isoformat(), "data": meta}


def main() -> int:  # pragma: no cover - CLI
    a_ = argparse.ArgumentParser()
    a_.add_argument("--list-shards", action="store_true")
    a_.add_argument("--shard")
    a_.add_argument("--aggregate")
    a_.add_argument("--out")
    a = a_.parse_args()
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
            "adr": "082, Interpretation 3",
            "script": "scripts/analysis_band_monitor.py",
        }
        Path(a.out).write_text(json.dumps(rep, indent=1), encoding="utf-8")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
