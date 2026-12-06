"""Range diagnosis of the live P3 forecast (GG 2026-12-05 phase 2, 2026-12-06 brief).

Why does the 80% range hold less often than 80%, and how much of the miss rate comes from
(a) forecasts issued late (the after-close gap), (b) the band's width, (c) bias, (d) weekend horizons?

Analysis only; runs on CI through analysis.yml (contract: --list-shards, --shard KEY --out DIR,
--aggregate DIR --out FILE). Reads the decrypted fold record data/nextfix_p3_oos.json and the public
data/run_cadence_log.jsonl, and writes DERIVED numbers only: percentages, ratios, counts. It never
writes an absolute rupee price or a raw row (ADR 060: the repository is public and IBJA rates are not
ours to republish); the report carries a markdown rendering for docs/analysis/.

Definitions (ml/nextfix.py, restated so the report is checkable):
  fold   one decision day d0: P3 predicts ln(PM fix of the next IBJA day / PM fix of d0).
  band   80% range = +/- q * vol * pm0, q = 80% quantile of |error| / (vol * pm0) over the 60 folds
         BEFORE the day (walk-forward), vol = EWMA (half-life 10 d) of past fix-to-fix log moves.
  hit    |pm1 - pm0 * exp(ret)| <= half-width. The hit column is checked against
         ml.promotion.range_hits, the definition the live monitor uses.
  late   the first check-price run at or after the US close (22:15 UTC) of d0 started more than
         LATE_MIN minutes after it, or none within 8 h (data/run_cadence_log.jsonl).

Mechanism note (stated in the report, not hidden): a fold's forecast depends on inputs known at the
US close of d0, so when the run happens does not change the stored forecast; lateness changes what
visitors saw in the gap, not the fold's error. The late-vs-timely comparison therefore tests the
brief's hypothesis directly instead of assuming it; a difference would need another explanation.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

NOMINAL = 0.80
Z95 = 1.959963984540054
CLOSE_UTC = (22, 15)  # US close in UTC, the brief's convention
LATE_MIN = 120  # a first run more than this after the close is "late"
MAX_WAIT_H = 8
MIN_GROUP = 5  # a group smaller than this is reported with n only, no rate
SHARD = "main"


def wilson(k: int, n: int, z: float = Z95) -> tuple[float, float]:
    """Wilson score interval for k of n. Pure."""
    if n <= 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def binom_two_sided(k: int, n: int, p: float = 0.5) -> float:
    """Exact two-sided binomial p-value (doubling the smaller tail), no scipy. Pure."""
    if n <= 0:
        return float("nan")

    def pmf(i: int) -> float:
        return math.comb(n, i) * (p**i) * ((1 - p) ** (n - i))

    lower = sum(pmf(i) for i in range(0, k + 1))
    upper = sum(pmf(i) for i in range(k, n + 1))
    return min(1.0, 2 * min(lower, upper))


def fisher_two_sided(a: int, b: int, c: int, d: int) -> float:
    """Fisher exact two-sided p for [[a, b], [c, d]] (sum of tables no more likely than observed). Pure."""
    n1, n2, k = a + b, c + d, a + c
    n = n1 + n2
    if min(n1, n2) == 0 or k in (0, n):
        return 1.0

    def prob(x: int) -> float:
        return math.comb(n1, x) * math.comb(n2, k - x) / math.comb(n, k)

    p_obs = prob(a)
    lo, hi = max(0, k - n2), min(n1, k)
    return min(1.0, sum(prob(x) for x in range(lo, hi + 1) if prob(x) <= p_obs * (1 + 1e-9)))


def walk_forward_rows(folds: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One row per fold that has a band (q from the folds before it). Relative numbers only. Pure.

    pm0 and pm1 never leave this function: every output field is a fraction, a ratio or a label."""
    import numpy as np
    from ml.nextfix import (
        CONFORMAL_WINDOW,
        MIN_CONFORMAL,
    )

    ordered = sorted(folds, key=lambda f: f["d0"])
    rows: list[dict[str, Any]] = []
    for i, f in enumerate(ordered):
        recent = ordered[max(0, i - CONFORMAL_WINDOW) : i]
        scores = [
            abs(g["pm1"] - g["pm0"] * math.exp(g["ret"])) / (g["vol"] * g["pm0"])
            for g in recent
            if g.get("vol", 0) > 0 and g["pm0"] > 0
        ]
        if len(scores) < MIN_CONFORMAL or not (f.get("vol", 0) > 0):
            continue
        q = float(np.quantile(scores, NOMINAL))
        half = q * f["vol"]
        pred = math.exp(f["ret"]) - 1.0
        actual = f["pm1"] / f["pm0"] - 1.0
        err = actual - pred
        nxt = ordered[i + 1]["d0"] if i + 1 < len(ordered) else None
        gap = (datetime.fromisoformat(nxt) - datetime.fromisoformat(f["d0"])).days if nxt else None
        # bias a forecaster could have known: mean signed error of the 60 folds before this one
        prior = [
            (g["pm1"] / g["pm0"] - 1.0) - (math.exp(g["ret"]) - 1.0) for g in recent if g["pm0"] > 0
        ]
        bias = float(np.mean(prior)) if prior else 0.0
        rows.append(
            {
                "d0": f["d0"],
                "weekday": datetime.fromisoformat(f["d0"]).strftime("%A"),
                "gap": gap,
                "retro": bool(f.get("retro")),
                "q": q,
                "vol": float(f["vol"]),
                "half": half,
                "err": err,
                "abs_err": abs(err),
                "hold_err": abs(actual),
                "hit": abs(err) <= half,
                "hit_bias_corrected": abs(err - bias) <= half,
                "side": "above" if err > half else ("below" if err < -half else "inside"),
                "z": abs(err) / half if half > 0 else float("nan"),
            }
        )
    return rows


