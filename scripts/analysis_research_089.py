"""ADR 089: the forecast-research family of 2026-12-29, in two stages. Analysis only; nothing live reads it.

The rules are the frozen RULE of ml/experiment_family_089.py. Contract of analysis.yml: --list-shards |
--shard KEY --out DIR | --aggregate DIR --out FILE. The stage is decided by the committed selection file:

  design   no reports/adr089/selection.json yet: reads nothing from 2026-06-27 on, scores every grid entry,
           picks one per candidate. Its "selection" block is committed as that file.
  holdout  the selection is committed: scores the picks once on targets from 2026-07-01 to 2026-12-13. Refuses to
           run again once reports/adr089/holdout.json is committed.

IBJA values are decrypted on the runner and never written out; only errors, counts and widths leave it.
Never reads a forward record (ADR 082, 085, 086, 087, 088).
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SELECTION = ROOT / "reports" / "adr089" / "selection.json"
HOLDOUT = ROOT / "reports" / "adr089" / "holdout.json"

if "--list-shards" in sys.argv:  # the workflow's first job has no packages installed
    print('["holdout"]' if SELECTION.exists() else '["design"]')
    raise SystemExit(0)

import argparse
import bisect
import itertools
import json
import math
import os
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pandas as pd

sys.path.insert(0, str(ROOT))

from ml.experiment_family import benjamini_hochberg
from ml.experiment_family_089 import RULE, RULE_SHA256, rule_hash
from scripts import analysis_anchored_p4_r4 as ap
from scripts.analysis_range_intraday import GVZ_HOURLY_DIV, epoch_seconds
from scripts.analysis_range_methods import ALPHA, NOMINAL, wilson

Arr = np.ndarray
BETA_MAX, BETA_MIN_N = 1.5, 40
P4_WINDOW = 120
CONF_WINDOW, CONF_MIN = 60, 20
K_R4C = {"PM": 0.9359342026364773, "AM": 1.0982650407204064}
MIN_FIXES = 20
STATES = ("size", "sign", "since", "gap", "vol")
POINTS = tuple(RULE["points"])
RANGES = tuple(RULE["ranges"])
P4_SLOPE = {"loss": "ols", "window": P4_WINDOW, "group": "fix"}


def epoch(iso: str) -> float:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()


CUTOFF = epoch(RULE["data"]["cutoff"])
DESIGN_END = epoch(RULE["data"]["design_targets_before"])
HOLDOUT_FROM = epoch(RULE["data"]["holdout_targets_from"])


# ---------------------------------------------------------------- inputs known at the issue time


class World:
    """Hourly bars (ln gold, ln rupee, ln PAXG by known-at time) and the published fixes."""

    def __init__(
        self,
        events: list,
        known: Arr,
        lg: Arr,
        lr: Arr,
        gvz_ts: Arr,
        gvz: Arr,
        paxg: tuple[Arr, Arr] | None = None,
        duty_dates: list[str] | None = None,
    ) -> None:
        self.events, self.known, self.lg, self.lr = events, known, lg, lr
        self.logp = lg + lr
        self.gvz_ts, self.gvz = gvz_ts, gvz
        self.paxg = paxg if paxg is not None else (np.array([]), np.array([]))
        self.duty = sorted(duty_dates or [])
        self.slow, self.fast = ap.hourly_features(known, self.logp)
        self.times = [e[0].timestamp() for e in events]

    def cut(self, before: float) -> World:
        """Only what was known before ``before``: the design stage never sees the rest."""
        k = self.known < before
        g = self.gvz_ts < before
        pk = self.paxg[0] < before
        return World(
            [e for e in self.events if e[0].timestamp() < before],
            self.known[k],
            self.lg[k],
            self.lr[k],
            self.gvz_ts[g],
            self.gvz[g],
            (self.paxg[0][pk], self.paxg[1][pk]),
            [d for d in self.duty if epoch(d + "T00:00:00Z") < before],
        )

    def bar(self, t: float) -> int | None:
        return ap._bar(self.known, t)

    def anchor(self, ft: float, spec: Any, t: float) -> float | None:
        """ln world price a fix published at ``ft`` reflects, from bars known by ``t``."""
        base = self.bar(ft - 1800.0)
        if base is None:
            return None
        if spec == "mid":
            nxt = base + 1
            if (
                nxt < len(self.known)
                and self.known[nxt] <= t
                and self.known[nxt] - self.known[base] <= 3600
            ):
                return float(0.75 * self.logp[base] + 0.25 * self.logp[nxt])
            return float(self.logp[base])
        j = self.bar(ft - 1800.0 - 3600.0 * spec)
        return float(self.logp[base if j is None else j])


class Origins:
    """ADR 081's origins as arrays, with the extra inputs of ADR 089. Everything in row i is known at t[i]
    except y and pf, which are used for a later row only once ft <= its issue time."""

    def __init__(self, w: World) -> None:
        self.w = w
        o = ap.build_origins(w.events, w.known, w.logp, w.slow, w.fast, w.gvz_ts, w.gvz)
        self.rows = o
        self.n = len(o)

        def col(k: str) -> Arr:
            return np.array([r[k] for r in o])

        self.t, self.ft, self.hours = col("t"), col("ft"), col("hours")
        self.y, self.pl, self.pf, self.sig = col("y"), col("pl"), col("pf"), col("sig")
        self.wpre = col("wpre")
        self.fix, self.slot, self.bucket = col("fix"), col("slot"), col("bucket")
        ji = np.array([w.bar(t) for t in self.t], int)
        li = np.array([bisect.bisect_right(w.times, t) - 1 for t in self.t], int)
        self.li = li
        self.lt = np.array([w.times[i] for i in li])
        self.lkind = np.array([w.events[i][1].upper() for i in li])
        self.ldate = [w.events[i][2] for i in li]
        jl = np.array([w.bar(t) for t in self.lt], int)
        if (w.known[ji] > self.t).any() or (self.lt > self.t).any() or (self.ft <= self.t).any():
            raise ValueError("an input is newer than its issue time")
        self.xg, self.xr = w.lg[ji] - w.lg[jl], w.lr[ji] - w.lr[jl]
        med = np.array([np.median(w.lr[max(0, j - 2) : j + 1]) for j in range(len(w.lr))])
        self.xr3 = med[ji] - med[jl]
        pk, pv = w.paxg
        self.xp = np.full(self.n, np.nan)
        for i in range(self.n):
            a = ap._bar(pk, float(self.t[i])) if len(pk) else None
            b = ap._bar(pk, float(self.lt[i])) if len(pk) else None
            if a is not None and b is not None:
                self.xp[i] = pv[a] - pv[b]
        self.gap = np.array(
            [(r["d"] - ld).days >= 2 for r, ld in zip(o, self.ldate, strict=True)], bool
        )
        # the part of the world move until 22:00Z of the last fix's day (known at any later issue time)
        self.x1 = np.zeros(self.n)
        for i in range(self.n):
            ld = self.ldate[i]
            close = datetime(ld.year, ld.month, ld.day, 22, tzinfo=UTC).timestamp()
            jc = w.bar(min(close, float(self.t[i])))
            self.x1[i] = 0.0 if jc is None else w.logp[jc] - w.logp[jl[i]]
        self.since = (self.t - self.lt) / 3600
        self.slow, self.fast = w.slow[ji], w.fast[ji]
        gk = np.searchsorted(w.gvz_ts, self.t, side="right") - 1
        self.gvz = w.gvz[gk] / GVZ_HOURLY_DIV
        denom = self.sig * np.sqrt(np.maximum(self.since, 0.5))
        self.state = {
            "size": np.minimum(np.abs(self.wpre) / denom, 3.0),
            "sign": np.sign(self.wpre),
            "since": np.log(np.maximum(self.since, 0.5)),
            "gap": self.gap.astype(float),
            "vol": np.log(self.fast / self.slow),
        }
        self.resolved = [np.flatnonzero(self.ft <= t) for t in self.t]
        self.res_fix = [r[self.fix[r] == f] for r, f in zip(self.resolved, self.fix, strict=True)]
        self.res_slot = [r[self.slot[r] == s] for r, s in zip(self.res_fix, self.slot, strict=True)]
        self.res_bucket = [
            r[self.bucket[r] == b] for r, b in zip(self.resolved, self.bucket, strict=True)
        ]
        sr = ap.sr2_series(o)
        self.sr2 = np.full(self.n, np.nan)
        for i in range(self.n):
            fts, s2 = sr[str(self.fix[i])]
            m = bisect.bisect_right(fts, float(self.t[i]))
            if m >= ap.MIN_SR_FIXES:
                self.sr2[i] = s2[m - 1]
        self.p3 = np.full(self.n, np.nan)

    def set_p3(self, daily: pd.DataFrame) -> None:
        """P3's centre on ADR 081's Q1 origins: PM target, 22:15 issue, last fix = the decision day's PM."""
        ret = {
            (ap.pd_ts_key(r.d0), ap.pd_ts_key(r.d1)): float(r.ret_P3) for r in daily.itertuples()
        }
        for i, o in enumerate(self.rows):
            if o["fix"] != "PM" or o["slot"] != 0 or o["pm0_date"] is None:
                continue
            k = (ap.pd_ts_key(o["pm0_date"]), ap.pd_ts_key(o["d"]))
            if k in ret and abs(o["base"]) < 1e-12:
                self.p3[i] = ret[k]


