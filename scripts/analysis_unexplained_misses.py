"""ADR 081 follow-up (GG brief 2026-12-14, item 3): the live misses that are neither world move nor premium.

The premium decomposition (scripts/analysis_premium_decomposition.py) splits y = W_pre + W_post + R and asks
whether |W_post| or |R| alone exceeds the band's half-width. A live fold's forecast error is, however,
e = y - ret = (W_pre - ret) + W_post + R: the P3 reaction error U = W_pre - ret (the slope under- or
over-reacting to the pre-decision world move) is not in that test. This script reports, for every live fold
that missed and was classed "neither", its U, W_post, R, the combinations, how close each component is to the
threshold, and how stale the inputs were at the decision time. Diagnosis only: nothing here feeds a forecast.

Needs the encrypted IBJA record, so it runs in CI (analysis.yml option `unexplained_misses`). Output has
relative numbers only (log returns, fractions of the half-width, hours): no price level leaves the runner.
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
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
PER_10K = 10_000.0


def classify(row: pd.Series) -> dict[str, bool]:
    """Which single components exceed the half-width (the ADR 081 decomposition's test)."""
    h = row["half"]
    return {"world_post": abs(row["w_post"]) > h, "premium": abs(row["r"]) > h}


def enrich(fc: pd.DataFrame, folds: list[dict[str, Any]], stale: dict[str, float]) -> pd.DataFrame:
    """Add the P3 reaction error U = W_pre - ret and the error e = y - ret to each live fold."""
    ret = {f["d0"]: float(f["ret"]) for f in folds}
    out = fc.copy()
    out["ret"] = out["d0"].map(ret)
    out["u"] = out["w_pre"] - out["ret"]
    out["e"] = out["y"] - out["ret"]
    out["abs_e_over_half"] = out["e"].abs() / out["half"]
    out["stale_h"] = out["d0"].map(stale)
    return out


def component_table(neither: pd.DataFrame) -> list[dict[str, Any]]:
    """One row per unexplained miss; every number is a log return, a ratio of the half-width or hours."""
    rows = []
    for _, r in neither.iterrows():
        h = float(r["half"])
        comps = {"U": float(r["u"]), "W_post": float(r["w_post"]), "R": float(r["r"])}
        # the single component that carries most of |e| (in the direction of the error)
        lead = max(comps, key=lambda k: comps[k] * math.copysign(1.0, float(r["e"])))
        rows.append(
            {
                "d0": r["d0"],
                "regime": r["regime"],
                "half_rs_per_10k": h * PER_10K,
                "e_over_half": float(r["abs_e_over_half"]),
                "U_over_half": comps["U"] / h,
                "W_post_over_half": comps["W_post"] / h,
                "R_over_half": comps["R"] / h,
                "lead_component": lead,
                "U_same_sign_as_e": bool(comps["U"] * float(r["e"]) > 0),
                "U_alone_exceeds_half": abs(comps["U"]) > h,
                "W_post_plus_R_exceeds_half": abs(comps["W_post"] + comps["R"]) > h,
                "U_plus_W_post_exceeds_half": abs(comps["U"] + comps["W_post"]) > h,
                "max_single_over_half": max(abs(v) for v in comps.values()) / h,
                "inputs_stale_h": None if pd.isna(r["stale_h"]) else float(r["stale_h"]),
                "ret": float(r["ret"]),
                "y": float(r["y"]),
                "w_pre": float(r["w_pre"]),
            }
        )
    return rows


def calibration_slope(y: np.ndarray, ret: np.ndarray) -> dict[str, float]:
    """OLS slope of the realised log move on P3's forecast through the origin, and with an intercept."""
    if len(y) < 5 or float(ret @ ret) <= 0:
        return {"n": len(y)}
    b0 = float(ret @ y / (ret @ ret))
    b1 = float(np.polyfit(ret, y, 1)[0])
    return {"n": len(y), "slope_through_origin": b0, "slope_with_intercept": b1}


def summarise(fc: pd.DataFrame) -> dict[str, Any]:
    miss = fc[~fc["hit"]]
    flags = miss.apply(classify, axis=1, result_type="expand")
    neither = miss[~(flags["world_post"] | flags["premium"])]
    expl = miss[(flags["world_post"] | flags["premium"])]
    nt = component_table(neither)
    out: dict[str, Any] = {
        "folds": len(fc),
        "misses": len(miss),
        "neither": len(neither),
        "calibration_slope_all": calibration_slope(
            fc["y"].to_numpy(float), fc["ret"].to_numpy(float)
        ),
        "calibration_slope_neither": calibration_slope(
            neither["y"].to_numpy(float), neither["ret"].to_numpy(float)
        ),
        "table": nt,
    }
    if nt:
        t = pd.DataFrame(nt)
        out["neither_summary"] = {
            "U_alone_exceeds_half": int(t["U_alone_exceeds_half"].sum()),
            "W_post_plus_R_exceeds_half": int(t["W_post_plus_R_exceeds_half"].sum()),
            "U_plus_W_post_exceeds_half": int(t["U_plus_W_post_exceeds_half"].sum()),
            "U_same_sign_as_e": int(t["U_same_sign_as_e"].sum()),
            "lead_component_counts": t["lead_component"].value_counts().to_dict(),
            "median_max_single_over_half": float(t["max_single_over_half"].median()),
            "median_e_over_half": float(t["e_over_half"].median()),
            "median_inputs_stale_h": None
            if t["inputs_stale_h"].isna().all()
            else float(t["inputs_stale_h"].median()),
        }
    if len(expl):
        out["explained_misses_mean_abs_U_over_half"] = float(
            (expl["u"].abs() / expl["half"]).mean()
        )
    out["all_folds_mean_abs_U_over_half"] = float((fc["u"].abs() / fc["half"]).mean())
    out["hit_folds_mean_abs_U_over_half"] = float(
        (fc[fc["hit"]]["u"].abs() / fc[fc["hit"]]["half"]).mean()
    )
    return out


def hours_to_fix_by_slot() -> dict[str, list[float]]:
    """Hours between each ADR 081 issue slot and its target fix (AM 06:30Z, PM 11:30Z): the schedule itself."""
    from scripts.analysis_range_intraday import ISSUES

    fix = {"AM": (6, 30), "PM": (11, 30)}
    res: dict[str, list[float]] = {}
    for kind, specs in ISSUES.items():
        fh, fm = fix[kind]
        res[kind] = [round(-off * 24 + fh - ih + (fm - im) / 60, 2) for off, ih, im in specs]
    return res


def shard_main() -> dict[str, Any]:  # pragma: no cover - needs decrypted data
    from ml import nextfix as nf
    from scripts.analysis_premium_decomposition import (
        _at,
        bar_volatility,
        fold_components,
        yahoo_hourly_bars,
    )
    from scripts.analysis_range_diagnosis import walk_forward_rows
    from scripts.analysis_range_intraday import BUCKETS

    full = nf.load_ibja_full()
    events = nf.fix_events(full)
    bars = yahoo_hourly_bars()
    vol_ts, vol = bar_volatility(bars)
    folds = nf.load_oos()
    band_rows = walk_forward_rows(folds)
    fc = fold_components(band_rows, folds, events, bars, vol_ts, vol)
    fc = fc[fc["regime"] != ""].reset_index(drop=True)
    stale: dict[str, float] = {}
    for d0 in fc["d0"]:
        d = pd.Timestamp(d0)
        t = datetime(d.year, d.month, d.day, 22, 15, tzinfo=UTC)
        v = _at(bars, t)
        if v is not None:
            stale[d0] = (t - v[1]).total_seconds() / 3600
    fc = enrich(fc, folds, stale)
    sched = hours_to_fix_by_slot()
    return {
        "live_folds": summarise(fc),
        "bucket_6_10": {
            "buckets": [list(b) for b in BUCKETS],
            "hours_to_fix_by_slot": sched,
            "slots_in_6_10_by_kind": {
                k: [h for h in v if 6.0 < h <= 10.0] for k, v in sched.items()
            },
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
            "adr": "081-followup",
            "script": "scripts/analysis_unexplained_misses.py",
        }
        Path(a.out).write_text(json.dumps(rep, indent=1), encoding="utf-8")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
