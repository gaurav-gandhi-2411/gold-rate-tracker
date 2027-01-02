"""Where did P3's live edge go? (GG, 2027-01-01.) Diagnosis only: nothing here feeds a forecast, a rule or a threshold.

P3 (the evening forecast) was 13% better than "no change" over its first 28 live days and level with it over 55.
The plan below was written before the script first ran on the record.

Sample: the first 55 live days of P3's own record, in order; A = the first 28, B = the other 27.
Gain of a day = |no-change miss| - |P3's miss|, Rs/g of 22K, positive when P3 is better.
1. A, B and B - A: mean gain with a 95% interval (Newey-West, and a moving-block bootstrap), and a change-point
   test that allows for the split having been picked after seeing the record.
2. Slices: volatility before the forecast, size of the forecast, size of the move that followed (hindsight),
   weekday, days until the next rate, how late the forecast was published. For each, how much of B - A is a changed
   mix of days and how much is a change inside the slices.
3. Under-reaction: the slope of the realised move on the forecast move (1 = right size), by half and by size, and on
   past days for P3 and for the shadow ensemble (the December figure of 1.21 was read from the ensemble's record).
4. World price or premium: the move of the official rate = world move between the two fixes + premium. The gain
   without the premium's part is compared between the halves.
5. What visitors saw: the same score with the forecast as first and as last published.
6. Chance: how often a model with P3's backtest edge, or with no edge, shows such a record.
7. The demotion monitor, replayed day by day with its own frozen code.

Added after the first run (53144896588) had been read, to explain what it showed; kept apart as `follow_up`:
a. the scorecard's 28 days of 2026-11-29 rebuilt, and the halves without the evenings that were never published;
b. which part of the day's world move P3's forecast follows: the part before the last rate (already in that rate) or
   the part after it. Only decision days before P4's first evening;
c. how soon the monitors would act if the later half went on unchanged.

Reserved records: no shadow record is opened. P4 (ADR 082) is being tested on the same evenings from REGISTERED_FROM
on, and it is built from the world move between the last rate and the forecast. So that move, and anything from which
a score of it could be read, is used only for decision days before P4's first evening.

CI only (analysis.yml option p3_live_diagnosis): the official rates are decrypted there. Output: averages over at
least MIN_CELL days, counts, dates and test results; no price and no single day's move.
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
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

N_LIVE, N_FIRST = 55, 28
MIN_CELL = 3
BLOCK, N_BOOT, SEED = 4, 10_000, 42
WORKER_LIVE = "2026-12-07"  # the first evening started by the Worker (#4400)
# P4's registration time (ADR 082). Written out, not imported: only registered files may use that module.
P4_FROM = datetime(2026, 12, 14, 18, tzinfo=UTC)
# Best guess at the live days the record gained after 2026-11-29, when missing official rates were filled in: no
# evening forecast was published on them, and the count fits (28 that day, 31 the next)
ADDED_LATER = ("2026-10-29", "2026-11-20", "2026-11-23")
ISSUE_FILE = ROOT / "reports" / "p3_live_diagnosis" / "issue_times.json"
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


# ── statistics ───────────────────────────────────────────────────────────────────────────────────
def hac_se(d: np.ndarray) -> float:
    """Newey-West standard error of the mean, never below the independent one (repo convention)."""
    n = len(d)
    lags = min(n - 1, int(4 * (n / 100) ** (2 / 9)))
    c = d - d.mean()
    v0 = float(c @ c) / n
    v = v0 + sum(2.0 * (1 - k / (lags + 1)) * float(c[k:] @ c[:-k]) / n for k in range(1, lags + 1))
    return math.sqrt(max(v, v0) / (n - 1))


def mean_ci(d: np.ndarray) -> dict[str, Any]:
    """Mean, 95% Student-t interval on the Newey-West error, one-sided p that the mean is above 0."""
    from scipy.stats import t as st

    n = len(d)
    if n < MIN_CELL:
        return {"n": n}
    m, se = float(d.mean()), hac_se(d)
    if se <= 0:
        return {"n": n, "mean": round(m, 2)}
    w = float(st.ppf(0.975, n - 1)) * se
    return {
        "n": n,
        "mean": round(m, 2),
        "ci95": [round(m - w, 2), round(m + w, 2)],
        "p_above_0": round(float(st.sf(m / se, n - 1)), 4),
    }


def block_paths(n: int, size: int, rng: np.random.Generator, reps: int = N_BOOT) -> np.ndarray:
    """Circular moving-block resamples: ``reps`` rows of ``size`` indices into a series of length ``n``."""
    k = math.ceil(size / BLOCK)
    starts = rng.integers(0, n, (reps, k))
    return ((starts[:, :, None] + np.arange(BLOCK)) % n).reshape(reps, -1)[:, :size]


def halves_difference(a: np.ndarray, b: np.ndarray) -> dict[str, Any]:
    """B - A of the mean gain: interval from both Newey-West errors (Welch df) and from a block bootstrap."""
    from scipy.stats import t as st

    sa, sb = hac_se(a), hac_se(b)
    diff, se = float(b.mean() - a.mean()), math.hypot(sa, sb)
    df = se**4 / (sa**4 / (len(a) - 1) + sb**4 / (len(b) - 1))
    w = float(st.ppf(0.975, df)) * se
    rng = np.random.default_rng(SEED)
    boot = b[block_paths(len(b), len(b), rng)].mean(1) - a[block_paths(len(a), len(a), rng)].mean(1)
    return {
        "b_minus_a": round(diff, 2),
        "ci95": [round(diff - w, 2), round(diff + w, 2)],
        "p_two_sided": round(float(2 * st.sf(abs(diff) / se, df)), 4),
        "ci95_block_bootstrap": [round(float(q), 2) for q in np.quantile(boot, [0.025, 0.975])],
    }


def change_point(d: np.ndarray, edge: int = 10) -> dict[str, Any]:
    """Largest standardised jump of the mean over every split point; p from block resamples of the centred series."""

    def sup(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        n = x.shape[1]
        k = np.arange(edge, n - edge + 1)
        c = np.cumsum(x, 1)
        left, right = c[:, k - 1] / k, (c[:, -1:] - c[:, k - 1]) / (n - k)
        stat = np.abs(right - left) * np.sqrt(k * (n - k) / n) / x.std(1, keepdims=True)
        return stat.max(1), k[stat.argmax(1)]

    obs, at = sup(d[None, :])
    paths = (d - d.mean())[block_paths(len(d), len(d), np.random.default_rng(SEED))]
    return {
        "best_split_after_day": int(at[0]),
        "statistic": round(float(obs[0]), 3),
        "p": round(float((sup(paths)[0] >= obs[0]).mean()), 4),
    }


def slope(y: np.ndarray, x: np.ndarray) -> dict[str, Any]:
    """Slope of y on x through the origin with a block-bootstrap 95% interval. 1 = right size, above 1 = too timid."""
    n = len(y)
    if n < 8 or float(x @ x) <= 0:
        return {"n": n}
    ix = block_paths(n, n, np.random.default_rng(SEED))
    xs, ys = x[ix], y[ix]
    b = (xs * ys).sum(1) / (xs * xs).sum(1)
    return {
        "n": n,
        "slope": round(float(x @ y / (x @ x)), 2),
        "ci95": [round(float(q), 2) for q in np.quantile(b, [0.025, 0.975])],
    }


# ── tables ───────────────────────────────────────────────────────────────────────────────────────
def score(df: pd.DataFrame, err: str = "err", hold: str = "hold") -> dict[str, Any]:
    """Average misses and gain of some days; only the count when there are fewer than MIN_CELL."""
    n = len(df)
    if n < MIN_CELL:
        return {"n": n}
    m, h = float(df[err].mean()), float(df[hold].mean())
    return {
        "n": n,
        "miss": round(m, 1),
        "miss_no_change": round(h, 1),
        "change_pct": round(100 * (m / h - 1), 1),
        "gain": mean_ci((df[hold] - df[err]).to_numpy(float)),
        "days_better": int((df[err] < df[hold]).sum()),
    }


def sliced(df: pd.DataFrame, key: str) -> dict[str, Any]:
    """Scores per slice and half, and B - A split into a changed mix of days and a change inside the slices."""
    out: dict[str, Any] = {}
    mix = within = 0.0
    whole = True
    for name in [x for x in dict.fromkeys(df[key].sort_values())]:
        s = df[df[key] == name]
        a, b = s[s["half"] == "A"], s[s["half"] == "B"]
        out[str(name)] = {"all": score(s), "A": score(a), "B": score(b)}
        pa, pb = len(a) / (df["half"] == "A").sum(), len(b) / (df["half"] == "B").sum()
        ga = float(a["gain"].mean()) if len(a) else None
        gb = float(b["gain"].mean()) if len(b) else None
        if ga is None or gb is None:  # a slice that exists in one half only cannot be split
            whole = False
            continue
        mix += (pb - pa) * (ga + gb) / 2
        within += (gb - ga) * (pa + pb) / 2
    out["b_minus_a"] = (
        {"mix_of_days": round(mix, 1), "inside_slices": round(within, 1)}
        if whole
        else "not separable: a slice exists in one half only"
    )
    return out


def lateness(day: str, issues: dict[str, Any]) -> float | None:
    """Hours from 22:15Z of the decision day to the first public commit of its forecast; None = never published."""
    rec = issues.get(day)
    if rec is None:
        return None
    pub = datetime.strptime(rec["published_at"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=UTC)
    close = datetime.fromisoformat(day + "T22:15:00+00:00")
    return (pub - close).total_seconds() / 3600


def late_label(h: float | None) -> str:
    if h is None:
        return "4 not published"
    return "1 under 1.5 h" if h < 1.5 else "2 1.5 to 3 h" if h < 3 else "3 over 3 h"


def build(folds: list[dict[str, Any]], issues: dict[str, Any]) -> pd.DataFrame:
    """One row per live day, first N_LIVE only. Prices stay in this frame."""
    from ml.live_monitor import live_days

    rows = []
    for i, f in enumerate(live_days(folds)[:N_LIVE]):
        pub = issues.get(f["d0"]) or {}
        first, last = pub.get("ret"), pub.get("last_ret", pub.get("ret"))
        miss = lambda r, f=f: abs(f["pm1"] - f["pm0"] * math.exp(r))  # noqa: E731
        rows.append(
            {
                "d0": f["d0"],
                "half": "A" if i < N_FIRST else "B",
                "pm0": f["pm0"],
                "y": math.log(f["pm1"] / f["pm0"]),
                "ret": float(f["ret"]),
                "vol": float(f["vol"]),
                "err": miss(f["ret"]),
                "hold": miss(0.0),
                "err_first": miss(first) if first is not None else math.nan,
                "err_last": miss(last) if last is not None else math.nan,
                "ret_first": math.nan if first is None else first,
                "late_h": lateness(f["d0"], issues),
                "weekday": "{} {}".format(
                    pd.Timestamp(f["d0"]).dayofweek + 1, WEEKDAYS[pd.Timestamp(f["d0"]).dayofweek]
                ),
                "to_next": "1 next day"
                if (pd.Timestamp(f["d1"]) - pd.Timestamp(f["d0"])).days == 1
                else "2 weekend or holiday between",
            }
        )
    df = pd.DataFrame(rows)
    df["gain"] = df["hold"] - df["err"]
    df["late"] = [late_label(h if h == h else None) for h in df["late_h"].astype(float)]
    df["start"] = np.where(df["d0"] < WORKER_LIVE, "1 before the Worker", "2 after the Worker")
    thirds = ["1 small", "2 middle", "3 large"]
    df["size_forecast"] = pd.qcut(df["ret"].abs(), 3, labels=thirds).astype(str)
    df["size_move"] = pd.qcut(df["y"].abs(), 3, labels=thirds).astype(str)
    df["volatility"] = pd.qcut(df["vol"], 2, labels=["1 calmer half", "2 wilder half"]).astype(str)
    df["move_up"] = np.where(df["y"] > 0, "up", "down")
    return df


def direction(df: pd.DataFrame) -> dict[str, int]:
    m = df[df["y"] != 0]
    return {"moves": len(m), "right": int(((m["ret"] > 0) == (m["y"] > 0)).sum())}


def reaction(df: pd.DataFrame) -> dict[str, Any]:
    big = df["size_forecast"] == "3 large"
    sel: dict[str, pd.Series] = {
        "all": big | ~big,
        "A": df["half"] == "A",
        "B": df["half"] == "B",
        "large forecasts": big,
        "large forecasts, A": big & (df["half"] == "A"),
        "large forecasts, B": big & (df["half"] == "B"),
        "other forecasts": ~big,
    }
    return {
        k: slope(df.loc[v, "y"].to_numpy(), df.loc[v, "ret"].to_numpy()) for k, v in sel.items()
    }


def past_reaction(folds: list[dict[str, Any]], first_live: str) -> dict[str, Any]:
    s = [f for f in folds if f["d0"] < first_live]
    y = np.array([math.log(f["pm1"] / f["pm0"]) for f in s])
    return slope(y, np.array([float(f["ret"]) for f in s]))


def world_and_premium(
    df: pd.DataFrame, at: Callable[[datetime], float | None], p4_from: datetime
) -> dict[str, Any]:
    """``at(t)``: the world price in rupees last known at t, None when the market is closed or the value old."""
    rows = []
    for _, r in df.iterrows():
        d0, d1 = pd.Timestamp(r["d0"]), pd.Timestamp(r["d1"])
        fix0 = datetime(d0.year, d0.month, d0.day, 11, 30, tzinfo=UTC)
        fix1 = datetime(d1.year, d1.month, d1.day, 11, 30, tzinfo=UTC)
        issue = datetime(d0.year, d0.month, d0.day, 22, 15, tzinfo=UTC)
        g0, g1 = at(fix0), at(fix1)
        if g0 is None or g1 is None:
            continue
        w = math.log(g1 / g0)
        gw = (abs(w) - abs(w - r["ret"])) * r["pm0"]  # the gain had the premium not moved
        row = {
            "half": r["half"],
            "world": w * 1e4,
            "premium": (r["y"] - w) * 1e4,
            "gain": r["gain"],
            "gain_world_only": gw,
            "gain_from_premium": r["gain"] - gw,
        }
        gi = at(issue) if issue < p4_from else None  # P4's evenings: its input is not looked at
        if gi is not None:
            pre, post = math.log(gi / g0), math.log(g1 / gi)
            row |= {"before": pre * 1e4, "after": post * 1e4, "left": (pre - r["ret"]) * 1e4}
            row["err_bp"] = (r["y"] - r["ret"]) * 1e4
            row["ret_bp"] = r["ret"] * 1e4
        rows.append(row)
    w = pd.DataFrame(rows)
    res: dict[str, Any] = {"unit": "basis points of price unless Rs/g is stated", "days": len(w)}
    for h in ("A", "B"):
        s = w[w["half"] == h]
        res[h] = {
            "n": len(s),
            "mean_abs_world_move": round(float(s["world"].abs().mean()), 1),
            "mean_abs_premium_move": round(float(s["premium"].abs().mean()), 1),
            "mean_premium_move": mean_ci(s["premium"].to_numpy(float)),
            "gain_rs": mean_ci(s["gain"].to_numpy(float)),
            "gain_rs_without_premium": mean_ci(s["gain_world_only"].to_numpy(float)),
            "gain_rs_from_premium": mean_ci(s["gain_from_premium"].to_numpy(float)),
        }
    a, b = w[w["half"] == "A"], w[w["half"] == "B"]
    res["b_minus_a_rs"] = {
        k: halves_difference(a[c].to_numpy(float), b[c].to_numpy(float))
        for k, c in (
            ("gain", "gain"),
            ("without_premium", "gain_world_only"),
            ("from_premium", "gain_from_premium"),
        )
    }
    early = w.dropna(subset=["before"]) if "before" in w else w.iloc[:0]
    res["before_p4s_first_evening"] = {"days": len(early)}
    for h in ("A", "B"):
        s = early[early["half"] == h]
        if len(s) < MIN_CELL:
            res["before_p4s_first_evening"][h] = {"n": len(s)}
            continue
        lead = s[["left", "after", "premium"]].mul(np.sign(s["err_bp"]), axis=0).idxmax(axis=1)
        res["before_p4s_first_evening"][h] = {
            "n": len(s),
            "mean_abs_before_forecast": round(float(s["before"].abs().mean()), 1),
            "mean_abs_after_forecast": round(float(s["after"].abs().mean()), 1),
            "mean_abs_left_unpriced_by_p3": round(float(s["left"].abs().mean()), 1),
            "mean_abs_premium": round(float(s["premium"].abs().mean()), 1),
            "days_world_reversed_after_forecast": int((s["after"] * s["ret_bp"] < 0).sum()),
            "main_part_of_the_miss": {
                n: int((lead == c).sum())
                for n, c in (
                    ("under_reaction", "left"),
                    ("world_after_forecast", "after"),
                    ("premium", "premium"),
                )
            },
        }
    return res


def as_published(df: pd.DataFrame) -> dict[str, Any]:
    p = df.dropna(subset=["err_first"])
    gap = p["ret_first"] - p["ret"]
    return {
        "days_published": len(p),
        "counted_live_but_no_evening_forecast_published": sorted(set(df["d0"]) - set(p["d0"])),
        "record": {h: score(s) for h, s in _halves(p)},
        "first_published": {h: score(s, "err_first") for h, s in _halves(p)},
        "last_published": {h: score(s, "err_last") for h, s in _halves(p)},
        "mean_abs_gap_to_record_bp": round(float(gap.abs().mean()) * 1e4, 1),
        "days_with_other_sign": int((p["ret_first"] * p["ret"] < 0).sum()),
        "first_minus_record_gain": mean_ci((p["err"] - p["err_first"]).to_numpy(float)),
    }


def _halves(p: pd.DataFrame) -> list[tuple[str, pd.DataFrame]]:
    return [("all", p), ("A", p[p["half"] == "A"]), ("B", p[p["half"] == "B"])]


def chance(df: pd.DataFrame, retro: list[dict[str, Any]]) -> dict[str, Any]:
    """Resample P3's re-run past days (not live ones) into 55-day records, as they are and with the edge removed."""
    hold = np.array([abs(f["pm1"] - f["pm0"]) for f in retro], float)
    err = np.array([abs(f["pm1"] - f["pm0"] * math.exp(f["ret"])) for f in retro], float)
    obs_all = float(df["err"].mean() / df["hold"].mean() - 1)
    a, b = df[df["half"] == "A"], df[df["half"] == "B"]
    obs_a = float(a["err"].mean() / a["hold"].mean() - 1)
    obs_b = float(b["err"].mean() / b["hold"].mean() - 1)
    out: dict[str, Any] = {
        "past_days": len(retro),
        "past_change_pct": round(100 * float(err.mean() / hold.mean() - 1), 1),
        "past_gain": mean_ci(hold - err),
        "past_vs_live_gain": halves_difference(hold - err, df["gain"].to_numpy(float)),
    }
    ix = block_paths(len(retro), N_LIVE, np.random.default_rng(SEED))
    for name, e in (("edge_as_in_the_past", err), ("no_edge", err + float((hold - err).mean()))):
        h_, e_ = hold[ix], e[ix]
        ch = lambda s, h_=h_, e_=e_: e_[:, s].mean(1) / h_[:, s].mean(1) - 1  # noqa: E731
        ca, cb, call = ch(slice(0, N_FIRST)), ch(slice(N_FIRST, None)), ch(slice(None))
        out[name] = {
            "share_level_or_worse_after_55": round(float((call >= obs_all).mean()), 3),
            "share_as_good_as_first_28": round(float((ca <= obs_a).mean()), 3),
            "share_swing_as_large": round(float(((cb - ca) >= obs_b - obs_a).mean()), 3),
            "share_swing_as_large_either_way": round(
                float((np.abs(cb - ca) >= obs_b - obs_a).mean()), 3
            ),
            "range95_change_pct_after_55": [
                round(100 * float(q), 1) for q in np.quantile(call, [0.025, 0.975])
            ],
        }
    g = np.sort(df["gain"].to_numpy(float))
    out["influence"] = {
        "mean_gain_all": round(float(g.mean()), 2),
        "without_5_worst_days": round(float(g[5:].mean()), 2),
        "without_5_best_days": round(float(g[:-5].mean()), 2),
        "worst_5_in_half": df.nsmallest(5, "gain")["half"].value_counts().to_dict(),
        "best_5_in_half": df.nlargest(5, "gain")["half"].value_counts().to_dict(),
        "median_gain": round(float(np.median(g)), 2),
    }
    return out


