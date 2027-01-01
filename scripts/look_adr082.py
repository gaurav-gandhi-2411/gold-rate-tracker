"""ADR 082's looks: the two bands (E3c, R4c) and P4, read as Interpretations 1 and 2 (GG, 2026-12-20).

Each look runs once. The runner takes it (``adr082-look.yml``, ``scripts/adr082_look_run.py``), because only
a workflow can read the encrypted record. Each refuses to
score anything before its registered number of paired days, and counts those days without reading a
price.

    python scripts/look_adr082.py --look bands --record data/adr082_shadow.json --out reports/adr082_band_look.json
    python scripts/look_adr082.py --look p4 --record data/adr082_shadow.json --out reports/adr082_p4_look.json

What it computes (ADR 082 "Promotion" + "Interpretation 1"):
- Paired entries: non-void, resolved entries whose target is a PM fix that has a live (not retro) P3
  fold. AM-target entries have no live band and are not in the band test.
- Coverage: the mean of the entry hits. The Wilson 95% interval uses n = distinct target fixes and
  k = coverage x n.
- Width: the mean of 2 x half-width over the paired entries, against the mean width of the live P3 fold
  band (one per target, the same at every slot), both in ln-price units (ADR 081). Passes at <= 1.10.
  The after-close-only ratio (PM slot 0) is reported, informational only.
- Winkler (alpha 0.2, ln-price): the band's mean must be strictly lower than the live band's, and the
  one-sided HLN-corrected Diebold-Mariano test (Interpretation 2) on the per-fix mean loss
  differential, n = distinct target fixes, must give p < 0.025 (Bonferroni over the 2 bands).
- If both bands pass, the lower mean Winkler wins; never both.
- One look: only targets up to the look day count, the first day with enough paired fixes
  (``cutoff_day``, from counts alone). A run on a later day gives the same answer unless an earlier
  target was resolved only in between; the first run that finds enough days is the look.

The P4 look (ADR 082 "Interpretation 2"): P4 replaces only the point forecast, per window.
- Each entry belongs to the ml.nextfix window that holds at its issue slot. after_us_close is compared
  with P3's live fold for the same PM fix; after_morning_rate with the hourly model (beta 0.5).
  AM-target entries and after_afternoon_rate have no comparable live model on this registration.
- Loss: absolute ln-price error, averaged within each target fix. The same one-sided HLN DM per
  window, Benjamini-Hochberg at q 0.05 across the tested windows, at least 60 paired fixes in each
  (Interpretation 6; it was 20).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

ROOT = Path(__file__).resolve().parent.parent
RECORD_DEFAULT = ROOT / "data" / "adr082_shadow.json"
RULE_SHA256 = "ebe26ed3c7f272f09c8b4f7a963a65ee7ab818fa848e68ccb7fe53a127efa682"
INTERPRETATION_1_SHA256 = "ffb9bb89b1dcddc0c0580c606535b8b289817b4c1adc01bc69d0818c4b835a20"

BAND_DAYS_NEEDED = 15
COVERAGE_RANGE = (0.72, 0.88)
NOMINAL = 0.80
WIDTH_MAX_RATIO = 1.10
ALPHA = 0.2  # Winkler alpha: 80% band
DM_P_MAX = 0.025  # 0.05 one-sided, Bonferroni over the 2 bands
BANDS = {"E3c": "half_e3c", "R4c": "half_r4c"}

INTERPRETATION_2_SHA256 = "1aa9c560ad475251c6641b9de9485aec80b0e355b79b35af37a260c3de4e1c5a"
INTERPRETATION_6_SHA256 = "36ea73316f2545939e0684514ae14d77c034b24b7a6d2379ff28768369fbac8e"
P4_DAYS_NEEDED = 60  # per tested window (Interpretation 6, GG 2027-01-01; Interpretation 2 had 20)
BH_Q = 0.05  # Benjamini-Hochberg level across the windows (ADR 081's level)
HOURLY_BETA = 0.5  # ADR 083's live hourly model
US_CLOSE_UTC = (22, 15)  # ml.nextfix.US_CLOSE_UTC; a test pins the copies
AM_PUBLISH_HHMM = "06:30"  # ml.nextfix.IBJA_AM_PUBLISH_UTC, the clock of every AM fix event
P4_WINDOWS = ("after_us_close", "after_morning_rate")  # the windows ADR 082 entries can test


class TooEarlyError(Exception):
    """Raised when the look is attempted before the registered number of paired days."""


def cutoff_day(days: list[set[str]], need: int) -> str | None:
    """The look day: the first target day by which every group has ``need`` distinct paired fixes.

    Counts alone decide it (Interpretation 2, point 5). None while any group is short."""
    if any(len(d) < need for d in days):
        return None
    return max(sorted(d)[need - 1] for d in days)


def live_band_by_target(folds: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """Live P3 fold band per target PM fix day (d1), rebuilt walk-forward exactly as ADR 081 did.

    Retro folds feed the conformal history; only live (not retro) folds pair."""
    from scripts.analysis_range_diagnosis import walk_forward_rows

    by_d0 = {str(f["d0"]): f for f in folds}
    out: dict[str, dict[str, float]] = {}
    for r in walk_forward_rows(folds):
        f = by_d0[str(r["d0"])]
        if f.get("retro") is True or not f.get("d1"):
            continue
        pred = math.exp(f["ret"]) - 1.0
        half = float(r["half"])
        out[str(f["d1"])[:10]] = {
            "pm0": float(f["pm0"]),
            "lo": math.log(max(1.0 + pred - half, 1e-9)),
            "hi": math.log(1.0 + pred + half),
        }
    return out


def paired_entries(rec: dict[str, Any], live: dict[str, dict[str, float]]) -> list[dict[str, Any]]:
    return [
        e
        for e in rec.get("entries", [])
        if e["kind"] == "PM"
        and not e["void"]
        and e["target"] is not None
        and e["target_date"] in live
    ]


def _winkler(lo: float, hi: float, y: float) -> float:
    return (hi - lo) + (2.0 / ALPHA) * (max(lo - y, 0.0) + max(y - hi, 0.0))


def wilson(k: float, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval; k may be fractional (coverage x distinct fixes, Interpretation 1)."""
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def dm_one_sided(d: np.ndarray, max_h: int = 1) -> dict[str, float]:
    """The HLN-corrected DM of ADR 082 Interpretation 2: the ADR 081 test spec with no minimum n.

    d = loss(live) - loss(challenger), one value per target fix (so n = distinct target fixes);
    positive favours the challenger. Newey-West (Bartlett) long-run variance,
    lag floor(4 (n/100)^(2/9)), Harvey-Leybourne-Newbold correction, Student t with n-1 df.
    Identical to scripts/analysis_range_methods.hac_dm for n >= 30 (a test pins it)."""
    from scipy import stats

    d = np.asarray(d, float)
    d = d[np.isfinite(d)]
    n = len(d)
    if n < 3:
        return {"n": n, "stat": float("nan"), "p": float("nan"), "mean_diff": float("nan")}
    lag = math.floor(4 * (n / 100) ** (2 / 9))
    dm = d - d.mean()
    lrv = float(np.dot(dm, dm) / n)
    for j in range(1, lag + 1):
        lrv += 2 * (1 - j / (lag + 1)) * float(np.dot(dm[j:], dm[:-j]) / n)
    if lrv <= 0:
        return {"n": n, "stat": float("nan"), "p": float("nan"), "mean_diff": float(d.mean())}
    stat = float(d.mean() / math.sqrt(lrv / n))
    stat *= math.sqrt((n + 1 - 2 * max_h + max_h * (max_h - 1) / n) / n)
    p = float(1 - stats.t.cdf(stat, n - 1))
    return {"n": n, "stat": stat, "p": p, "mean_diff": float(d.mean()), "lag": lag}