def load_cadence(path: Path) -> list[datetime]:
    """UTC timestamps of check-price runs (public log). Unreadable lines are skipped and counted by caller."""
    out: list[datetime] = []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return out
    for line in text.splitlines():
        try:
            ts = json.loads(line)["timestamp"]
            out.append(datetime.fromisoformat(ts.replace("Z", "+00:00")))
        except (ValueError, KeyError, TypeError):
            continue
    return sorted(out)


def after_close_delay_min(d0: str, runs: list[datetime]) -> float | None:
    """Minutes from the US close of d0 to the first run within MAX_WAIT_H, else None. Pure."""
    day = datetime.fromisoformat(d0).replace(tzinfo=UTC)
    close = day.replace(hour=CLOSE_UTC[0], minute=CLOSE_UTC[1])
    for t in runs:
        if close <= t < close + timedelta(hours=MAX_WAIT_H):
            return (t - close).total_seconds() / 60
    return None


def group_stats(hits: list[bool]) -> dict[str, Any]:
    n, k = len(hits), sum(hits)
    if n < MIN_GROUP:
        return {"n": n, "hits": k, "rate": None, "lo": None, "hi": None}
    lo, hi = wilson(k, n)
    return {"n": n, "hits": k, "rate": k / n, "lo": lo, "hi": hi}