def running(df: pd.DataFrame) -> list[dict[str, Any]]:
    """The record as it looked after each fifth day."""
    return [
        {
            "days": n,
            "change_pct": round(100 * float(df["err"][:n].mean() / df["hold"][:n].mean() - 1), 1),
        }
        for n in (10, 15, 20, 25, 28, 30, 35, 40, 45, 50, 55)
        if n <= len(df)
    ]


def monitor(folds: list[dict[str, Any]]) -> dict[str, Any]:
    """The frozen checks, replayed after every live day on the record as it stands now."""
    from ml import demotion as dm
    from ml import live_monitor as lm
    from ml.promotion import range_hits

    live = lm.live_days(folds)[:N_LIVE]
    hits_by_day = range_hits(folds)
    ordered = sorted(folds, key=lambda f: f["d0"])
    path, tripped = [], []
    for n in range(1, len(live) + 1):
        upto = [f for f in ordered if f["d0"] <= live[n - 1]["d0"]]
        st = lm.live_status(upto)
        hits = [hits_by_day[f["d0"]] for f in upto if f["d0"] in hits_by_day]
        d = dm.demotion_status(upto, hits, live=st["error"])
        for rule, hit in d["demote"].items():
            if hit:
                tripped.append({"after_live_days": n, "rule": rule})
        path.append((n, st["error"].get("lower_bound"), st["coverage"].get("e_value")))
        last = (st, d)
    st, d = last
    worst = max((p for p in path if p[1] is not None), key=lambda p: p[1])
    return {
        "rule_sha256": lm.rule_sha256(),
        "rule_unchanged": lm.rule_sha256() == lm.LIVE_RULE_SHA256,
        "tripped": tripped,
        "error_now": {k: st["error"][k] for k in ("n_live", "mean_diff", "lower_bound", "breach")},
        "error_bound_closest_to_0": {"after_live_days": worst[0], "lower_bound": worst[1]},
        "coverage_now": st["coverage"],
        "coverage_highest_e_value": max((p[2] or 0.0) for p in path),
        "adr068_now": {
            k: {x: (round(v, 4) if isinstance(v, float) else v) for x, v in d[k].items()}
            for k in ("error", "direction", "range")
        },
    }