# ---------------------------------------------------------------- fits


def slope(x: Arr, y: Arr, loss: str, hi: float = BETA_MAX) -> float:
    """Slope through the origin by least squares or least absolute deviations, clipped to [0, hi]."""
    if loss == "ols":
        den = float(np.dot(x, x))
        b = float(np.dot(x, y) / den) if den > 0 else 1.0
    else:
        k = x != 0
        if not k.any():
            return min(1.0, hi)
        r, wt = y[k] / x[k], np.abs(x[k])
        s = np.argsort(r, kind="stable")
        b = float(r[s][np.searchsorted(np.cumsum(wt[s]), 0.5 * wt.sum())])
    return min(max(b, 0.0), hi)


def p4_centre(o: Origins, x: Arr | None = None, min_n: int = BETA_MIN_N) -> Arr:
    x = o.wpre if x is None else x
    c = np.full(o.n, np.nan)
    for i in range(o.n):
        s = o.res_fix[i][-P4_WINDOW:]
        if len(s) >= min_n:
            c[i] = slope(x[s], o.y[s], "ols") * x[i]
    return c


def x_fix_time(o: Origins, spec: dict[str, Any]) -> Arr:
    by = {"AM": spec["am"], "PM": spec["pm"]}
    w = o.w
    x = np.empty(o.n)
    for i in range(o.n):
        t, k = float(o.t[i]), by[str(o.fix[i])]
        at = t if k == "mid" or k == 0 else min(t, float(o.ft[i]) - 1800.0 - 3600.0 * k)
        j = w.bar(at)
        a = w.anchor(float(o.lt[i]), by[str(o.lkind[i])], t)
        # a cap at or before the last fix's own anchor means: nothing new can be in the target yet
        x[i] = o.wpre[i] if j is None or a is None else w.logp[j] - a
    return x


