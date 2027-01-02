"""P4's three looks (ADR 082 Interpretation 6): false passes and power. Simulation only: nothing here scores a forward day.

Sample: afternoon (PM) rates published before DATA_CUTOFF, the day P4's forward test was registered. Per rate, as the
look scores them: d = |error of the live model| - |error of P4| in ln price, the mean over the rate's issue slots.
  after_us_close      live model = P3's stored forecast for that rate, re-run days included (the look: P3's fold)
  after_morning_rate  live model = the hourly model, half the world move since the morning rate
Simulation: 150 days drawn in blocks (both windows of a day together), each window's mean set to its backtest mean
(the effect), to zero (no edge) or far above zero (huge); then the looks as registered: the HLN-corrected
Diebold-Mariano p per window on the first 60, 100 and 150 days, against the boundaries in scripts/look_adr082.py.

Fixed before the first run of this design:
- the effect is the mean of d over each window's whole sample; blocks of BLOCK days; PATHS paths; seed 42;
- MAY IT MERGE: no edge in either window, and any pass over the three looks in at most 5% of paths; a huge edge in one
  window, and a pass of the other, which has none, in at most 5%. For every block length, and also when the morning
  window has EXTRA more days at each look (it has had more so far). One case above 5%: nothing merges (GG);
- also reported, never used to decide: power at the effect and at half of it, per look, and one look at 150 days.

Stress cases, added on 2027-01-01 after the independent check and fixed before their first run. The resampled days carry
the backtest's own skew; the check found that the test passes too often on plain normal days. So the same looks are also
run with no edge on: the real days with random signs; normal days, the two windows independent or correlated as in the
sample; normal days where a day depends on the one before, as strongly as measured and at the upper end of its 95%
interval (never below zero). Each case is run with the boundaries of the look and with CALIBRATED: the same spending
function, but solved for the law the test statistic really has on 60, 100 and 150 independent normal days.
- SUPPORTED means every case of ``may_merge`` AND every stress case is at most NOMINAL plus two simulation errors (STRESS_TOL).

One window, GG's decision of 2027-01-02, fixed before its first run: P4 is tested after the US close only, so the family
is one window and Benjamini-Hochberg has one level, NOMINAL. SINGLE is the strict set for that family: the same spending
function and the same dependence (0.302). It is the second column of STRICT, which was solved for one series at NOMINAL.
- cases, no edge: the window's own days in blocks of each length; its days with random signs; normal days; normal days
  that depend on the day before, as measured and at the upper end. PATHS paths each, seed 42.
- ADOPT means every case is at most NOMINAL, with no tolerance. One case above it: the two-window STRICT set, unchanged.
- SINGLE was solved to spend all of NOMINAL at dependence 0.302, so that case lands close to the limit by design. The
  same case with PRECISE paths is reported next to it. It does not decide.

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

from scripts.look_adr082 import P4_BOUNDS, P4_LOOKS

DATA_CUTOFF = datetime(2026, 12, 14, tzinfo=UTC)  # as scripts/analysis_band_monitor.py
WINDOWS = ("after_us_close", "after_morning_rate")
BLOCK, PATHS, SEED = 4, 40_000, 42
BLOCKS = (1, 2, 4, 8)
EXTRA = 10
NOMINAL = 0.05
HUGE = 0.05  # ln price: passes at the first look
HOURLY_BETA = 0.5
CALIBRATED = {60: (0.0001, 0.00082), 100: (0.00364, 0.01143), 150: (0.01921, 0.03955)}
# As CALIBRATED, but solved for normal days that depend on the day before by 0.302: the upper end of the 95% interval
# measured after the US close in run 53181666109. Added after that run; the cases and the rule did not change.
STRICT = {60: (0.00001, 0.00022), 100: (0.00174, 0.00673), 150: (0.01256, 0.02901)}
SINGLE = {n: b[1] for n, b in STRICT.items()}
PRECISE = 1_000_000
STRESS_PATHS = 100_000
STRESS_TOL = 0.0014  # 2 * sqrt(0.05 * 0.95 / STRESS_PATHS)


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


def sequential(
    p1: list[np.ndarray], p2: list[np.ndarray], bounds: list[tuple[float, float]]
) -> np.ndarray:
    """Per path and window, the look (1, 2, ...) at which it passes, or 0. look_adr082.p4_passes for whole arrays:
    both windows at one look under the second boundary, or a window alone under the first. NaN never passes."""
    at = np.zeros((len(p1[0]), 2), int)
    for k, (alone, both) in enumerate(bounds, start=1):
        p = np.nan_to_num(np.stack([p1[k - 1], p2[k - 1]], 1), nan=1.0)
        together = (at == 0).all(1) & (p.max(1) <= both)
        win = (at == 0) & ((p <= alone) | together[:, None])
        at[win] = k
    return at


def simulate(
    d: np.ndarray,
    means: tuple[float, float],
    block: int = BLOCK,
    paths: int = PATHS,
    extra: int = 0,
    looks: tuple[int, ...] = P4_LOOKS,
    bounds: list[tuple[float, float]] | None = None,
) -> dict[str, Any]:
    """``d``: one row per day, one column per window. The share of paths that has passed by each look."""
    rng = np.random.default_rng(SEED)
    x = d - d.mean(0) + np.array(means)
    n = looks[-1] + extra
    at = []
    for size in [5000] * (paths // 5000) + ([paths % 5000] if paths % 5000 else []):
        starts = rng.integers(0, len(x), (size, math.ceil(n / block)))
        ix = ((starts[:, :, None] + np.arange(block)) % len(x)).reshape(size, -1)[:, :n]
        p1 = [p_values(x[ix[:, :m], 0]) for m in looks]
        p2 = [p_values(x[ix[:, : m + extra], 1]) for m in looks]
        at.append(sequential(p1, p2, bounds or [P4_BOUNDS[m] for m in looks]))
    won = np.concatenate(at)
    some = np.where((won > 0).any(1), np.where(won == 0, len(looks) + 1, won).min(1), 0)
    share = {WINDOWS[0]: won[:, 0], WINDOWS[1]: won[:, 1], "either": some}
    return {
        k: {str(m): round(float(((v > 0) & (v <= i)).mean()), 4) for i, m in enumerate(looks, 1)}
        for k, v in share.items()
    }


def shape(x: np.ndarray) -> dict[str, Any]:
    """Skew and day-to-day dependence of one window's differences. No price."""
    c = (x - x.mean()) / x.std()
    acf = [float((c[j:] * c[:-j]).sum() / len(c)) for j in range(1, 6)]
    return {
        "skew": round(float((c**3).mean()), 2),
        "excess_kurtosis": round(float((c**4).mean() - 3), 2),
        "autocorrelation_days_1_to_5": [round(a, 3) for a in acf],
        "autocorrelation_95_margin": round(1.96 / math.sqrt(len(c)), 3),
    }