def followed_part(
    folds: list[dict[str, Any]], at: Callable[[datetime], float | None], p4_from: datetime
) -> dict[str, Any]:
    """Does P3's forecast point the way the world moved after the last rate (still to come through) or before it?"""
    from ml.live_monitor import live_days

    live = [f["d0"] for f in live_days(folds)[:N_LIVE]]
    groups: dict[str, list[tuple[float, float, float]]] = {
        "past days": [],
        "A": [],
        "B, to P4's first evening": [],
    }
    for f in folds:
        d = pd.Timestamp(f["d0"])
        issue = datetime(d.year, d.month, d.day, 22, 15, tzinfo=UTC)
        if issue >= p4_from:
            continue
        day_before = d - pd.Timedelta(days=3 if d.dayofweek == 0 else 1)
        prev = datetime(day_before.year, day_before.month, day_before.day, 18, 30, tzinfo=UTC)
        v = [at(prev), at(issue.replace(hour=11, minute=30)), at(issue)]
        if any(x is None for x in v):
            continue
        row = (float(f["ret"]), math.log(v[1] / v[0]), math.log(v[2] / v[1]))
        if f["d0"] in live:
            groups["A" if live.index(f["d0"]) < N_FIRST else "B, to P4's first evening"].append(row)
        elif f["d0"] < live[0]:
            groups["past days"].append(row)
    out: dict[str, Any] = {}
    for name, rows in groups.items():
        if len(rows) < MIN_CELL:
            out[name] = {"n": len(rows)}
            continue
        ret, before, after = np.array(rows).T
        out[name] = {
            "n": len(rows),
            "forecast_points_with_the_move_after_the_rate": int((ret * after > 0).sum()),
            "forecast_points_with_the_move_before_the_rate": int((ret * before > 0).sum()),
            "the_two_parts_point_opposite_ways": int((before * after < 0).sum()),
            "mean_abs_move_before_bp": round(float(np.abs(before).mean()) * 1e4, 1),
            "mean_abs_move_after_bp": round(float(np.abs(after).mean()) * 1e4, 1),
        }
    return out