def pull_feature(o: Origins, half_life: float, anchors: dict[str, Any] | None = None) -> Arr:
    """Mean premium minus the last fix's premium, from fixes published by the issue time."""
    by = {"AM": 0, "PM": 0} if anchors is None else {"AM": anchors["am"], "PM": anchors["pm"]}
    w = o.w
    settled = []
    for ft_dt, kind, _d, v in w.events:
        a = w.anchor(ft_dt.timestamp(), by[kind.upper()], math.inf)
        settled.append(math.log(v) - a if a is not None and v > 0 else math.nan)
    prem = np.array(settled)
    kinds = np.array([e[1].upper() for e in w.events])
    dates = np.array([ap.pd_ts_key(e[2]) for e in w.events])
    out = np.zeros(o.n)
    for i in range(o.n):
        li = int(o.li[i])
        a = w.anchor(float(o.lt[i]), by[str(o.lkind[i])], float(o.t[i]))
        if a is None:
            continue
        last = math.log(o.pl[i]) - a
        duty = [d for d in w.duty if d <= dates[li]]
        keep = (np.arange(len(prem)) < li) & (kinds == o.lkind[i])
        if duty:
            keep &= dates >= duty[-1]
        p = np.r_[prem[keep & np.isfinite(prem)], last]
        if len(p) < 5:
            continue
        wt = 0.5 ** (np.arange(len(p) - 1, -1, -1) / half_life)
        out[i] = float(np.dot(wt, p) / wt.sum()) - last
    return out


def c_premium(o: Origins, p4: Arr, spec: dict[str, Any], min_n: int = BETA_MIN_N) -> Arr:
    p = pull_feature(o, spec["half_life_fixes"])
    c = p4.copy()
    for i in range(o.n):
        s = o.res_fix[i][-spec["window"] :]
        if len(s) < min_n:
            continue
        x = np.column_stack([o.wpre[s], p[s]])
        b, k = np.linalg.lstsq(x, o.y[s], rcond=None)[0]
        c[i] = min(max(b, 0.0), BETA_MAX) * o.wpre[i] + min(max(k, 0.0), 1.0) * p[i]
    return c


def c_state(o: Origins, p4: Arr, spec: dict[str, Any], min_n: int = BETA_MIN_N) -> Arr:
    z_all = np.column_stack([o.state[k] for k in spec["states"]])
    c = p4.copy()
    for i in range(o.n):
        s = o.res_fix[i][-240:]
        if len(s) < min_n:
            continue
        mean = z_all[s].mean(axis=0)
        z = o.wpre[s, None] * (z_all[s] - mean)
        rms = np.sqrt((z**2).mean(axis=0))
        ok = rms > 0
        rms = np.where(ok, rms, 1.0)
        x = np.column_stack([o.wpre[s], np.where(ok, z / rms, 0.0)])
        pen = np.diag(np.r_[0.0, np.full(z.shape[1], spec["lambda"] * len(s))])
        g = np.linalg.lstsq(x.T @ x + pen, x.T @ o.y[s], rcond=None)[0]
        zi = np.where(ok, o.wpre[i] * (z_all[i] - mean) / rms, 0.0)
        c[i] = min(max(float(g[0]), 0.0), BETA_MAX) * o.wpre[i] + float(np.dot(g[1:], zi))
    return c


def c_rupee(o: Origins, p4: Arr, spec: dict[str, Any]) -> Arr:
    mode = spec["mode"]
    if mode == "gold_only":
        return p4_centre(o, o.xg)
    if mode == "median3":
        return p4_centre(o, o.xg + o.xr3)
    c = p4.copy()
    for i in range(o.n):
        s = o.res_fix[i][-P4_WINDOW:]
        if len(s) < BETA_MIN_N:
            continue
        b = np.linalg.lstsq(np.column_stack([o.xg[s], o.xr[s]]), o.y[s], rcond=None)[0]
        b = np.clip(b, 0.0, BETA_MAX)
        c[i] = float(b[0] * o.xg[i] + b[1] * o.xr[i])
    return c


def simplex(k: int) -> Arr:
    return np.array([v for v in itertools.product(range(11), repeat=k) if sum(v) == 10]) / 10.0


def c_combination(o: Origins, p4: Arr, spec: dict[str, Any]) -> Arr:
    with_p3 = np.isfinite(o.p3)
    c = p4.copy()
    for group in (True, False):
        member = (with_p3 == group) & np.isfinite(p4)
        cols = [np.zeros(o.n), 0.5 * o.wpre, p4] + ([o.p3] if group else [])
        f = np.column_stack(cols)
        grid = simplex(len(cols))
        eq = np.full(len(cols), 1.0 / len(cols))
        for i in np.flatnonzero(member):
            s = o.resolved[i]
            s = s[member[s]][-spec["window"] :]
            best = eq
            if len(s) >= 20:
                best = grid[int(np.argmin(np.abs(f[s] @ grid.T - o.y[s, None]).mean(axis=0)))]
            wt = (1 - spec["shrink"]) * best + spec["shrink"] * eq
            c[i] = float(f[i] @ wt)
    return c


def c_gap(o: Origins, p4: Arr, spec: dict[str, Any]) -> Arr:
    x = o.wpre[:, None] if spec["parts"] == "one" else np.column_stack([o.x1, o.wpre - o.x1])
    e = o.y - p4
    c = p4.copy()
    for i in np.flatnonzero(o.gap & np.isfinite(p4)):
        s = o.resolved[i]
        s = s[o.gap[s] & np.isfinite(e[s])][-120:]
        if len(s) < 12:
            continue
        xs = x[s]
        pen = np.diag(spec["n0"] * np.maximum((xs**2).mean(axis=0), 1e-12))
        c[i] += float(x[i] @ np.linalg.solve(xs.T @ xs + pen, xs.T @ e[s]))
    return c


def c_slope(
    o: Origins, p4: Arr, spec: dict[str, Any], x: Arr | None = None, p: Arr | None = None
) -> Arr:
    x = o.wpre if x is None else x
    by_slot = spec["group"] == "fix_slot"
    c = p4.copy()
    for i in range(o.n):
        s = (o.res_slot if by_slot else o.res_fix)[i][-spec["window"] :]
        if len(s) < (20 if by_slot else BETA_MIN_N):
            continue
        b = slope(x[s], o.y[s], spec["loss"])
        c[i] = b * x[i]
        if p is not None:
            c[i] += slope(p[s], o.y[s] - b * x[s], spec["loss"], 1.0) * p[i]
    return c