def score_rows(
    entries: list[dict[str, Any]], live: dict[str, dict[str, float]]
) -> list[dict[str, Any]]:
    rows = []
    for e in entries:
        lb = live[e["target_date"]]
        y = math.log(e["target"] / lb["pm0"])  # Y = ln(pF / pm0), the live fold's own target
        err = math.log(e["target"] / e["last_fix"]) - e["centre_logret"]
        row: dict[str, Any] = {
            "target_date": e["target_date"],
            "slot": e["slot"],
            "w_live": lb["hi"] - lb["lo"],
            "hit_live": lb["lo"] <= y <= lb["hi"],
            "wk_live": _winkler(lb["lo"], lb["hi"], y),
        }
        for name, key in BANDS.items():
            h = float(e[key])
            row[f"w_{name}"] = 2 * h
            row[f"hit_{name}"] = abs(err) <= h
            row[f"wk_{name}"] = _winkler(-h, h, err)
        rows.append(row)
    return rows


def _per_fix_mean(rows: list[dict[str, Any]], key: str) -> np.ndarray:
    groups: dict[str, list[float]] = {}
    for r in rows:
        groups.setdefault(r["target_date"], []).append(r[key])
    return np.array([float(np.mean(groups[k])) for k in sorted(groups)])


def band_look(rec: dict[str, Any], folds: list[dict[str, Any]]) -> dict[str, Any]:
    if rec.get("rule_sha256") != RULE_SHA256:
        raise ValueError("not an ADR 082 record for the registered rule hash")
    live = live_band_by_target(folds)
    entries = paired_entries(rec, live)
    n_fix = len({e["target_date"] for e in entries})
    last = cutoff_day([{e["target_date"] for e in entries}], BAND_DAYS_NEEDED)
    if last is None:  # counted before any price is read
        raise TooEarlyError(f"{n_fix} paired days; the look needs {BAND_DAYS_NEEDED}")
    entries = [e for e in entries if e["target_date"] <= last]
    n_fix = len({e["target_date"] for e in entries})
    rows = score_rows(entries, live)
    live_w = float(np.mean([r["w_live"] for r in rows]))
    live_wk = float(np.mean([r["wk_live"] for r in rows]))
    ac = [r for r in rows if r["slot"] == 0]
    out: dict[str, Any] = {
        "rule_sha256": RULE_SHA256,
        "interpretation_1_sha256": INTERPRETATION_1_SHA256,
        "interpretation_2_sha256": INTERPRETATION_2_SHA256,
        "paired_days": n_fix,
        "paired_entries": len(rows),
        "first_day": min(r["target_date"] for r in rows),
        "last_day": max(r["target_date"] for r in rows),
        "live": {
            "coverage": float(np.mean([r["hit_live"] for r in rows])),
            "mean_width_ln": live_w,
            "mean_winkler": live_wk,
        },
        "bands": {},
    }
    for name in BANDS:
        cov = float(np.mean([r[f"hit_{name}"] for r in rows]))
        lo, hi = wilson(cov * n_fix, n_fix)
        w = float(np.mean([r[f"w_{name}"] for r in rows]))
        wk = float(np.mean([r[f"wk_{name}"] for r in rows]))
        for r in rows:
            r[f"d_{name}"] = r["wk_live"] - r[f"wk_{name}"]
        dm = dm_one_sided(_per_fix_mean(rows, f"d_{name}"))
        ac_ratio = (
            float(np.mean([r[f"w_{name}"] for r in ac]) / np.mean([r["w_live"] for r in ac]))
            if ac
            else None
        )
        gates = {
            "coverage_in_range": COVERAGE_RANGE[0] <= cov <= COVERAGE_RANGE[1],
            "wilson_contains_0.80": lo <= NOMINAL <= hi,
            "width_ratio_le_1.10": w / live_w <= WIDTH_MAX_RATIO,
            "winkler_lower": wk < live_wk,
            "dm_p_lt_0.025": bool(dm["p"] < DM_P_MAX),  # nan compares False: fails closed
        }
        out["bands"][name] = {
            "coverage": cov,
            "wilson_n_fixes": [lo, hi],
            "mean_width_ln": w,
            "width_ratio": w / live_w,
            "width_ratio_after_close_only_informational": ac_ratio,
            "after_close_entries": len(ac),
            "mean_winkler": wk,
            "dm": dm,
            "gates": gates,
            "passes": all(gates.values()),
        }
    out["promoted"] = pick(out["bands"])
    return out


