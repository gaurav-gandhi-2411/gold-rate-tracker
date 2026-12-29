"""ADR 088 addendum 1: the second silver range, scored and backtested. The backtest decides nothing.

    python scripts/analysis_silver_088b.py --shard ibja --out DIR    # IBJA's afternoon rates since 2026-08-28
    python scripts/analysis_silver_088b.py --shard world --out DIR   # world silver alone, about 2 years
    python scripts/analysis_silver_088b.py --aggregate DIR --out F   # both, as one JSON

``score_second`` and ``decide`` are the registered scoring (ml/experiment_family_088b.RULE_B["look"]); the look
uses them unchanged, next to ADR 088's own ``score``.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

SHARDS = ("ibja", "world")
if __name__ == "__main__" and sys.argv[1:] == ["--list-shards"]:
    print(json.dumps(SHARDS))  # the workflow's first job has no packages installed
    raise SystemExit(0)

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ml import shadow_088 as sh
from ml.experiment_family_088b import RULE_B, RULE_B_SHA256, rule_hash
from scripts import analysis_silver_088 as first
from scripts.look_adr082 import dm_one_sided, wilson

P_MAX = 0.05 / 6
LOW, HIGH = RULE_B["look"]["second_range"]["coverage"]
WIDTH_MAX = 1.10


def _error(e: dict[str, Any], m: str) -> float:
    return math.log(e["target"] / e["last"]) - e[m]["centre"]


def _daily(ready: list[dict[str, Any]], days: list[str], m: str, half: Any) -> dict[str, Any]:
    """Averages within each target date of one forecast's hits, widths and interval scores."""
    hit: dict[str, list[float]] = {d: [] for d in days}
    width: dict[str, list[float]] = {d: [] for d in days}
    score: dict[str, list[float]] = {d: [] for d in days}
    for e in ready:
        d, err, h = e["target_date"], _error(e, m), half(e)
        hit[d].append(abs(err) <= h)
        width[d].append(2 * h)
        score[d].append(first._interval_score(err, h))
    return {
        k: np.array([float(np.mean(v[d])) for d in days])
        for k, v in (("hit", hit), ("width", width), ("score", score))
    }


def score_second(
    entries: list[dict[str, Any]], dates: int | None = None, look: bool = True
) -> dict[str, Any]:
    """The second range over the look's sample (``look``: only entries that ADR 088's look can use).

    Without ``look`` every entry with a forecast counts, and the only opponent is the no-change range registered
    here: ADR 088's own needs 20 earlier dates. The backtest uses that, never the look."""
    models = (*sh.BETAS, "hold")
    ready = [
        e
        for e in entries
        if not e["void"]
        and e["skip"] is None
        and (not look or all(e[m]["half"] is not None for m in models))
    ]
    days = sorted({e["target_date"] for e in ready})[:dates]
    ready = [e for e in ready if e["target_date"] in set(days)]
    n = len(days)
    if n < 3:
        return {"dates": n, "entries": len(ready)}
    hold = {"second": _daily(ready, days, "hold", lambda e: e["second"]["hold"])}
    if look:
        hold["first"] = _daily(ready, days, "hold", lambda e: e["hold"]["half"])
    out: dict[str, Any] = {"dates": n, "entries": len(ready), "first": days[0], "last": days[-1]}
    out["hold"] = {
        k: {"coverage": float(v["hit"].mean()), "width_pct": 100 * float(v["width"].mean()), "interval_score_pct": 100 * float(v["score"].mean())}
        for k, v in hold.items()
    }  # fmt: skip
    out["models"] = {}
    for m in sh.BETAS:
        r = _daily(ready, days, m, lambda e, m=m: e["second"][m])
        cov = float(r["hit"].mean())
        lo, hi = wilson(cov * n, n)
        p = {k: dm_one_sided(v["score"] - r["score"])["p"] for k, v in hold.items()}
        ratio = {k: float(r["width"].mean() / v["width"].mean()) for k, v in hold.items()}
        gates = {
            "coverage": LOW <= cov <= HIGH,
            "wilson": lo <= 0.80 <= hi,
            "width": all(x <= WIDTH_MAX for x in ratio.values()),
            "interval_score": all(bool(x <= P_MAX) for x in p.values()),  # nan fails
        }
        out["models"][m] = {
            "coverage": cov,
            "wilson": [lo, hi],
            "width_pct": 100 * float(r["width"].mean()),
            "interval_score_pct": 100 * float(r["score"].mean()),
            "width_ratio": ratio,
            "p_band": p,
            "gates": gates,
            "range_passes": all(gates.values()),
        }
    return out