def c_gold(o: Origins, p4: Arr, spec: dict[str, Any]) -> Arr:
    g = o.xp if spec["mode"] == "paxg" else 0.5 * (o.xp + o.xg)
    return p4_centre(o, np.where(np.isfinite(g), g, o.xg) + o.xr)


def c_together(o: Origins, p4: Arr, spec: dict[str, Any], chosen: dict[str, Any]) -> Arr:
    parts = spec["parts"]
    anchors = chosen["fix_time"] if "fix_time" in parts else None
    x = x_fix_time(o, anchors) if anchors else None
    p = (
        pull_feature(o, chosen["premium_pull"]["half_life_fixes"], anchors)
        if "premium_pull" in parts
        else None
    )
    return c_slope(o, p4, chosen["robust_beta"] if "robust_beta" in parts else P4_SLOPE, x, p)


def centre(o: Origins, p4: Arr, name: str, spec: dict[str, Any], chosen: dict[str, Any]) -> Arr:
    if name == "fix_time":
        c = p4_centre(o, x_fix_time(o, spec))
        return np.where(np.isfinite(c), c, p4)
    if name == "together":
        return c_together(o, p4, spec, chosen)
    fn = {
        "premium_pull": c_premium,
        "state_beta": c_state,
        "rupee": c_rupee,
        "combination": c_combination,
        "gap_days": c_gap,
        "robust_beta": c_slope,
        "gold_input": c_gold,
    }[name]
    return fn(o, p4, spec)


# ---------------------------------------------------------------- ranges


def rank_q(z: Arr, level: float) -> float:
    zs = np.sort(z)
    return float(zs[min(len(zs), max(1, math.ceil(level * (len(zs) + 1)))) - 1])


def h_adaptive(o: Origins, e: Arr, scale: Arr, spec: dict[str, Any]) -> Arr:
    half = np.full(o.n, np.nan)
    ok = np.isfinite(e) & np.isfinite(o.sr2)
    z = np.abs(e) / scale
    for b in np.unique(o.bucket):
        idx = np.flatnonzero(o.bucket == b)
        level, done = ALPHA, 0
        order = idx[
            np.lexsort((o.t[idx], o.ft[idx]))
        ]  # the order in which the bucket's targets resolve
        for i in idx:
            while done < len(order) and o.ft[order[done]] <= o.t[i]:
                j = order[done]
                if np.isfinite(half[j]) and np.isfinite(e[j]):
                    miss = float(abs(e[j]) > half[j])
                    level = min(max(level + spec["gamma"] * (ALPHA - miss), 0.02), 0.5)
                done += 1
            s = o.res_bucket[i]
            s = s[ok[s]][-spec["window"] :]
            if ok[i] and len(s) >= CONF_MIN:
                half[i] = rank_q(z[s], 1 - level) * scale[i]
    return half


def h_quantile(o: Origins, e: Arr, fallback: Arr, spec: dict[str, Any], mask: Arr) -> Arr:
    from sklearn.linear_model import QuantileRegressor

    unit = o.slow * np.sqrt(o.hours)
    x = np.column_stack(
        [
            np.log(o.hours),
            np.log(o.fast / o.slow),
            np.log(o.gvz / o.slow),
            np.log1p(np.sqrt(o.sr2) / unit),
        ]
    )
    ok = np.isfinite(x).all(axis=1) & np.isfinite(e)
    raw = np.full(o.n, np.nan)
    for i in np.flatnonzero(ok):
        s = o.resolved[i]
        s = s[ok[s]][-spec["window"] :]
        if len(s) < 150:
            continue
        m = QuantileRegressor(quantile=NOMINAL, alpha=0.0, solver="highs")
        m.fit(x[s], np.abs(e[s]) / unit[s])
        raw[i] = max(float(m.predict(x[i : i + 1])[0]), 1e-6) * unit[i]
    half = raw.copy()
    if spec["recentre"]:
        for i in np.flatnonzero(np.isfinite(raw)):
            s = o.res_bucket[i]
            s = s[np.isfinite(raw[s])][-CONF_WINDOW:]
            if len(s) >= CONF_MIN:
                half[i] = rank_q(np.abs(e[s]) / raw[s], NOMINAL) * raw[i]
    return np.where(np.isfinite(half), half, np.where(mask, fallback, np.nan))


def half_width(o: Origins, b: dict[str, Arr], name: str, spec: dict[str, Any]) -> Arr:
    if name == "adaptive_conformal":
        scale = np.sqrt(o.sig**2 * o.hours + (o.sr2 if spec["scale"] == "R4" else 0.0))
        return h_adaptive(o, b["e"], scale, spec)
    return h_quantile(o, b["e"], b["R4"], spec, b["scored"].astype(bool))


# ---------------------------------------------------------------- scoring


def dm_one_sided(d: Arr) -> dict[str, float]:
    """ADR 080-082's test on d = loss(baseline) - loss(candidate); p = 1 under MIN_FIXES values."""
    from scipy import stats

    n = len(d)
    if n < MIN_FIXES or not np.any(d != d[0]):
        return {"n": n, "stat": float("nan"), "p": 1.0}
    lag = math.floor(4 * (n / 100) ** (2 / 9))
    u = d - d.mean()
    lrv = float(np.dot(u, u) / n)
    for j in range(1, lag + 1):
        lrv += 2 * (1 - j / (lag + 1)) * float(np.dot(u[j:], u[:-j]) / n)
    if lrv <= 0:
        return {"n": n, "stat": float("nan"), "p": 1.0}
    stat = float(d.mean() / math.sqrt(lrv / n)) * math.sqrt((n - 1) / n)
    return {"n": n, "stat": stat, "p": float(1 - stats.t.cdf(stat, n - 1)), "lag": lag}