def time_to_act(folds: list[dict[str, Any]], df: pd.DataFrame, reps: int = 1000) -> dict[str, Any]:
    """If days like the later half went on: when would the two frozen error checks demote? Counted from day 55."""
    from ml import demotion as dm
    from ml import live_monitor as lm
    from ml.promotion import cs_lower_bounds

    ahead = 120
    d = -df["gain"].to_numpy(float)  # the monitor's sign: positive = P3 is worse
    b = d[df["half"].to_numpy() == "B"]
    draws = b[block_paths(len(b), ahead, np.random.default_rng(SEED), reps)]
    p, rule = dm.DemotionParams(), lm.cs_rule()
    first: dict[str, list[float]] = {"live_only_check": [], "last_40_days_check": []}
    for row in draws:
        x = np.concatenate([d, row])
        hit = np.flatnonzero(np.nan_to_num(cs_lower_bounds(x, rule), nan=-1.0)[N_LIVE:] > 0)
        first["live_only_check"].append(hit[0] + 1 if len(hit) else math.inf)
        run, at = 0, math.inf
        for n in range(N_LIVE + 1, len(x) + 1):
            w = x[n - p.err_window : n]
            bad = w.mean() > 0 and dm.hac_one_sided_p_worse(w, p.hac_lags) < p.err_alpha
            run = run + 1 if bad else 0
            if run >= p.persist:
                at = n - N_LIVE
                break
        first["last_40_days_check"].append(at)
    a = {k: np.array(v) for k, v in first.items()}
    a["either"] = np.minimum(a["live_only_check"], a["last_40_days_check"])
    return {
        "assumed_mean_loss_rs": round(float(b.mean()), 1),
        "paths": reps,
        **{
            k: {
                f"within_{m}_more_days": round(float((v <= m).mean()), 2) for m in (20, 40, 60, 120)
            }
            for k, v in a.items()
        },
    }


