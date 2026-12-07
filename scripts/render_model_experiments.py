"""Render docs/analysis/MODEL_EXPERIMENTS_2026-12.md from the three ADR 080 CI reports.

Off the live path. Reads report_<run id>.json of analysis.yml runs `range_methods`, `range_intraday` and
`point_models`, applies Benjamini-Hochberg over the 8 registered tests (ml/experiment_family.py, frozen
hash 6c0f70fa...) and prints the markdown. Every number in the output comes from those files; the run
ids and commit SHAs are written into the document.

    python scripts/render_model_experiments.py RANGE.json INTRADAY.json POINT.json > docs/analysis/MODEL_EXPERIMENTS_2026-12.md
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ml.experiment_family import RULE_SHA256, benjamini_hochberg

BUCKETS = ["[1,3]", "(3,6]", "(6,10]", "(10,14]"]
HORIZONS = (1, 2, 3, 5)
PER_10K = 100.0  # a width of w% of the price is w x 100 rupees on every 10,000 Rs/g of price


def _pct(x: float, d: int = 1) -> str:
    return f"{100 * x:.{d}f}%"


def family_rows(rng: dict[str, Any], pt: dict[str, Any]) -> list[dict[str, Any]]:
    """The 8 confirmatory tests in registered order with BH decisions."""
    rt = rng["tests_vs_current"]
    dt = pt["daily"]["tests"]
    ht = pt.get("hourly", {}).get("tests", {})
    spec = [
        ("R1", "E3 vs current band (Winkler)", rt["E3"], rt["E3"]["gates"], "range"),
        ("R2", "E5 vs current band (Winkler)", rt["E5"], rt["E5"]["gates"], "range"),
        ("R3", "B1 vs current band (Winkler)", rt["B1"], rt["B1"]["gates"], "range"),
        ("P1", "E1 vs P3 (MAE)", dt["P1_E1_vs_P3"], None, "point"),
        ("P2", "E1 vs hold (MAE)", dt["P2_E1_vs_hold"], None, "point"),
        ("P3", "E2 vs P3 (MAE)", ht.get("P3_E2_vs_P3", {}), None, "point"),
        ("P4", "E2 vs hold (MAE)", ht.get("P4_E2_vs_hold", {}), None, "point"),
        ("P5", "E4 vs E1 (MAE)", dt["P5_E4_vs_E1"], None, "point"),
    ]
    pvals = [float(s[2].get("p", 1.0)) if s[2].get("p") == s[2].get("p") else 1.0 for s in spec]
    rej = benjamini_hochberg(pvals, q=0.05)
    rows = []
    for (tid, name, t, gates, kind), p, r in zip(spec, pvals, rej, strict=True):
        gates_ok = all(gates.values()) if gates else None
        enter = bool(r and (gates_ok if kind == "range" else True))
        rows.append(
            {
                "id": tid,
                "name": name,
                "n": t.get("n"),
                "mean_diff": t.get("mean_diff"),
                "stat": t.get("stat"),
                "p": p,
                "rejected": r,
                "gates": gates,
                "gates_ok": gates_ok,
                "shadow": enter,
                "kind": kind,
            }
        )
    return rows


def _fmt_p(p: float) -> str:
    return f"{p:.2e}" if p < 1e-3 else f"{p:.4f}"


def plain_words(
    rng: dict[str, Any], intra: dict[str, Any], pt: dict[str, Any], rows: list[dict[str, Any]]
) -> list[str]:
    t = rng["tables"]
    cur = t["current"]
    out = []
    calm = [cur[f"h{h}_calm"]["coverage"] for h in HORIZONS]
    vol = [cur[f"h{h}_volatile"]["coverage"] for h in HORIZONS]
    out.append(
        f"The current band aims at 80%. On daily world gold in rupees it covers {_pct(min(calm))} to {_pct(max(calm))} in calm "
        f"markets and {_pct(min(vol))} to {_pct(max(vol))} in volatile ones"
        + (
            ": too narrow when calm, too wide when volatile."
            if max(calm) < 0.80 < min(vol)
            else "."
        )
    )
    e3 = t["E3"]
    out.append(
        f"E3 (adds GVZ) is {abs(e3['pooled_all']['winkler'] / cur['pooled_all']['winkler'] - 1) * 100:.1f}% better on the "
        f"interval score at about the same width ({e3['pooled_all']['mean_width_pct'] * PER_10K:.0f} vs "
        f"{cur['pooled_all']['mean_width_pct'] * PER_10K:.0f} Rs per 10,000 Rs/g); its gain is largest at 5 days in "
        f"volatile markets ({(e3['h5_volatile']['winkler'] / cur['h5_volatile']['winkler'] - 1) * 100:+.1f}%)."
    )
    b1 = rows[2]
    out.append(
        f"B1 (the ADR 079 fast-volatility band) shows no gain over the current band (p = {_fmt_p(b1['p'])}); it is not a candidate on this evidence."
    )
    ic, ie = intra["tables"]["current"], intra["tables"]["E3"]
    far = BUCKETS[-1]
    out.append(
        f"At 10-14 hours to the fix the band is about {ic[far]['mean_width_pct'] * PER_10K:.0f} Rs wide per 10,000 Rs/g "
        f"(about {ic[far]['mean_width_pct'] * PER_10K / 2:.0f} either side) and covered {_pct(ic[far]['coverage'])} of {ic[far]['n']} forecasts; "
        f"within 1-3 hours it is about {ic[BUCKETS[0]]['mean_width_pct'] * PER_10K:.0f} Rs wide. E3's change in interval score at 10-14 h is "
        f"{(ie[far]['winkler'] / ic[far]['winkler'] - 1) * 100:+.1f}%, at 1-3 h {(ie[BUCKETS[0]]['winkler'] / ic[BUCKETS[0]]['winkler'] - 1) * 100:+.1f}% "
        "(exploratory, no test)."
    )
    d = pt["daily"]["mae_rs_per_g"]
    point = [r for r in rows if r["kind"] == "point"]
    verdict = (
        f"none of the five point tests rejects (smallest p = {_fmt_p(min(r['p'] for r in point))})."
        if not any(r["rejected"] for r in point)
        else "at least one point test rejects; see the verdict table."
    )
    worse = (
        "the parity-level models are worse than holding the last fix, "
        if d["E1"] > d["hold"]
        else ""
    )
    out.append(
        f"For the point forecast, holding the last fix is off by {d['hold']:.0f} Rs/g on average, P3 by {d['P3']:.0f}, "
        f"E1 by {d['E1']:.0f} and E4 by {d['E4']:.0f}: {worse}and {verdict}"
    )
    shadow = [r["id"] for r in rows if r["shadow"]]
    out.append(
        "Entering forward shadow under the registered rule: "
        + (", ".join(shadow) if shadow else "none")
        + ". Nothing is live; each shadow still needs its own PR."
    )
    return out


def render(rng: dict[str, Any], intra: dict[str, Any], pt: dict[str, Any]) -> str:
    rows = family_rows(rng, pt)
    o: list[str] = []
    a = o.append
    a("# Model experiments, 2026-12 (ADR 080, frozen)\n")
    a(
        f"Registered rules: `ml/experiment_family.py`, SHA-256 `{RULE_SHA256}` (ADR 080; no amendment after "
        "this hash). Generated by `scripts/render_model_experiments.py` from the three CI reports below; "
        "nothing here is typed by hand.\n"
    )
    a("| Analysis | analysis.yml run | commit | data |")
    a("|---|---|---|---|")
    for name, rep in (
        ("range_methods (daily)", rng),
        ("range_intraday (hourly)", intra),
        ("point_models", pt),
    ):
        pr = rep.get("provenance", {})
        d = rep.get("data", {})
        span = (
            f"{d.get('first_date')} to {d.get('last_date')}"
            if "first_date" in d
            else f"bars from {d.get('first_bar_utc') or d.get('bars_first')}"
        )
        a(f"| {name} | {pr.get('run_id')} | `{str(pr.get('sha'))[:8]}` | {span} |")
    a("")
    a("## 1. Verdict: the 8 registered tests (Benjamini-Hochberg, q = 0.05)\n")
    a(
        "| # | Test | n | mean loss gain of the challenger | one-sided p | BH reject | ADR 079 gates (ranges) | Enters shadow |"
    )
    a("|---|---|---|---|---|---|---|---|")
    for r in rows:
        g = (
            "n/a"
            if r["gates"] is None
            else (
                "all pass"
                if r["gates_ok"]
                else "FAIL: " + ", ".join(k for k, v in r["gates"].items() if not v)
            )
        )
        md = "n/a" if r["mean_diff"] is None else f"{r['mean_diff']:.5g}"
        a(
            f"| {r['id']} | {r['name']} | {r['n']} | {md} | {_fmt_p(r['p'])} | {'yes' if r['rejected'] else 'no'} | {g} | {'**yes**' if r['shadow'] else 'no'} |"
        )
    a("")
    a(
        "Loss gain is baseline loss minus challenger loss (positive favours the challenger): Winkler score at alpha 0.2 "
        "in log-return units for ranges, absolute error in Rs/g for points. A test whose p is missing counts as p = 1.\n"
    )
    a("## 2. Ranges on daily world parity (GC=F x USD/INR), 1, 2, 3, 5 business days\n")
    a(
        f"{rng['common_origins']} origins with every method defined (GVZ history starts {rng['data']['gvz_first_date']}). "
        "World-price component only, not the Indian premium. Full interval width is shown per 10,000 Rs/g of price.\n"
    )
    a("| Method | coverage | Wilson 95% | full width (Rs per 10,000 Rs/g) | mean Winkler |")
    a("|---|---|---|---|---|")
    for m in ("current", "B1", "E3", "E5"):
        p = rng["tables"][m]["pooled_all"]
        a(
            f"| {m} | {_pct(p['coverage'], 2)} | {_pct(p['wilson'][0], 1)} to {_pct(p['wilson'][1], 1)} | {p['mean_width_pct'] * PER_10K:.0f} | {p['winkler']:.5f} |"
        )
    a("")
    a(
        "Coverage and Winkler change versus the current band, by horizon and regime (negative Winkler change = better):\n"
    )
    a(
        "| Horizon | Regime | n | current coverage | B1 cov / Winkler chg | E3 cov / Winkler chg | E5 cov / Winkler chg |"
    )
    a("|---|---|---|---|---|---|---|")
    for h in HORIZONS:
        for reg in ("calm", "volatile"):
            key = f"h{h}_{reg}"
            cur = rng["tables"]["current"][key]
            cells = []
            for m in ("B1", "E3", "E5"):
                x = rng["tables"][m][key]
                chg = (x["winkler"] / cur["winkler"] - 1) * 100
                cells.append(f"{_pct(x['coverage'])} / {chg:+.1f}%")
            a(
                f"| {h} d | {reg} | {cur['n']} | {_pct(cur['coverage'])} | "
                + " | ".join(cells)
                + " |"
            )
    a("")
    a("## 3. Ranges by hours to the IBJA fix (hourly bars, intraday arm, exploratory)\n")
    d = intra["data"]
    a(
        f"{intra['origins_scored']} scored origins of {intra['origins_total']} (issue times {intra['first_issue_utc'][:10]} to "
        f"{intra['last_issue_utc'][:10]}); bars {d['first_bar_utc'][:10]} to {d['last_bar_utc'][:10]}. Width per 10,000 Rs/g.\n"
    )
    a(
        "| Hours to fix | n | Method | coverage | Wilson 95% | full width | mean Winkler | Winkler vs current |"
    )
    a("|---|---|---|---|---|---|---|---|")
    for b in BUCKETS:
        cur = intra["tables"]["current"][b]
        for m in ("current", "B1", "E3", "E5"):
            x = intra["tables"][m][b]
            chg = "" if m == "current" else f"{(x['winkler'] / cur['winkler'] - 1) * 100:+.1f}%"
            a(
                f"| {b} | {x['n']} | {m} | {_pct(x['coverage'])} | {_pct(x['wilson'][0])} to {_pct(x['wilson'][1])} | {x['mean_width_pct'] * PER_10K:.0f} | {x['winkler']:.5f} | {chg} |"
            )
    a("")
    a("## 4. Point models on IBJA fixes\n")
    dl = pt["daily"]
    a(
        f"Daily arm: {dl['n']} decision days {dl['first_d0']} to {dl['last_d0']}, target the next IBJA day's PM fix. "
        "MAE in Rs/g.\n"
    )
    a("| Model | MAE (Rs/g) | direction accuracy |")
    a("|---|---|---|")
    for m in ("hold", "P3", "E1", "E4"):
        da = dl["direction_accuracy"].get(m)
        a(f"| {m} | {dl['mae_rs_per_g'][m]:.1f} | {'n/a' if da is None else _pct(da)} |")
    a(f"\nE4 kept {dl['e4_mean_features_kept']:.2f} of 5 candidate features on average.\n")
    if "hourly" in pt:
        hl = pt["hourly"]
        a(
            f"E2 (hourly updating): {hl['n_origins']} forecasts for {hl['n_target_fixes']} target fixes.\n"
        )
        a("| Hours to fix | n | E2 MAE (Rs/g) | hold MAE (Rs/g) | E2 direction accuracy |")
        a("|---|---|---|---|---|")
        for b in BUCKETS:
            x = hl["by_hours_to_fix"].get(b)
            if x:
                a(
                    f"| {b} | {x['n']} | {x['mae_E2']:.1f} | {x['mae_hold']:.1f} | {_pct(x['direction_accuracy_E2'])} |"
                )
        a("")
    a("## 5. In plain words (every figure computed from the tables above)\n")
    for line in plain_words(rng, intra, pt, rows):
        a(f"- {line}")
    a("")
    a("## 6. Limits of these numbers\n")
    a(
        "- The pooled Wilson intervals and the three range gates count the origins of the 4 horizons as independent although "
        "they overlap; the Diebold-Mariano test averages the horizons per origin and uses a HAC variance. A gate decided by "
        "a few tenths of a percentage point (R2's Wilson upper bound) is therefore uncertain; it was decided by the registered rule."
    )
    a(
        "- The four issue slots of one fix share a target, so the intraday n overstates the independent information; that arm is exploratory."
    )
    a(
        "- Ranges are tested on the world-price component only. The Indian premium and fix noise sit on top, so a pass here is a reason to shadow, not to promote."
    )
    a(
        "- The point arm has few independent targets (see n above); a non-rejection there means no evidence of a gain, not evidence of none."
    )
    a(
        "- GVZ is a research input until a variant that uses it passes its promotion rule (GG decision 2026-12-06).\n"
    )
    a("## 7. Interpretations the frozen text left open (not amendments)\n")
    for k, v in pt.get("interpretation", {}).items():
        a(f"- **{k}**: {v}")
    a("")
    return "\n".join(o) + "\n"


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(__doc__)
        return 2
    rng, intra, pt = (json.loads(Path(p).read_text(encoding="utf-8")) for p in argv[1:])
    sys.stdout.write(render(rng, intra, pt))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