def boot_ci(d: Arr, b: int = 10_000, block: int = 5) -> list[float]:
    n = len(d)
    if n < MIN_FIXES:
        return [float("nan"), float("nan")]
    rng = np.random.default_rng(RULE["seed"])
    starts = rng.integers(0, n, size=(b, math.ceil(n / block)))
    ix = ((starts[:, :, None] + np.arange(block)) % n).reshape(b, -1)[:, :n]
    m = d[ix].mean(axis=1)
    return [float(np.quantile(m, 0.025)), float(np.quantile(m, 0.975))]


def per_fix(o: Origins, v: Arr, mask: Arr) -> Arr:
    """v averaged over a target fix's issue times, fixes in time order."""
    s = np.flatnonzero(mask)
    _, inv = np.unique(o.ft[s], return_inverse=True)
    return np.bincount(inv, v[s]) / np.bincount(inv)


def compare(o: Origins, base: Arr, cand: Arr, mask: Arr) -> dict[str, Any]:
    if not mask.any():
        return {"n_fixes": 0, "n_origins": 0, "p": 1.0}
    lb, lc = per_fix(o, base, mask), per_fix(o, cand, mask)
    d = lb - lc
    t = dm_one_sided(d)
    return {
        "n_fixes": len(d),
        "n_origins": int(mask.sum()),
        "baseline": float(lb.mean()),
        "candidate": float(lc.mean()),
        "gain": float(d.mean()),
        "gain_pct": 100 * float(d.mean() / lb.mean()),
        "ci95": boot_ci(d),
        "stat": t["stat"],
        "p": t["p"],
    }


def abs_err(o: Origins, c: Arr) -> Arr:
    return np.abs(o.pl * np.exp(c) - o.pf)


def winkler(e: Arr, half: Arr) -> Arr:
    return 1e4 * (2 * half + (2 / ALPHA) * np.maximum(np.abs(e) - half, 0.0))


def splits(o: Origins, mask: Arr) -> dict[str, Arr]:
    out: dict[str, Arr] = {}
    for b in ("[1,3]", "(3,6]", "(6,10]", "(10,14]"):
        out[f"hours {b}"] = mask & (o.bucket == b)
    for f in ("AM", "PM"):
        out[f"target {f}"] = mask & (o.fix == f)
        for s in range(4):
            out[f"window {f} slot {s}"] = mask & (o.fix == f) & (o.slot == s)
    out["after a gap"] = mask & o.gap
    out["no gap"] = mask & ~o.gap
    month = np.array([datetime.fromtimestamp(x, UTC).strftime("%Y-%m") for x in o.ft])
    for m in np.unique(month[mask]):
        out[f"month {m}"] = mask & (month == m)
    return out


def baselines(o: Origins) -> dict[str, Arr]:
    """P4, E3c, R4 and R4c exactly as ADR 081 scores them; ``scored`` marks the registered sample."""
    p4 = p4_centre(o)
    e = o.y - p4
    b = {
        "P4": p4,
        "e": e,
        "E3c": np.full(o.n, np.nan),
        "R4": np.full(o.n, np.nan),
        "scored": np.zeros(o.n),
    }
    at = {(r["t"], r["ft"]): i for i, r in enumerate(o.rows)}
    for r in ap.score(o.rows):
        i = at[(r["t"], r["ft"])]
        if abs(r["e"] - e[i]) > 1e-9:
            raise ValueError("P4 here differs from ADR 081's")
        b["E3c"][i], b["R4"][i], b["scored"][i] = r["wE"], r["wR"], 1.0
    b["R4c"] = b["R4"] * np.array([K_R4C[str(f)] for f in o.fix])
    return b


def grid_of(name: str, block: str) -> list[dict[str, Any]]:
    g = RULE[block][name]["grid"]
    return [dict(zip(g, v, strict=True)) for v in itertools.product(*g.values())]


def sample_of(o: Origins, name: str, mask: Arr) -> Arr:
    return mask & o.gap if name == "gap_days" else mask


def range_cell(o: Origins, e: Arr, half: Arr, mask: Arr) -> dict[str, Any]:
    if not mask.any():
        return {"n_fixes": 0}
    cov = per_fix(o, (np.abs(e) <= half).astype(float), mask)
    lo, hi = wilson(float(cov.mean()) * len(cov), len(cov))
    return {
        "n_fixes": len(cov),
        "n_origins": int(mask.sum()),
        "coverage": float(cov.mean()),
        "wilson": [lo, hi],
        "width_per_10k": 1e4 * float(per_fix(o, 2 * half, mask).mean()),
        "winkler_per_10k": float(per_fix(o, winkler(e, half), mask).mean()),
    }


def design(o: Origins) -> dict[str, Any]:
    b = baselines(o)
    mask = b["scored"].astype(bool)
    e4 = abs_err(o, b["P4"])
    chosen: dict[str, Any] = {}
    out: dict[str, Any] = {
        "origins": int(mask.sum()),
        "fixes": len(np.unique(o.ft[mask])),
        "mae": {
            "P4": float(per_fix(o, e4, mask).mean()),
            "hold": float(per_fix(o, abs_err(o, np.zeros(o.n)), mask).mean()),
            "beta_0.5": float(per_fix(o, abs_err(o, 0.5 * o.wpre), mask).mean()),
        },
        "points": {},
        "ranges": {
            "baselines": {m: range_cell(o, b["e"], b[m], mask) for m in ("E3c", "R4", "R4c")}
        },
        "selection": {"rule_sha256": rule_hash(), "points": {}, "ranges": {}},
    }
    for name in POINTS:
        m = sample_of(o, name, mask)
        rows = []
        for spec in grid_of(name, "points"):
            r = compare(o, e4, abs_err(o, centre(o, b["P4"], name, spec, chosen)), m)
            rows.append({"spec": spec, **r})
        best = min(rows, key=lambda r: r.get("candidate", math.inf))
        chosen[name] = best["spec"]
        out["points"][name] = rows
        out["selection"]["points"][name] = {
            "spec": best["spec"],
            "dropped": not best.get("gain", 0.0) > 0,
        }
    ref = min(out["ranges"]["baselines"][m]["winkler_per_10k"] for m in ("E3c", "R4c"))
    for name in RANGES:
        rows = [
            {"spec": s, **range_cell(o, b["e"], half_width(o, b, name, s), mask)}
            for s in grid_of(name, "ranges")
        ]
        good = [r for r in rows if 0.72 <= r["coverage"] <= 0.88]
        best = min(good or rows, key=lambda r: r["winkler_per_10k"])
        out["ranges"][name] = rows
        out["selection"]["ranges"][name] = {
            "spec": best["spec"],
            "dropped": not good or not best["winkler_per_10k"] < ref,
        }
    return out