def follow_up(
    folds: list[dict[str, Any]],
    df: pd.DataFrame,
    at: Callable[[datetime], float | None] | None,
    p4_from: datetime,
) -> dict[str, Any]:
    then = df[(df["d0"] <= "2026-11-26") & ~df["d0"].isin(ADDED_LATER)]
    seen = df[df["late_h"].notna()]
    a, b = seen[seen["half"] == "A"]["gain"], seen[seen["half"] == "B"]["gain"]
    return {
        "scorecard_of_2026_11_29_rebuilt": score(then),
        "published_evenings_only": {
            **{h: score(s) for h, s in _halves(seen)},
            "difference": halves_difference(a.to_numpy(float), b.to_numpy(float)),
        },
        "followed_part": followed_part(folds, at, p4_from) if at else None,
        "time_to_act": time_to_act(folds, df),
    }


def p4_power(stat: float, n_then: int, n_look: int = 20) -> dict[str, Any]:
    """Chance that the frozen P4 look passes after the US close if the backtest effect is exactly true.

    From the published backtest test only (ADR 081 Q1). Independent days, Student t. No P4 record is read."""
    from scipy.stats import nct
    from scipy.stats import t as st

    nc = stat * math.sqrt(n_look / n_then)
    return {
        "expected_statistic": round(nc, 2),
        **{
            f"pass_if_p_below_{a}": round(
                float(nct.sf(st.ppf(1 - a, n_look - 1), n_look - 1, nc)), 2
            )
            for a in (0.05, 0.025)
        },
    }


