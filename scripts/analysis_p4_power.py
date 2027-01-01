"""How many forward days does P4's look (ADR 082) need? (GG, 2027-01-01.) Power only: nothing here scores a forward day.

Sample: afternoon (PM) rates published before DATA_CUTOFF, the day P4's forward test was registered. Per rate, as the
look scores them: d = |error of the live model| - |error of P4| in ln price, the mean over the rate's issue slots.
  after_us_close      live model = P3's stored forecast for that rate, re-run days included (the look: P3's fold)
  after_morning_rate  live model = the hourly model, half the world move since the morning rate
Simulation: days drawn in blocks (both windows of a day together), each window's mean set to its backtest mean (the
effect) or to zero (no edge); then the look's own test: the HLN-corrected Diebold-Mariano p per window and
Benjamini-Hochberg at 0.05 over the two.

Fixed before the first run:
- the effect is the mean of d over each window's whole sample; blocks of BLOCK days; PATHS paths; seed 42;
- the minimum is the smallest multiple of 5 from 20 at which P4 passes after the US close in at least 80% of paths,
  and never more than CAP days (GG). One number for both windows, because they are judged together on one day;
- also reported, never used to choose: other block lengths, half the effect, and how often a P4 with no edge passes.

CI only (analysis.yml option p4_power). Output: means, counts and shares; no price.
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
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DATA_CUTOFF = datetime(2026, 12, 14, tzinfo=UTC)  # as scripts/analysis_band_monitor.py
WINDOWS = ("after_us_close", "after_morning_rate")
GRID = tuple(range(20, 65, 5))
CAP, TARGET = 60, 0.80
BLOCK, PATHS, SEED = 4, 10_000, 42
Q = 0.05
HOURLY_BETA = 0.5


def p_values(d: np.ndarray) -> np.ndarray:
    """The look's test (look_adr082.dm_one_sided) for every row of ``d``; a test pins the two against each other."""
    from scipy import stats

    n = d.shape[1]
    lag = math.floor(4 * (n / 100) ** (2 / 9))
    c = d - d.mean(1, keepdims=True)
    v = (c * c).sum(1) / n
    for j in range(1, lag + 1):
        v = v + 2 * (1 - j / (lag + 1)) * (c[:, j:] * c[:, :-j]).sum(1) / n
    with np.errstate(divide="ignore", invalid="ignore"):
        stat = d.mean(1) / np.sqrt(v / n) * math.sqrt((n - 1) / n)
    p = stats.t.sf(stat, n - 1)
    return np.where(v > 0, p, np.nan)


def passes(p1: np.ndarray, p2: np.ndarray, q: float = Q) -> np.ndarray:
    """Benjamini-Hochberg over two p-values: rows of (window 1 passes, window 2 passes). NaN never passes."""
    a, b = np.nan_to_num(p1, nan=1.0), np.nan_to_num(p2, nan=1.0)
    both = np.maximum(a, b) <= q
    return np.stack([both | (a <= q / 2), both | (b <= q / 2)], 1)


def simulate(
    d: np.ndarray, means: tuple[float, float], n: int, block: int = BLOCK, paths: int = PATHS
) -> dict[str, float]:
    """``d``: one row per day, one column per window. Share of paths in which each window passes."""
    rng = np.random.default_rng(SEED)
    x = d - d.mean(0) + np.array(means)
    starts = rng.integers(0, len(x), (paths, math.ceil(n / block)))
    ix = ((starts[:, :, None] + np.arange(block)) % len(x)).reshape(paths, -1)[:, :n]
    won = passes(p_values(x[ix, 0]), p_values(x[ix, 1]))
    return {
        WINDOWS[0]: round(float(won[:, 0].mean()), 3),
        WINDOWS[1]: round(float(won[:, 1].mean()), 3),
        "either": round(float(won.any(1).mean()), 3),
    }


def choose(power: dict[int, float]) -> tuple[int, bool]:
    """(the minimum number of days, whether the 80% target is met within the cap)."""
    ok = [n for n in sorted(power) if n <= CAP and power[n] >= TARGET]
    return (ok[0], True) if ok else (CAP, False)