def decide(one: dict[str, Any], two: dict[str, Any]) -> dict[str, str] | None:
    """Which version goes live with which range, or None. ``one`` is ADR 088's ``score``, ``two`` is ``score_second``."""
    if one["dates"] != two["dates"] or one["dates"] < sh.RULE["look"]["min_dates"]:
        return None
    options: dict[str, dict[str, float]] = {}
    for m in sh.BETAS:
        a, b = one["models"][m], two["models"][m]
        ranges = {}
        if a["passes"] and a["p_band"] <= P_MAX:
            ranges["first"] = a["interval_score_pct"]
        if a["gates"]["point"] and b["range_passes"]:
            ranges["second"] = b["interval_score_pct"]
        if ranges:
            options[m] = ranges
    if not options:
        return None
    m = min(options, key=lambda k: one["models"][k]["mae_pct"])
    return {"version": m, "range": min(options[m], key=lambda k: options[m][k])}


def recomputed(rows: pd.DataFrame, world: sh.World, name: str) -> dict[str, Any]:
    """The registered constants worked out again from the same data, to show where they come from."""
    fixes = sh.fixes_from(rows)
    if name == "ibja":
        pairs = sh.beta_pairs(fixes, world)
        fit = sh.fit_beta(pairs, sh.REGISTERED_FROM)
        betas = {"fit": fit[0] if fit else math.nan, "one": 1.0, "half": 0.5}
        return {
            "pairs": len(pairs),
            "beta": betas["fit"],
            "premium": {m: sh.rank_quantile([abs(y - b * x) for _, x, y in pairs]) for m, b in betas.items()},
        }  # fmt: skip
    z: dict[str, list[float]] = {"one": [], "hold": []}
    for e in sh.build(fixes, world, sh.REGISTERED_FROM):
        if e["void"] or e["skip"]:
            continue
        for m, q in (("one", RULE_B["q_world"]), ("hold", RULE_B["q_hold"])):
            tail = RULE_B["premium"]["one"] if m == "one" else 0.0
            z[m].append(abs(_error(e, m)) * q / math.sqrt(e["second"][m] ** 2 - tail**2))
    return {"q_world": float(np.quantile(z["one"], 0.8)), "q_hold": float(np.quantile(z["hold"], 0.8))}  # fmt: skip


def run_shard(name: str, bars: pd.DataFrame) -> dict[str, Any]:
    bars = bars[pd.to_datetime(bars.index, utc=True) < pd.Timestamp(RULE_B["registered_on"], tz="UTC")]  # fmt: skip
    world = sh.World(bars)
    rows = first.ibja_rows() if name == "ibja" else first.world_rows(world)
    rows = rows[rows["date"] < RULE_B["registered_on"]]
    entries = sh.build(sh.fixes_from(rows), world, sh.REGISTERED_FROM)
    out: dict[str, Any] = {
        "shard": name,
        "rule_b_sha256": rule_hash(),
        "recomputed": recomputed(rows, world, name),
        "all_dates": score_second(entries, look=False),
        "look_dates": score_second(entries),
        "adr088_same_dates": first.score(entries),
    }
    days = sorted({e["target_date"] for e in entries if not e["void"] and e["skip"] is None and e["hold"]["half"] is not None})  # fmt: skip
    k = sh.RULE["look"]["min_dates"]
    won: dict[str, int] = {"looks": 0, "first": 0, "second": 0, "none": 0}
    held = {"first": 0, "second": 0}
    for i in range(0, len(days) - k + 1, k):
        part = [e for e in entries if not e["void"] and e["target_date"] in set(days[i : i + k])]
        one, two = first.score(part), score_second(part)
        got = decide(one, two)
        won["looks"] += 1
        won[got["range"] if got else "none"] += 1
        held["first"] += one["models"]["one"]["gates"]["coverage"]
        held["second"] += two["models"]["one"]["gates"]["coverage"]
    out["looks_of_20"] = {**won, "coverage_gate_passed": held}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--shard", choices=SHARDS)
    ap.add_argument("--aggregate", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    if rule_hash() != RULE_B_SHA256:
        raise SystemExit("the addendum no longer hashes to its registered value")
    if a.shard:
        bars = sh.fetch_bars()
        if bars is None:
            raise SystemExit("no bars")
        a.out.mkdir(parents=True, exist_ok=True)
        res = run_shard(a.shard, bars)
        (a.out / f"{a.shard}.json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
        return 0
    if a.aggregate:
        res = {
            s: json.loads(next(a.aggregate.rglob(f"{s}.json")).read_text(encoding="utf-8"))
            for s in SHARDS
        }
        text = json.dumps(res, indent=1)
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(text + "\n", encoding="utf-8")
        print(text)
        return 0
    ap.error("one of --list-shards (alone), --shard, --aggregate")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