def stress(d: np.ndarray, rho: dict[str, tuple[float, float]], bounds: dict) -> dict[str, float]:
    """No edge in either window: the share of paths in which any window passes, per case. ``rho``: name -> the
    day-to-day dependence of each window."""
    n, r = P4_LOOKS[-1], float(np.corrcoef(d.T)[0, 1])
    x = d - d.mean(0)

    def signs(rng: np.random.Generator, size: int) -> np.ndarray:
        return x[rng.integers(0, len(x), (size, n))] * rng.choice([-1.0, 1.0], (size, n, 1))

    def normal(corr: float, phi: tuple[float, float]) -> Any:
        def draw(rng: np.random.Generator, size: int) -> np.ndarray:
            z = rng.standard_normal((size, n + 50, 2))
            z[:, :, 1] = corr * z[:, :, 0] + math.sqrt(1 - corr**2) * z[:, :, 1]
            for t in range(1, n + 50):
                z[:, t] += np.array(phi) * z[:, t - 1]
            return z[:, 50:]

        return draw

    cases = {"real days, random signs": signs, "normal days": normal(r, (0.0, 0.0))}
    cases["normal days, windows independent"] = normal(0.0, (0.0, 0.0))
    cases |= {f"normal days, dependence {k}": normal(r, v) for k, v in rho.items()}
    out = {}
    for name, draw in cases.items():
        rng, hit = np.random.default_rng(SEED), 0
        for _ in range(STRESS_PATHS // 5000):
            y = draw(rng, 5000)
            p1, p2 = ([p_values(y[:, :m, i]) for m in P4_LOOKS] for i in (0, 1))
            hit += int((sequential(p1, p2, [bounds[m] for m in P4_LOOKS]) > 0).any(1).sum())
        out[name] = round(hit / (STRESS_PATHS // 5000 * 5000), 4)
    return out


def compare(
    d: np.ndarray, full: dict[str, np.ndarray], means: tuple[float, float]
) -> dict[str, Any]:
    """The look's boundaries against the calibrated ones: stress cases, the registered cases and power."""
    shapes = {w: shape(x) for w, x in full.items()}
    first = [s["autocorrelation_days_1_to_5"][0] for s in shapes.values()]
    top = [a + s["autocorrelation_95_margin"] for a, s in zip(first, shapes.values(), strict=True)]
    rho = {
        "as measured": (max(0.0, first[0]), max(0.0, first[1])),
        "at its upper end": (max(0.0, top[0]), max(0.0, top[1])),
    }
    out: dict[str, Any] = {"shape": shapes, "dependence_used": rho}
    for name, b in (("look", P4_BOUNDS), ("calibrated", CALIBRATED), ("strict", STRICT)):
        bounds = [b[m] for m in P4_LOOKS]
        s = stress(d, rho, b)
        reg = {
            f"blocks of {k}": simulate(d, (0.0, 0.0), k, bounds=bounds)["either"][str(P4_LOOKS[-1])]
            for k in BLOCKS
        }
        out[name] = {
            "boundaries": {str(m): list(b[m]) for m in P4_LOOKS},
            "stress_false_passes": s,
            "resampled_false_passes": reg,
            "supported": max(s.values()) <= NOMINAL + STRESS_TOL and may_merge(reg),
            "power_by_look": simulate(d, means, bounds=bounds),
            "power_by_look_half_the_effect": simulate(
                d, (means[0] / 2, means[1] / 2), bounds=bounds
            ),
        }
    return out


def first_pass(p: list[np.ndarray], bounds: dict[int, float]) -> np.ndarray:
    """One window: per path the look (1, 2, 3) at which it first passes, or 0."""
    hit = np.stack(
        [np.nan_to_num(q, nan=1.0) <= bounds[m] for q, m in zip(p, P4_LOOKS, strict=True)], 1
    )
    return np.where(hit.any(1), hit.argmax(1) + 1, 0)


def single_window(x: np.ndarray) -> dict[str, Any]:
    """The one-window design on ``x``, the daily differences after the US close: false passes per case, and power."""
    n, c, s = P4_LOOKS[-1], x - x.mean(), shape(x)
    first = s["autocorrelation_days_1_to_5"][0]
    measured = max(0.0, first)
    top = max(0.0, first + s["autocorrelation_95_margin"])

    def blocks(k: int, mean: float = 0.0) -> Any:
        def draw(rng: np.random.Generator, size: int) -> np.ndarray:
            start = rng.integers(0, len(c), (size, math.ceil(n / k), 1))
            return mean + c[((start + np.arange(k)) % len(c)).reshape(size, -1)[:, :n]]

        return draw

    def signs(rng: np.random.Generator, size: int) -> np.ndarray:
        return c[rng.integers(0, len(c), (size, n))] * rng.choice([-1.0, 1.0], (size, n))

    def normal(phi: float) -> Any:
        def draw(rng: np.random.Generator, size: int) -> np.ndarray:
            z = rng.standard_normal((size, n + 50))
            for t in range(1, n + 50):
                z[:, t] += phi * z[:, t - 1]
            return z[:, 50:]

        return draw

    def passed(draw: Any, paths: int = PATHS) -> dict[str, float]:
        rng, at = np.random.default_rng(SEED), []
        for _ in range(paths // 5000):
            y = draw(rng, 5000)
            at.append(first_pass([p_values(y[:, :m]) for m in P4_LOOKS], SINGLE))
        won = np.concatenate(at)
        return {
            str(m): round(float(((won > 0) & (won <= i)).mean()), 5)
            for i, m in enumerate(P4_LOOKS, 1)
        }

    cases = {f"resampled, blocks of {k}": blocks(k) for k in BLOCKS} | {
        "real days, random signs": signs,
        "normal days": normal(0.0),
        "normal days, dependence as measured": normal(measured),
        "normal days, dependence at its upper end": normal(top),
    }
    by_look = {k: passed(v) for k, v in cases.items()}
    false = {k: v[str(n)] for k, v in by_look.items()}
    return {
        "boundaries": {str(m): SINGLE[m] for m in P4_LOOKS},
        "days": len(x),
        "dependence_used": {"as measured": measured, "at its upper end": round(top, 3)},
        "false_passes_by_look": by_look,
        "highest_false_pass_rate": max(false.values()),
        "adopt": may_merge(false),
        "upper_end_with_more_paths": {"paths": PRECISE, **passed(normal(top), PRECISE)},
        "power_by_look": {f"blocks of {k}": passed(blocks(k, float(x.mean()))) for k in BLOCKS},
        "power_by_look_half_the_effect": {
            f"blocks of {k}": passed(blocks(k, float(x.mean()) / 2)) for k in BLOCKS
        },
    }


def may_merge(false_passes: dict[str, float]) -> bool:
    return bool(false_passes) and all(v <= NOMINAL for v in false_passes.values())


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
    last = str(P4_LOOKS[-1])
    false: dict[str, float] = {}
    none = {}
    for b in BLOCKS:
        for extra in (0, EXTRA):
            tag = f"blocks of {b}, {extra} more morning days"
            none[tag] = simulate(d, (0.0, 0.0), b, extra=extra)
            false[f"no edge anywhere, {tag}"] = none[tag]["either"][last]
            for i, w in enumerate(WINDOWS):
                big = (0.0, HUGE) if i == 0 else (HUGE, 0.0)
                false[f"no edge {w}, huge in the other, {tag}"] = simulate(d, big, b, extra=extra)[
                    w
                ][last]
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
        "false_passes_by_the_last_look": false,
        "highest_false_pass_rate": max(false.values()),
        "may_merge": may_merge(false),
        "stress": compare(d, full, means),
        "single_window": single_window(full[WINDOWS[0]]),
        "no_edge_by_look": none,
        "power_by_look": {f"blocks of {b}": simulate(d, means, b) for b in BLOCKS},
        "power_by_look_half_the_effect": simulate(d, (means[0] / 2, means[1] / 2)),
        "power_one_look": {
            n: simulate(d, means, looks=(n,), bounds=[(NOMINAL / 2, NOMINAL)])[WINDOWS[0]][str(n)]
            for n in P4_LOOKS
        },
        "settings": {
            "cutoff": DATA_CUTOFF.isoformat(),
            "looks_and_boundaries": {str(n): list(P4_BOUNDS[n]) for n in P4_LOOKS},
            "block": BLOCK,
            "paths": PATHS,
            "seed": SEED,
            "nominal": NOMINAL,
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