def day_differences(
    rows: list[dict[str, Any]], events: list, p3: dict[str, float]
) -> dict[str, dict[str, float]]:
    """Per window: target day -> mean of |live error| - |P4 error|, ln price. ``p3``: target day -> ln(forecast)."""
    times = [e[0].timestamp() for e in events]
    acc: dict[str, dict[str, list[float]]] = {w: {} for w in WINDOWS}
    for o in rows:
        if o["fix"] != "PM" or o["ft"] >= DATA_CUTOFF.timestamp():
            continue
        last = events[bisect.bisect_right(times, o["t"]) - 1]
        day, ln_last = str(o["d"])[:10], math.log(o["pl"])
        ln_y = math.log(o["pf"])
        err_p4 = abs(ln_y - ln_last - o["beta"] * o["wpre"])
        if last[1] == "pm" and o["slot"] == 0 and day in p3:
            acc[WINDOWS[0]].setdefault(day, []).append(abs(ln_y - p3[day]) - err_p4)
        elif last[1] == "am" and str(last[2])[:10] == day:
            live = abs(ln_y - ln_last - HOURLY_BETA * o["wpre"])
            acc[WINDOWS[1]].setdefault(day, []).append(live - err_p4)
    return {w: {k: float(np.mean(v)) for k, v in sorted(s.items())} for w, s in acc.items()}


def report(by: dict[str, dict[str, float]]) -> dict[str, Any]:
    full = {w: np.array(list(by[w].values())) for w in WINDOWS}
    means = (float(full[WINDOWS[0]].mean()), float(full[WINDOWS[1]].mean()))
    days = sorted(set(by[WINDOWS[0]]) & set(by[WINDOWS[1]]))
    d = np.array([[by[w][k] for w in WINDOWS] for k in days])
    half = (means[0] / 2, means[1] / 2)
    main_ = {n: simulate(d, means, n) for n in GRID}
    need, met = choose({n: r[WINDOWS[0]] for n, r in main_.items()})
    beyond = {n: simulate(d, means, n)[WINDOWS[0]] for n in (80, 100, 120, 150, 200)}
    return {
        "sample": {
            w: {
                "days": len(x),
                "first": min(by[w]),
                "last": max(by[w]),
                "effect_bp": round(float(x.mean()) * 1e4, 2),
                "sd_bp": round(float(x.std(ddof=1)) * 1e4, 1),
                "p_in_backtest": round(float(p_values(x[None, :])[0]), 4),
            }
            for w, x in full.items()
        },
        "days_with_both_windows": len(days),
        "correlation_between_windows": round(float(np.corrcoef(d.T)[0, 1]), 2),
        "power": main_,
        "chosen_days": need,
        "target_met_within_cap": met,
        "power_beyond_the_cap_after_us_close": beyond,
        "half_the_effect": {n: simulate(d, half, n) for n in (20, 30, 40, 60)},
        "no_edge_passes": {n: simulate(d, (0.0, 0.0), n) for n in (20, 30, 40, 60)},
        "no_edge_after_us_close_only": {
            n: simulate(d, (0.0, means[1]), n)[WINDOWS[0]] for n in (20, 30, 40, 60)
        },
        "other_block_lengths": {
            b: {n: simulate(d, means, n, b) for n in (20, 30, 40, 60)} for b in (1, 2, 8)
        },
        "settings": {
            "cutoff": DATA_CUTOFF.isoformat(),
            "block": BLOCK,
            "paths": PATHS,
            "seed": SEED,
            "target": TARGET,
            "cap": CAP,
        },
    }


def shard_main() -> dict[str, Any]:  # pragma: no cover - needs decrypted data and network
    from ml import nextfix as nf
    from scripts import analysis_anchored_p4_r4 as ap
    from scripts.analysis_range_intraday import load_hourly

    cut = DATA_CUTOFF.timestamp()
    events = [e for e in nf.fix_events(nf.load_ibja_full()) if e[0].timestamp() < cut]
    known, logp, gvz_ts, gvz, _meta = load_hourly()
    known, logp = known[known < cut], logp[: int((known < cut).sum())]
    slow, fast = ap.hourly_features(known, logp)
    rows = ap.score(ap.build_origins(events, known, logp, slow, fast, gvz_ts, gvz))
    p3 = {
        str(f["d1"])[:10]: math.log(float(f["pm0"])) + float(f["ret"])
        for f in nf.load_oos(nf.P3_OOS_PATH)
        if f.get("d1")
    }
    return report(day_differences(rows, events, p3))


def main() -> int:  # pragma: no cover - CLI
    ap = argparse.ArgumentParser()
    ap.add_argument("--list-shards", action="store_true")
    ap.add_argument("--shard")
    ap.add_argument("--aggregate")
    ap.add_argument("--out")
    a = ap.parse_args()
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
            "script": "scripts/analysis_p4_power.py",
        }
        Path(a.out).write_text(json.dumps(rep, indent=1) + "\n", encoding="utf-8")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