def pick(bands: dict[str, dict[str, Any]]) -> str | None:
    """At most one band: of those passing every gate, the lower mean Winkler (ADR 082 rule 4)."""
    passing = [b for b in BANDS if bands[b]["passes"]]
    return min(passing, key=lambda b: bands[b]["mean_winkler"]) if passing else None


# ── P4 (Interpretation 2) ──────────────────────────────────────────────────────────────────────────


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def window_of(e: dict[str, Any]) -> str:
    """The ml.nextfix window holding at the entry's issue slot (ml.nextfix_intraday._window).

    The latest fix's kind is read from last_fix_at: every fix event sits at its publish clock."""
    last = _ts(e["last_fix_at"])
    if last.strftime("%H:%M") == AM_PUBLISH_HHMM:
        return "after_morning_rate"
    close = last.replace(hour=US_CLOSE_UTC[0], minute=US_CLOSE_UTC[1], second=0, microsecond=0)
    return "after_us_close" if _ts(e["issued_for"]) >= close else "after_afternoon_rate"


def p4_live_point(folds: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """P3's live (not retro) after-close point per target PM fix day, ln-price: ln pm0 + ret."""
    out: dict[str, dict[str, float]] = {}
    for f in folds:
        if f.get("retro") is True or not f.get("d1"):
            continue
        out[str(f["d1"])[:10]] = {"ln_point": math.log(float(f["pm0"])) + float(f["ret"])}
    return out


def p4_rows(
    rec: dict[str, Any], p3: dict[str, dict[str, float]]
) -> dict[str, list[dict[str, Any]]]:
    """Resolved, non-void PM-target entries with a comparator, grouped by tested window.

    Reads no price: the counts that gate the look come from this function's keys and dates only;
    errors are computed later, by p4_score."""
    by: dict[str, list[dict[str, Any]]] = {w: [] for w in P4_WINDOWS}
    for e in rec.get("entries", []):
        if e["kind"] != "PM" or e["void"] or e["target"] is None:
            continue
        w = window_of(e)
        if w == "after_us_close" and e["target_date"] not in p3:
            continue  # no live P3 fold for this fix (retro or missing): nothing to compare with
        if w == "after_morning_rate" and e["last_fix_at"][:10] != e["target_date"]:
            # an AM fix of an earlier day (that day's PM missing): the live hourly model forecasts
            # that day's PM from it, not this target, so there is no comparable live forecast
            continue
        if w in by:
            by[w].append(e)
    return by


def p4_score(e: dict[str, Any], window: str, p3: dict[str, dict[str, float]]) -> dict[str, float]:
    ln_y = math.log(e["target"])
    ln_last = math.log(e["last_fix"])
    if window == "after_us_close":
        live = p3[e["target_date"]]["ln_point"]
    else:  # after_morning_rate: ml.nextfix_intraday.forecast_at's beta 0.5 forecast at the slot
        live = ln_last + HOURLY_BETA * float(e["w_pre"])
    p4 = ln_last + float(e["centre_logret"])
    return {"ae_live": abs(ln_y - live), "ae_p4": abs(ln_y - p4)}


def bh_reject(pvals: dict[str, float], q: float = BH_Q) -> dict[str, bool]:
    """Benjamini-Hochberg step-up at level q; a NaN p-value is never rejected (fails closed)."""
    finite = sorted((p, k) for k, p in pvals.items() if math.isfinite(p))
    m = len(pvals)
    cut = 0
    for i, (p, _) in enumerate(finite, start=1):
        if p <= q * i / m:
            cut = i
    keep = {k for _, k in finite[:cut]}
    return {k: k in keep for k in pvals}


def p4_look(rec: dict[str, Any], folds: list[dict[str, Any]]) -> dict[str, Any]:
    if rec.get("rule_sha256") != RULE_SHA256:
        raise ValueError("not an ADR 082 record for the registered rule hash")
    p3 = p4_live_point(folds)
    by = p4_rows(rec, p3)
    days = {w: len({e["target_date"] for e in by[w]}) for w in P4_WINDOWS}
    short = {w: n for w, n in days.items() if n < P4_DAYS_NEEDED}
    if short:  # counted before any price is read
        raise TooEarlyError(
            ", ".join(f"{w}: {n} paired days" for w, n in short.items())
            + f"; the P4 look needs {P4_DAYS_NEEDED} in every tested window"
        )
    last = cutoff_day([{e["target_date"] for e in by[w]} for w in P4_WINDOWS], P4_DAYS_NEEDED)
    assert last is not None
    by = {w: [e for e in by[w] if e["target_date"] <= last] for w in P4_WINDOWS}
    days = {w: len({e["target_date"] for e in by[w]}) for w in P4_WINDOWS}
    out: dict[str, Any] = {
        "rule_sha256": RULE_SHA256,
        "interpretation_2_sha256": INTERPRETATION_2_SHA256,
        "interpretation_6_sha256": INTERPRETATION_6_SHA256,
        "look_day": last,
        "windows": {},
        "not_testable": ["after_afternoon_rate", "AM-target entries"],
    }
    pvals: dict[str, float] = {}
    for w in P4_WINDOWS:
        rows = [{"target_date": e["target_date"], **p4_score(e, w, p3)} for e in by[w]]
        for r in rows:
            r["d"] = r["ae_live"] - r["ae_p4"]
        dm = dm_one_sided(_per_fix_mean(rows, "d"))
        pvals[w] = dm["p"]
        out["windows"][w] = {
            "comparator": "P3" if w == "after_us_close" else f"hourly beta {HOURLY_BETA}",
            "paired_days": days[w],
            "paired_entries": len(rows),
            "mae_ln_live": float(np.mean(_per_fix_mean(rows, "ae_live"))),
            "mae_ln_p4": float(np.mean(_per_fix_mean(rows, "ae_p4"))),
            "dm": dm,
        }
    rejected = bh_reject(pvals)
    for w in P4_WINDOWS:
        out["windows"][w]["bh_rejects"] = rejected[w]
    out["promoted_in"] = [w for w in P4_WINDOWS if rejected[w]]
    return out


def main(argv: list[str] | None = None) -> int:
    from ml import nextfix

    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--look", choices=("bands", "p4"), required=True)
    ap.add_argument("--record", type=Path, default=RECORD_DEFAULT)
    ap.add_argument("--folds", type=Path, default=nextfix.P3_OOS_PATH)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    rec = json.loads(args.record.read_text(encoding="utf-8"))
    look = band_look if args.look == "bands" else p4_look
    try:
        res = look(rec, nextfix.load_oos(args.folds))
    except TooEarlyError as exc:
        print(f"ADR 082 {args.look} look refused: {exc}")
        return 2
    args.out.write_text(json.dumps(res, indent=1, default=float) + "\n", encoding="utf-8")
    picked = res["promoted"] if args.look == "bands" else res["promoted_in"]
    print(f"ADR 082 {args.look} look written to {args.out}; promoted: {picked}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