def holdout(o: Origins, sel: dict[str, Any]) -> dict[str, Any]:
    if sel["rule_sha256"] != RULE_SHA256:
        raise SystemExit("the selection belongs to another rule")
    b = baselines(o)
    mask = b["scored"].astype(bool) & (o.ft >= HOLDOUT_FROM) & (o.ft < CUTOFF)
    chosen = {k: v["spec"] for k, v in sel["points"].items()}
    err = {"P4": abs_err(o, b["P4"]), "hold": abs_err(o, np.zeros(o.n)), "P3": abs_err(o, o.p3)}
    ln_p4 = 1e4 * np.abs(b["e"])
    primary: dict[str, float] = {}
    secondary: dict[str, float] = {}
    out: dict[str, Any] = {
        "origins": int(mask.sum()),
        "fixes": len(np.unique(o.ft[mask])),
        "mae": {k: float(per_fix(o, err[k], mask).mean()) for k in ("P4", "hold")},
        "points": {},
        "ranges": {
            "baselines": {m: range_cell(o, b["e"], b[m], mask) for m in ("E3c", "R4", "R4c")}
        },
    }
    for name in POINTS:
        s = sel["points"][name]
        row: dict[str, Any] = {"spec": s["spec"], "dropped": s["dropped"]}
        if s["dropped"]:
            primary[f"{name} vs P4"] = 1.0
            secondary[f"{name} vs P3"] = secondary[f"{name} vs hold"] = 1.0
        else:
            m = sample_of(o, name, mask)
            c = centre(o, b["P4"], name, s["spec"], chosen)
            ec = abs_err(o, c)
            for base in ("P4", "P3", "hold"):
                mb = m & np.isfinite(o.p3) if base == "P3" else m
                row[f"vs_{base}"] = r = compare(o, err[base], ec, mb)
                (primary if base == "P4" else secondary)[f"{name} vs {base}"] = r["p"]
            row["gain_ln_per_10k"] = compare(o, ln_p4, 1e4 * np.abs(o.y - c), m).get("gain")
            row["splits_vs_P4"] = {
                k: {
                    q: v
                    for q, v in compare(o, err["P4"], ec, sm).items()
                    if q in ("n_fixes", "baseline", "candidate", "gain", "ci95", "p")
                }
                for k, sm in splits(o, m).items()
                if sm.any()
            }
        out["points"][name] = row
    for name in RANGES:
        s = sel["ranges"][name]
        row = {"spec": s["spec"], "dropped": s["dropped"]}
        for base in ("E3c", "R4c"):
            primary[f"{name} vs {base}"] = 1.0
        if not s["dropped"]:
            half = half_width(o, b, name, s["spec"])
            row["all"] = range_cell(o, b["e"], half, mask)
            for base in ("E3c", "R4c"):
                row[f"vs_{base}"] = r = compare(
                    o, winkler(b["e"], b[base]), winkler(b["e"], half), mask
                )
                primary[f"{name} vs {base}"] = r["p"]
            row["splits"] = {
                k: {
                    "candidate": range_cell(o, b["e"], half, sm),
                    "E3c": range_cell(o, b["e"], b["E3c"], sm),
                    "R4c": range_cell(o, b["e"], b["R4c"], sm),
                }
                for k, sm in splits(o, mask).items()
                if sm.any()
            }
        out["ranges"][name] = row
    q = RULE["family"]["q"]
    every = {**primary, **secondary}
    by_all = dict(zip(every, benjamini_hochberg(list(every.values()), q), strict=True))
    by_primary = dict(zip(primary, benjamini_hochberg(list(primary.values()), q), strict=True))
    out["family"] = {
        k: {"p": p, "reject_all_31": by_all[k], "reject_primary_13": by_primary.get(k)}
        for k, p in every.items()
    }
    winners = []
    for name in POINTS:
        k, r = f"{name} vs P4", out["points"][name]
        below = all(r.get(f"vs_{x}", {}).get("gain", 0.0) > 0 for x in ("P3", "hold"))
        if by_all[k] and by_primary[k] and below:
            winners.append(name)
    for name in RANGES:
        r = out["ranges"][name]
        if r["dropped"]:
            continue
        cell = r["all"]
        ref = out["ranges"]["baselines"]["R4c"]["width_per_10k"]
        ks = [f"{name} vs {x}" for x in ("E3c", "R4c")]
        if (
            all(by_all[k] and by_primary[k] for k in ks)
            and 0.72 <= cell["coverage"] <= 0.88
            and cell["wilson"][0] <= NOMINAL <= cell["wilson"][1]
            and cell["width_per_10k"] <= 1.10 * ref
        ):
            winners.append(name)
    out["winners"] = winners
    return out


# ---------------------------------------------------------------- exploratory