def report(
    folds: list[dict[str, Any]],
    issues: dict[str, Any],
    at: Callable[[datetime], float | None] | None,
    p4_from: datetime,
    ensemble: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    from ml.live_monitor import live_days

    df = build(folds, issues)
    d1 = {f["d0"]: f["d1"] for f in live_days(folds)}
    df["d1"] = df["d0"].map(d1)
    a, b = df[df["half"] == "A"], df[df["half"] == "B"]
    retro = [f for f in folds if f.get("retro") is True and f["d0"] < live_days(folds)[0]["d0"]]
    return {
        "live_days_in_record": len(live_days(folds)),
        "halves": {
            h: {
                "first": s["d0"].iloc[0],
                "last": s["d0"].iloc[-1],
                **score(s),
                "direction": direction(s),
                "mean_volatility_pct": round(100 * float(s["vol"].mean()), 3),
                "mean_abs_forecast_bp": round(1e4 * float(s["ret"].abs().mean()), 1),
            }
            for h, s in _halves(df)
        },
        "difference": halves_difference(a["gain"].to_numpy(float), b["gain"].to_numpy(float)),
        "change_point": change_point(df["gain"].to_numpy(float)),
        "running": running(df),
        "slices": {
            k: sliced(df, k)
            for k in (
                "volatility",
                "size_forecast",
                "size_move",
                "weekday",
                "to_next",
                "late",
                "start",
                "move_up",
            )
        },
        "reaction": reaction(df),
        "reaction_on_past_days": {
            "P3": past_reaction(retro, df["d0"].iloc[0]),
            "shadow ensemble": past_reaction(ensemble or [], df["d0"].iloc[0]),
        },
        "world_and_premium": world_and_premium(df, at, p4_from) if at else None,
        "as_published": as_published(df),
        "chance": chance(df, retro),
        "monitor": monitor(folds),
        "follow_up": follow_up(folds, df, at, p4_from),
        "p4_power_after_us_close": p4_power(2.1754892301707796, 110),
    }


def shard_main() -> dict[str, Any]:  # pragma: no cover - needs decrypted data
    from ml import nextfix as nf
    from scripts.analysis_premium_decomposition import _at, yahoo_hourly_bars

    bars = yahoo_hourly_bars()

    def at(t: datetime) -> float | None:
        v = _at(bars, t)
        return None if v is None else float(v[0])

    issues = json.loads(ISSUE_FILE.read_text(encoding="utf-8"))["days"]
    return report(
        nf.load_oos(nf.P3_OOS_PATH),
        issues,
        at,
        P4_FROM,
        nf.load_oos(nf.OOS_PATH),
    )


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
        text = json.dumps(shard_main(), indent=1, default=str)
        (out / f"{a.shard}.json").write_text(text, encoding="utf-8")
        return 0
    if a.aggregate:
        files = sorted(Path(a.aggregate).glob("*.json"))
        if [f.stem for f in files] != ["main"]:
            raise SystemExit(f"expected shard files ['main'], found {[f.stem for f in files]}")
        rep = json.loads(files[0].read_text(encoding="utf-8"))
        rep["provenance"] = {
            "run_id": os.environ.get("GITHUB_RUN_ID"),
            "sha": os.environ.get("GITHUB_SHA"),
            "script": "scripts/analysis_p3_live_diagnosis.py",
        }
        Path(a.out).write_text(json.dumps(rep, indent=1), encoding="utf-8")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