def diagnose(rows: list[dict[str, Any]], runs: list[datetime], since: str) -> dict[str, Any]:
    """All derived numbers for the report, from rows (walk_forward_rows) and the cadence log. Pure."""
    import numpy as np

    sel = [r for r in rows if r["d0"] >= since]
    out: dict[str, Any] = {"since": since, "n": len(sel)}
    if not sel:
        return out
    hits = [r["hit"] for r in sel]
    out["overall"] = group_stats(hits)
    miss = [r for r in sel if not r["hit"]]
    above = sum(1 for r in miss if r["side"] == "above")
    below = sum(1 for r in miss if r["side"] == "below")
    errs = np.array([r["err"] for r in sel])
    out["bias"] = {
        "misses": len(miss),
        "above": above,
        "below": below,
        "p_50_50": binom_two_sided(above, above + below) if above + below else None,
        "mean_signed_err_pct": float(errs.mean() * 100),
        "sd_err_pct": float(errs.std(ddof=1) * 100) if len(sel) > 1 else None,
        "mean_abs_err_pct": float(np.mean(np.abs(errs)) * 100),
        "mean_abs_hold_pct": float(np.mean([r["hold_err"] for r in sel]) * 100),
        "hits_if_bias_removed": group_stats([r["hit_bias_corrected"] for r in sel]),
    }
    # width: how close were the misses, and what does the band look like against the errors
    zs = sorted(r["z"] for r in miss)
    out["width"] = {
        "mean_half_pct": float(np.mean([r["half"] for r in sel]) * 100),
        "mean_abs_err_pct": float(np.mean([r["abs_err"] for r in sel]) * 100),
        "misses_within_1_25x": sum(1 for z in zs if z <= 1.25),
        "misses_within_1_5x": sum(1 for z in zs if z <= 1.5),
        "median_miss_z": float(np.median(zs)) if zs else None,
        "q_first": sel[0]["q"],
        "q_last": sel[-1]["q"],
        "q_all_mean": float(np.mean([r["q"] for r in sel])),
        # multiplier on every half-width that would have made THIS period hit exactly 80% (in-sample)
        "scale_for_80pct_in_sample": float(np.quantile([r["z"] for r in sel], NOMINAL)),
    }
    # horizon
    wk = [r for r in sel if (r["gap"] or 1) >= 3]
    wd = [r for r in sel if (r["gap"] or 1) < 3]
    out["horizon"] = {
        "weekend_or_holiday": group_stats([r["hit"] for r in wk]),
        "weekday": group_stats([r["hit"] for r in wd]),
    }
    out["horizon"]["p_equal_rates"] = _fisher(wk, wd)
    # volatility regime terciles
    vs = sorted(r["vol"] for r in sel)
    cut1, cut2 = vs[len(vs) // 3], vs[2 * len(vs) // 3]
    tiers = {"calm": [], "middle": [], "volatile": []}
    for r in sel:
        tiers["calm" if r["vol"] < cut1 else "middle" if r["vol"] < cut2 else "volatile"].append(r)
    out["regime"] = {
        k: {
            **group_stats([r["hit"] for r in v]),
            "mean_vol_pct": float(np.mean([r["vol"] for r in v]) * 100) if v else None,
            "mean_abs_err_pct": float(np.mean([r["abs_err"] for r in v]) * 100) if v else None,
        }
        for k, v in tiers.items()
    }
    # live vs re-run
    out["live_vs_retro"] = {
        "live": group_stats([r["hit"] for r in sel if not r["retro"]]),
        "retro": group_stats([r["hit"] for r in sel if r["retro"]]),
    }
    # late forecasts (live folds only: re-run folds were not issued on the day)
    live = [r for r in sel if not r["retro"]]
    cadence_from = runs[0] if runs else None
    delays = {}
    for r in live:
        d = after_close_delay_min(r["d0"], runs)
        in_log = cadence_from is not None and datetime.fromisoformat(r["d0"]).replace(
            tzinfo=UTC
        ) >= cadence_from.replace(hour=0, minute=0, second=0, microsecond=0)
        delays[r["d0"]] = (d, in_log)
    covered = [r for r in live if delays[r["d0"]][1]]
    timely = [
        r for r in covered if delays[r["d0"]][0] is not None and delays[r["d0"]][0] <= LATE_MIN
    ]
    late = [r for r in covered if delays[r["d0"]][0] is None or delays[r["d0"]][0] > LATE_MIN]
    got = sorted(delays[r["d0"]][0] for r in covered if delays[r["d0"]][0] is not None)
    out["late"] = {
        "late_minutes_threshold": LATE_MIN,
        "live_folds": len(live),
        "live_folds_with_cadence": len(covered),
        "timely": group_stats([r["hit"] for r in timely]),
        "late": group_stats([r["hit"] for r in late]),
        "late_no_run_within_8h": sum(1 for r in covered if delays[r["d0"]][0] is None),
        "median_delay_min": float(np.median(got)) if got else None,
        "worst_delay_min": float(max(got)) if got else None,
        "p_equal_rates": _fisher(late, timely),
        "late_share_of_misses": (
            sum(1 for r in late if not r["hit"]) / len([r for r in covered if not r["hit"]])
        )
        if [r for r in covered if not r["hit"]]
        else None,
        "late_share_of_folds": (len(late) / len(covered)) if covered else None,
    }
    out["latest"] = [
        {
            "d0": r["d0"],
            "day": r["weekday"][:3],
            "gap": r["gap"],
            "err_pct": r["err"] * 100,
            "half_pct": r["half"] * 100,
            "z": r["z"],
            "side": r["side"],
        }
        for r in sel[-15:]
    ]
    return out


def _fisher(a: list[dict[str, Any]], b: list[dict[str, Any]]) -> float | None:
    if len(a) < MIN_GROUP or len(b) < MIN_GROUP:
        return None
    ka, kb = sum(r["hit"] for r in a), sum(r["hit"] for r in b)
    return fisher_two_sided(ka, len(a) - ka, kb, len(b) - kb)


def parity_with_live_monitor(
    folds: list[dict[str, Any]], rows: list[dict[str, Any]]
) -> dict[str, Any]:
    """The hit column must equal ml.promotion.range_hits (the live monitor's definition). Pure."""
    from ml.promotion import range_hits

    ref = range_hits(folds)
    both = [r for r in rows if r["d0"] in ref]
    return {"compared": len(both), "mismatches": sum(1 for r in both if r["hit"] != ref[r["d0"]])}


def _pct(x: float | None, d: int = 1) -> str:
    return "n/a" if x is None or not math.isfinite(x) else f"{100 * x:.{d}f}%"


def _num(x: float | None, d: int) -> str:
    return "n/a" if x is None or not math.isfinite(x) else f"{x:.{d}f}"


def _grp(g: dict[str, Any]) -> str:
    if g["rate"] is None:
        return f"n = {g['n']} (too few to give a rate)"
    return f"{g['hits']} of {g['n']} = {_pct(g['rate'])} (Wilson 95% [{_pct(g['lo'])}, {_pct(g['hi'])}])"


def render_markdown(rep: dict[str, Any], parity: dict[str, Any], run_ref: str) -> str:
    """Markdown for docs/analysis/RANGE_DIAGNOSIS_2026-12.md from `diagnose` output. Derived numbers only."""
    if not rep.get("n"):
        return "# Range diagnosis\n\nNo folds in range.\n"
    b, w, h, late = rep["bias"], rep["width"], rep["horizon"], rep["late"]
    L = [f"# Range diagnosis, folds since {rep['since']} (derived numbers only; {run_ref})\n"]
    L.append(f"Folds with a band: {rep['n']}. The 80% range held on {_grp(rep['overall'])}.\n")
    L.append(
        f"Parity with the live monitor's definition (ml.promotion.range_hits): {parity['compared']} folds compared, {parity['mismatches']} mismatches.\n"
    )
    L.append("## 1. Late forecasts (the after-close gap)\n")
    L.append(
        f"Live folds {late['live_folds']}, of which {late['live_folds_with_cadence']} fall inside the public run log. 'Late' = first check-price run more than {late['late_minutes_threshold']} min after the 22:15 UTC close (or none within 8 h). Median delay {_num(late['median_delay_min'], 0)} min, worst {_num(late['worst_delay_min'], 0)} min, {late['late_no_run_within_8h']} days with no run within 8 h.\n"
    )
    L.append(
        f"- timely: {_grp(late['timely'])}\n- late: {_grp(late['late'])}\n- p (equal hit rates, Fisher exact) = {_num(late['p_equal_rates'], 3)}\n- late days are {_pct(late['late_share_of_folds'])} of folds and {_pct(late['late_share_of_misses'])} of misses.\n"
    )
    L.append(
        "Mechanism: the stored forecast depends on inputs known at the US close, so run time does not change a fold's error; lateness changes what visitors saw in the gap. This comparison tests that directly.\n"
    )
    L.append("## 2. Width\n")
    L.append(
        f"Mean half-width {w['mean_half_pct']:.2f}% of price vs mean |error| {w['mean_abs_err_pct']:.2f}%. Conformal q: first {w['q_first']:.2f}, last {w['q_last']:.2f}, mean {w['q_all_mean']:.2f}. Of {b['misses']} misses, {w['misses_within_1_25x']} were within 1.25x the half-width and {w['misses_within_1_5x']} within 1.5x (median miss |err|/half = {_num(w['median_miss_z'], 2)}). A multiplier of {w['scale_for_80pct_in_sample']:.2f} on every half-width would have made this period hit exactly 80% (in-sample, descriptive, not a forecast).\n"
    )
    L.append("## 3. Bias\n")
    L.append(
        f"Misses {b['misses']}: above the band {b['above']}, below {b['below']}; exact two-sided binomial p = {_num(b['p_50_50'], 3)} for a 50/50 split. Mean signed error {b['mean_signed_err_pct']:.3f}% of price (sd {b['sd_err_pct']:.3f}%); mean |error| {b['mean_abs_err_pct']:.3f}% vs {b['mean_abs_hold_pct']:.3f}% for holding the last fix. If the walk-forward mean error of the previous 60 folds had been subtracted: {_grp(b['hits_if_bias_removed'])}.\n"
    )
    L.append("## 4. Horizon\n")
    L.append(
        f"- weekend or holiday gap (>= 3 days): {_grp(h['weekend_or_holiday'])}\n- weekday gap: {_grp(h['weekday'])}\n- p (equal hit rates, Fisher exact) = {_num(h['p_equal_rates'], 3)}\n"
    )
    L.append("## 5. Volatility regime (EWMA vol terciles)\n")
    L.append("| regime | n | held | mean vol | mean abs error |\n|---|---|---|---|---|")
    for k, v in rep["regime"].items():
        L.append(
            f"| {k} | {v['n']} | {_pct(v['rate'])} | {_num(v['mean_vol_pct'], 2)}% | {_num(v['mean_abs_err_pct'], 2)}% |"
        )
    L.append("\n## 6. Live vs re-run folds\n")
    L.append(
        f"- live: {_grp(rep['live_vs_retro']['live'])}\n- re-run (retro): {_grp(rep['live_vs_retro']['retro'])}\n"
    )
    L.append("## 7. Latest 15 folds (relative numbers)\n")
    L.append(
        "| d0 | day | gap d | error % | half-width % | abs err / half | side |\n|---|---|---|---|---|---|---|"
    )
    for r in rep["latest"]:
        L.append(
            f"| {r['d0']} | {r['day']} | {r['gap']} | {r['err_pct']:.2f} | {r['half_pct']:.2f} | {r['z']:.2f} | {r['side']} |"
        )
    return "\n".join(L) + "\n"


def run_shard(out_dir: Path, since: str, data_dir: Path) -> Path:
    from ml import nextfix

    folds = nextfix.load_oos(data_dir / "nextfix_p3_oos.json")
    rows = walk_forward_rows(folds)
    rep = diagnose(rows, load_cadence(data_dir / "run_cadence_log.jsonl"), since)
    rep["parity"] = parity_with_live_monitor(folds, rows)
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / f"{SHARD}.json"
    p.write_text(json.dumps(rep, indent=1, default=str), encoding="utf-8")
    return p


def aggregate(in_dir: Path, out_path: Path, run_ref: str) -> int:
    p = in_dir / f"{SHARD}.json"
    if not p.is_file():
        print(f"missing shard file {p}", file=sys.stderr)
        return 1
    rep = json.loads(p.read_text(encoding="utf-8"))
    parity = rep.pop("parity", {"compared": 0, "mismatches": 0})
    out_path.write_text(
        json.dumps(
            {"report": rep, "parity": parity, "markdown": render_markdown(rep, parity, run_ref)},
            indent=1,
        ),
        encoding="utf-8",
    )
    print(f"wrote {out_path}")
    return 1 if parity["mismatches"] else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--list-shards", action="store_true")
    ap.add_argument("--shard")
    ap.add_argument("--aggregate", type=Path)
    ap.add_argument("--out", type=Path, default=Path("out"))
    ap.add_argument("--since", default="2026-10-07")  # P3_FORWARD_FROM: the first live day
    ap.add_argument("--data-dir", type=Path, default=ROOT / "data")
    ap.add_argument(
        "--run-ref",
        default=(os.environ.get("GITHUB_RUN_ID") and f"CI run {os.environ['GITHUB_RUN_ID']}")
        or "local run",
    )
    args = ap.parse_args(argv)
    if args.list_shards:
        print(json.dumps([SHARD]))
        return 0
    if args.shard:
        print(f"wrote {run_shard(args.out, args.since, args.data_dir)}")
        return 0
    if args.aggregate:
        return aggregate(args.aggregate, args.out, args.run_ref)
    ap.error("one of --list-shards, --shard, --aggregate is required")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