def fix_scan(
    events: list, known: Arr, logp: Arr, offsets_min: list[int], stale_s: float
) -> dict[str, Any]:
    """Same-kind consecutive fixes: how well the world move between the two times ``m`` minutes before
    publication explains the move of the rate (mean absolute gap, per 10,000)."""
    out: dict[str, Any] = {}
    for kind in ("am", "pm"):
        ev = [e for e in events if e[1] == kind]

        def at(t: float) -> float:
            j = int(np.searchsorted(known, t, side="right")) - 1
            return float(logp[j]) if j >= 0 and t - known[j] <= stale_s else math.nan

        tab = np.array(
            [
                [
                    math.log(b[3] / a[3])
                    - at(b[0].timestamp() - 60 * m)
                    + at(a[0].timestamp() - 60 * m)
                    for m in offsets_min
                ]
                for a, b in itertools.pairwise(ev)
                if (b[2] - a[2]).days <= 4
            ]
        ).reshape(-1, len(offsets_min))
        tab = np.abs(tab[np.isfinite(tab).all(axis=1)])
        if len(tab) < 10:
            out[kind] = {"n": len(tab)}
            continue
        rng = np.random.default_rng(RULE["seed"])
        pick = [
            offsets_min[int(np.argmin(tab[rng.integers(0, len(tab), len(tab))].mean(axis=0)))]
            for _ in range(2000)
        ]
        out[kind] = {
            "n": len(tab),
            "mean_abs_gap_per_10k": {
                str(m): 1e4 * float(v) for m, v in zip(offsets_min, tab.mean(axis=0), strict=True)
            },
            "best_minutes_before": offsets_min[int(np.argmin(tab.mean(axis=0)))],
            "best_ci95": [float(np.quantile(pick, 0.025)), float(np.quantile(pick, 0.975))],
        }
    return out


def silver(w: World) -> dict[str, Any]:
    """Candidates 1-3 on IBJA's published afternoon silver rates; walk-forward, at least 20 resolved pairs."""
    o = Origins(w)
    if o.n == 0:
        return {"rates": len(w.events), "origins": 0}
    base = p4_centre(o, min_n=20)
    mask = np.isfinite(base)
    out: dict[str, Any] = {
        "rates": len(w.events),
        "origins": int(mask.sum()),
        "fixes": len(np.unique(o.ft[mask])),
    }
    if not mask.any():
        return out

    def pct(c: Arr) -> Arr:
        return 100 * np.abs(o.y - c)

    out["vs_hold"] = {"fitted beta": compare(o, pct(np.zeros(o.n)), pct(base), mask)}
    cands = {
        f"fix_time {k}": p4_centre(o, x_fix_time(o, {"am": 0, "pm": k}), 20)
        for k in ("mid", 1, 2, 3)
    }
    for h in (5, 20):
        cands[f"premium_pull {h}"] = c_premium(
            o, base, {"half_life_fixes": h, "window": 240}, min_n=20
        )
    cands["state_beta size"] = c_state(o, base, {"states": ["size"], "lambda": 3.0}, min_n=20)
    out["vs_fitted_beta_pct"] = {k: compare(o, pct(base), pct(c), mask) for k, c in cands.items()}
    return out


# ---------------------------------------------------------------- loading (network and decrypted data)


def _close(ticker: str, **kw: Any) -> pd.Series:  # pragma: no cover - network
    import yfinance as yf

    for _ in range(3):
        try:
            df = yf.download(ticker, progress=False, auto_adjust=False, **kw)
            if len(df):
                c = df["Close"]
                c = (c.iloc[:, 0] if hasattr(c, "columns") else c).dropna()
                c.index = pd.to_datetime(c.index, utc=True)
                return c[c > 0]
        except Exception as exc:
            print(f"download {ticker} failed: {exc}")
    raise RuntimeError(f"no data for {ticker}")


def _pair(metal: pd.Series, fx: pd.Series, bar: pd.Timedelta) -> tuple[Arr, Arr, Arr]:
    """(known-at, ln metal, ln rupee), joined like analysis_range_intraday.load_hourly."""
    al = fx.reindex(metal.index, method="ffill", tolerance=pd.Timedelta(hours=6))
    df = pd.concat([metal.rename("m"), al.rename("fx")], axis=1).dropna()
    return (
        epoch_seconds(df.index + bar),
        np.log(df["m"].to_numpy(float)),
        np.log(df["fx"].to_numpy(float)),
    )


def ecb_check(fx: pd.Series, before: float) -> dict[str, Any]:  # pragma: no cover - network
    """Yahoo's hourly rupee against the ECB's euro reference rates of about 14:10 CET (source: ECB)."""
    import io
    import urllib.request
    import zipfile

    url = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip"
    with urllib.request.urlopen(url, timeout=60) as r:
        z = zipfile.ZipFile(io.BytesIO(r.read()))
    df = pd.read_csv(z.open(z.namelist()[0]), usecols=["Date", "USD", "INR"], na_values=["N/A"])
    df = df.dropna().assign(Date=lambda d: pd.to_datetime(d["Date"])).sort_values("Date")
    hour = pd.Timedelta(hours=1)
    gaps, moves = [], []
    prev = None
    for r in df.itertuples():
        at = (r.Date + pd.Timedelta("14:10:00")).tz_localize("Europe/Berlin").tz_convert("UTC")
        if at.timestamp() >= before:
            continue
        s = fx[(fx.index + hour <= at) & (fx.index + 4 * hour >= at)]
        if s.empty:
            prev = None
            continue
        g = math.log(float(s.iloc[-1]) / (r.INR / r.USD))
        gaps.append(g)
        if prev is not None:
            moves.append(g - prev)
        prev = g
    a, m = np.array(gaps), np.array(moves)
    return {
        "n": len(a),
        "mean_gap_per_10k": 1e4 * float(a.mean()),
        "mean_abs_gap_per_10k": 1e4 * float(np.abs(a).mean()),
        "mean_abs_change_of_gap_per_10k": 1e4 * float(np.abs(m).mean()),
        "source": "ECB euro foreign exchange reference rates (cross rate computed here); Yahoo INR=X",
    }


