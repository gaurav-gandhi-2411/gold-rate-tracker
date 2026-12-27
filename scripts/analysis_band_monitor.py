"""ADR 082, Interpretation 3 (GG's A2c): thresholds and operating characteristics of ml.band_monitor.

Analysis-only (GitHub-hosted runner; IBJA data is decrypted there and never written out; the report holds
rates, ratios and counts only). It never opens the ADR 082 forward record: it rebuilds ADR 081's backtest
bands and uses only target fixes published BEFORE 2026-12-14, the shadow's registration.

Record: one value per target PM fix that has a live-model fold, for each band (E3c, R4c) and each of the
two kinds of day the live path can show: ``first`` (the after-close slot) and ``last`` (the last slot
before the fix). The replaced band is the fold's own band width around the same centre, as in
ml/adr082_live.py.

Procedure. 180 live days a path, 10,000 paths, seed 42, a look every day from day 10:

  1. Coverage threshold = the smallest on the grid whose demotion rate at a true coverage of exactly 0.80
     is within the allowance for independent hits and hits clustered at 0.20 and 0.30 (ADR 075's set).
  2. Confirmation on FRESH seeds and clustering: rate within the allowance, Wilson upper bound within the
     allowance + 1 point. ``ok`` is False when it fails or when the frozen threshold differs.
  3. Reported at the frozen numbers, block bootstrap of whole days: wrongful demotion of a band as good as
     its backtest, and of one whose width is rescaled to cover exactly 80%; detection when the width is
     rescaled so that true coverage is 70%, 60% or 50%, or so that it is 1.2x or 1.5x as wide as the
     replaced band. Each for the monitor, for ADR 082's 30-day check alone, and for both together.

AMENDED before freezing (run 51975178860, kept in reports/adr082_band_monitor/; no live or shadow day was
used). The first version, committed as b6c98a55 before it ran, also had ADR 075's confidence sequence on
the interval-score difference against the replaced band, and a 2.5% allowance per check. That check could
not be calibrated: with its variance inflated 20 times it still demoted a band exactly as good as the
replaced one in 3.6% of paths, because the difference is tiny on most days and large on a few. It was
dropped, the width limit took its place, and the coverage check got ADR 075's own 5%.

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
from scripts import simulate_live_monitor as slm
from scripts.simulate_sequential_promotion import first_true, wilson

DATA_CUTOFF = datetime(2026, 12, 14, 0, 0, tzinfo=UTC)
K_PM = 0.9359342026364773  # R4c's registered constant for PM targets (ADR 082)
SEED = 42
PATHS = 10_000
HORIZON = 180
THRESHOLDS = (20.0, 30.0, 40.0, 50.0, 60.0, 80.0, 100.0, 150.0, 200.0, 300.0, 400.0, 600.0, 1000.0)
DAYS = (10, 15, 20, 30, 45, 60, 90, 180)
# ml.adr082_live's 30-day check (a test pins the copies)
WINDOW, COV_LO, COV_HI, WIDTH_RATIO = 30, 0.60, 0.95, 1.25

Record = dict[str, np.ndarray]  # err, half, rep: one value per day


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


def first_width(half: np.ndarray, rep: np.ndarray) -> np.ndarray:
    """The monitor's width check: mean width over all live days, looked at from the first look."""
    ratio = np.cumsum(half, axis=1) / np.cumsum(rep, axis=1)
    ratio[:, : bm.BAND_LIVE_RULE["first_look_days"] - 1] = 0.0
    return first_true(ratio > bm.BAND_LIVE_RULE["width_ratio_max"])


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
    allow = float(rule["coverage_false_demotion_allowance"])
    frozen = float(rule["coverage_threshold"])
    p0 = float(rule["coverage_nominal"])
    res: dict[str, Any] = {
        "rule_sha256": bm.rule_sha256(),
        "frozen_threshold": frozen,
        "paths": PATHS,
        "live_days": HORIZON,
        "seed": SEED,
        "allowance": allow,
        "records": {},
    }
    for name, r in recs.items():
        inside = np.abs(r["err"]) <= r["half"]
        res["records"][name] = {
            "days": len(inside),
            "coverage": round(float(inside.mean()), 3),
            "hit_autocorr": round(slm.acf1(inside.astype(float)), 3),
            "width_over_replaced": round(float(r["half"].sum() / r["rep"].sum()), 3),
        }

    # 1. threshold
    def rates(sets: list[tuple[float, int]], thr: tuple[float, ...]) -> dict[str, list[float]]:
        out = {}
        for rho, seed in sets:
            log_e = slm.coverage_log_e(slm.markov_hits(p0, rho, np.random.default_rng(seed)), rule)
            out[f"rho{rho:.2f}_seed{seed}"] = [
                round(float((slm.first_cross(log_e, t) >= 0).mean()), 4) for t in thr
            ]
        return out

    cal = rates([(0.0, 8), (0.20, SEED), (0.30, 7)], THRESHOLDS)
    worst = [max(v[i] for v in cal.values()) for i in range(len(THRESHOLDS))]
    chosen = next((t for t, w in zip(THRESHOLDS, worst, strict=True) if w <= allow), None)
    res["calibration"] = {
        "threshold_chosen": chosen,
        "worst_rate_by_threshold": {f"{t:g}": w for t, w in zip(THRESHOLDS, worst, strict=True)},
        "rate_by_set_at_frozen": {
            n: v[0] for n, v in rates([(0.0, 8), (0.20, SEED), (0.30, 7)], (frozen,)).items()
        },
    }

    # 2. fresh confirmation at the frozen threshold
    res["fresh_confirmation"] = {
        n: {
            "rate": v[0],
            "pass": bool(v[0] <= allow and wilson(round(v[0] * PATHS), PATHS)[1] <= allow + 0.01),
        }
        for n, v in rates([(0.0, 13), (0.25, 11)], (frozen,)).items()
    }

    # 3. operating characteristics
    oc: dict[str, Any] = {}
    for name, r in recs.items():
        ix = slm.block_indices(np.random.default_rng(SEED), PATHS, HORIZON, len(r["err"]), 10)
        natural = float(r["half"].sum() / r["rep"].sum())
        cases = {
            "as_in_the_backtest": 1.0,
            "rescaled_to_cover_80pct": scale_for_coverage(r, p0),
            **{
                f"truly_covers_{int(c * 100)}pct": scale_for_coverage(r, c) for c in (0.7, 0.6, 0.5)
            },
            "1.2x_the_replaced_width": 1.2 / natural,
            "1.5x_the_replaced_width": 1.5 / natural,
        }
        oc[name] = {}
        for case, mult in cases.items():
            half = mult * r["half"]
            hits = np.abs(r["err"]) <= half + 1e-15
            f_cov = first_coverage(hits[ix], frozen)
            f_width = first_width(half[ix], r["rep"][ix])
            f_30 = first_window(hits[ix], half[ix], r["rep"][ix])
            oc[name][case] = {
                "width_multiplier": round(mult, 3),
                "coverage_check": summary(f_cov)["rate_180d"],
                "width_check": summary(f_width)["rate_180d"],
                "monitor": summary(either(f_cov, f_width)),
                "30_day_check_alone": summary(f_30),
                "monitor_and_30_day_check": summary(either(f_cov, f_width, f_30)),
            }
    res["operating_characteristics"] = oc
    res["ok"] = bool(
        chosen == frozen and all(v["pass"] for v in res["fresh_confirmation"].values())
    )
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