def shard(stage: str) -> dict[str, Any]:  # pragma: no cover - needs decrypted data and network
    from ml import nextfix as nf
    from ml.duty_schedule import get_duty_change_dates
    from ml.macro import load_macro_features
    from scripts.analysis_point_models import daily_arm

    before = DESIGN_END if stage == "design" else CUTOFF
    last_day = pd.Timestamp(before, unit="s")
    full = nf.load_ibja_full()
    full = full[full["date"] < last_day].reset_index(drop=True)
    glob = nf.global_series(load_macro_features())
    glob = glob[glob.index < last_day]
    hour = pd.Timedelta(hours=1)
    gc = _close("GC=F", period="730d", interval="1h")
    fx = _close("USDINR=X", period="730d", interval="1h")
    pax = _close("PAXG-USD", period="730d", interval="1h")
    gvz = _close("^GVZ", period="max", interval="1d")
    known, lg, lr = _pair(gc, fx, hour)
    gvz_ts = epoch_seconds(gvz.index.normalize() + pd.Timedelta(hours=22))
    w = World(
        nf.fix_events(full),
        known,
        lg,
        lr,
        gvz_ts,
        gvz.to_numpy(float) / 100.0,
        (epoch_seconds(pax.index + hour), np.log(pax.to_numpy(float))),
        get_duty_change_dates(),
    ).cut(before)
    o = Origins(w)
    daily = daily_arm(nf.build_pairs(full.dropna(subset=["pm"]).reset_index(drop=True), glob))
    o.set_p3(daily)
    print(f"{stage}: {len(w.events)} fixes, {len(w.known)} bars, {o.n} origins")
    res: dict[str, Any] = {
        "stage": stage,
        "rule_sha256": rule_hash(),
        "data": {
            "fixes": len(w.events),
            "bars": len(w.known),
            "first_bar_known": datetime.fromtimestamp(w.known[0], UTC).isoformat(),
            "last_bar_known": datetime.fromtimestamp(w.known[-1], UTC).isoformat(),
            "last_fix": w.events[-1][0].isoformat(),
            "origins_built": o.n,
            "origins_with_p3": int(np.isfinite(o.p3).sum()),
            "origins_with_paxg": int(np.isfinite(o.xp).sum()),
            "origins_after_a_gap": int(o.gap.sum()),
            "duty_changes_in_span": [d for d in w.duty if d >= ap.pd_ts_key(w.events[0][2])],
        },
    }
    if stage == "design":
        res["result"] = design(o)
    else:
        res["result"] = holdout(o, json.loads(SELECTION.read_text(encoding="utf-8")))
    extra: dict[str, Any] = {}
    res["exploratory"] = extra

    def attempt(name: str, fn: Any) -> None:
        try:
            extra[name] = fn()
        except Exception as exc:  # one failed side check must not lose the registered result
            extra[name] = {"error": f"{type(exc).__name__}: {exc}"[:300]}

    attempt(
        "fix_time_hourly",
        lambda: fix_scan(
            w.events, w.known, w.logp, [30 + 60 * k for k in range(-1, 7)], 3 * 3600.0
        ),
    )
    attempt("rupee_vs_ecb", lambda: ecb_check(fx, before))
    if stage == "holdout":

        def five() -> dict[str, Any]:
            k5, g5, r5 = _pair(
                _close("GC=F", period="60d", interval="5m"),
                _close("USDINR=X", period="60d", interval="5m"),
                pd.Timedelta(minutes=5),
            )
            keep = k5 < CUTOFF
            ev = [e for e in w.events if e[0].timestamp() > k5[0] + 86400]
            return fix_scan(ev, k5[keep], (g5 + r5)[keep], list(range(0, 181, 5)), 1200.0)

        def silver_run() -> dict[str, Any]:
            rows = json.loads((ROOT / "data" / "silver_history.json").read_text(encoding="utf-8"))
            full_s = pd.DataFrame(
                [{"date": pd.Timestamp(d), "am": math.nan, "pm": float(v)} for d, v in rows["rows"]]
            )
            ks, gs, rs = _pair(_close("SI=F", period="730d", interval="1h"), fx, hour)
            ws = World(nf.fix_events(full_s), ks, gs, rs, gvz_ts, gvz.to_numpy(float) / 100.0)
            return silver(ws.cut(CUTOFF))

        attempt("fix_time_5min", five)
        attempt("silver", silver_run)
    return res


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--shard", choices=("design", "holdout"))
    p.add_argument("--aggregate", type=Path)
    p.add_argument("--out", type=Path)
    a = p.parse_args(argv)
    if rule_hash() != RULE_SHA256:
        raise SystemExit("the ADR 089 rule no longer hashes to its registered value")
    if a.shard:
        if (a.shard == "holdout") != SELECTION.exists() or HOLDOUT.exists():
            raise SystemExit("this stage may not run now")
        a.out.mkdir(parents=True, exist_ok=True)
        text = json.dumps(shard(a.shard), indent=1, default=str)
        (a.out / f"{a.shard}.json").write_text(text + "\n", encoding="utf-8")
        return 0
    if a.aggregate:
        files = sorted(a.aggregate.glob("*.json"))
        if len(files) != 1:
            raise SystemExit(f"expected one shard file, found {[f.name for f in files]}")
        rep = json.loads(files[0].read_text(encoding="utf-8"))
        rep["provenance"] = {
            "run_id": os.environ.get("GITHUB_RUN_ID"),
            "sha": os.environ.get("GITHUB_SHA"),
            "adr": "089",
            "script": "scripts/analysis_research_089.py",
        }
        a.out.write_text(json.dumps(rep, indent=1) + "\n", encoding="utf-8")
        return 0
    p.error("one of --list-shards, --shard, --aggregate")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
