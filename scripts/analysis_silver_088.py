"""ADR 088 backtest of the silver forecast, on data before its registration only. It decides nothing.

    python scripts/analysis_silver_088.py --shard ibja --out DIR    # IBJA's afternoon rates since 2026-08-28
    python scripts/analysis_silver_088.py --shard world --out DIR   # the world part alone, about 2 years
    python scripts/analysis_silver_088.py --aggregate DIR --out F   # both, as one JSON

``score`` is the registered look's scoring (ml/experiment_family_088.RULE["look"]); the look will use it unchanged.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import UTC, datetime, timedelta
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
from ml.experiment_family_088 import RULE, RULE_SHA256, rule_hash
from scripts.look_adr082 import dm_one_sided, wilson

LOOK = RULE["look"]
P_MAX = 0.05 / 3


def _interval_score(err: float, half: float) -> float:
    return 2 * half + (2 / 0.2) * max(abs(err) - half, 0.0)


def score(entries: list[dict[str, Any]], dates: int | None = None) -> dict[str, Any]:
    """The registered look over ``entries``; ``dates``: only the first that many target dates."""
    models = (*sh.BETAS, "hold")
    ready = [
        e
        for e in entries
        if not e["void"] and e["skip"] is None and all(e[m]["half"] is not None for m in models)
    ]
    days = sorted({e["target_date"] for e in ready})[:dates]
    ready = [e for e in ready if e["target_date"] in set(days)]
    n = len(days)
    if n < 3:
        return {"dates": n, "entries": len(ready)}

    def per_date(value: Any) -> np.ndarray:
        by: dict[str, list[float]] = {d: [] for d in days}
        for e in ready:
            by[e["target_date"]].append(value(e))
        return np.array([float(np.mean(by[d])) for d in days])

    err = {
        m: per_date(lambda e, m=m: abs(math.log(e["target"] / e["last"]) - e[m]["centre"]))
        for m in models
    }
    hit = {
        m: per_date(
            lambda e, m=m: abs(math.log(e["target"] / e["last"]) - e[m]["centre"]) <= e[m]["half"]
        )
        for m in models
    }
    width = {m: per_date(lambda e, m=m: 2 * e[m]["half"]) for m in models}
    interval = {
        m: per_date(
            lambda e, m=m: _interval_score(
                math.log(e["target"] / e["last"]) - e[m]["centre"], e[m]["half"]
            )
        )
        for m in models
    }
    out: dict[str, Any] = {
        "dates": n,
        "entries": len(ready),
        "first": days[0],
        "last": days[-1],
        "models": {},
    }
    lo_cov, hi_cov = LOOK["band"]["coverage"]
    for m in models:
        cov = float(hit[m].mean())
        lo, hi = wilson(cov * n, n)
        row: dict[str, Any] = {
            "mae_pct": 100 * float(err[m].mean()),
            "coverage": cov,
            "wilson": [lo, hi],
            "width_pct": 100 * float(width[m].mean()),
            "interval_score_pct": 100 * float(interval[m].mean()),
        }
        if m != "hold":
            point = dm_one_sided(err["hold"] - err[m])
            band = dm_one_sided(interval["hold"] - interval[m])
            row |= {
                "mae_ratio": float(err[m].mean() / err["hold"].mean()),
                "width_ratio": float(width[m].mean() / width["hold"].mean()),
                "p_point": point["p"],
                "p_band": band["p"],
            }
            gates = {
                "point": bool(point["p"] <= P_MAX),  # nan compares False: an undefined test fails
                "coverage": lo_cov <= cov <= hi_cov,
                "wilson": lo <= 0.80 <= hi,
                "width": row["width_ratio"] <= 1.10,
                "interval_score": bool(band["p"] <= P_MAX),
            }
            row |= {"gates": gates, "passes": all(gates.values())}
        out["models"][m] = row
    passing = [m for m in sh.BETAS if out["models"][m]["passes"]]
    out["winner"] = (
        min(passing, key=lambda m: out["models"][m]["mae_pct"])
        if passing and n >= LOOK["min_dates"]
        else None
    )
    return out


def ibja_rows() -> pd.DataFrame:
    rows = json.loads((ROOT / "data" / "silver_history.json").read_text(encoding="utf-8"))["rows"]
    return pd.DataFrame(
        [{"date": d, "silver999_am": None, "silver999_pm": float(v)} for d, v in rows]
    )


def world_rows(world: sh.World) -> pd.DataFrame:
    """G itself at 11:30 UTC on every weekday, in place of the rate."""
    out = []
    day = world.ends[0].date() + timedelta(days=1)
    while day <= world.ends[-1].date():
        g = world.at(datetime(day.year, day.month, day.day, *sh.PUBLISH["PM"], tzinfo=UTC))
        if day.weekday() < 5 and g:
            out.append(
                {"date": day.isoformat(), "silver999_am": None, "silver999_pm": math.exp(g[1])}
            )
        day += timedelta(days=1)
    return pd.DataFrame(out)


def run_shard(name: str, bars: pd.DataFrame) -> dict[str, Any]:
    bars = bars[pd.to_datetime(bars.index, utc=True) < pd.Timestamp(sh.REGISTERED_FROM)]
    world = sh.World(bars)
    rows = ibja_rows() if name == "ibja" else world_rows(world)
    rows = rows[rows["date"] < RULE["registered_from"][:10]]
    entries = sh.build(sh.fixes_from(rows), world, sh.REGISTERED_FROM)
    live = [e for e in entries if not e["void"]]
    skips: dict[str, int] = {}
    for e in live:
        if e["skip"]:
            skips[e["skip"]] = skips.get(e["skip"], 0) + 1
    out = {
        "shard": name,
        "rule_sha256": rule_hash(),
        "rates": len(rows),
        "first_rate": rows["date"].min(),
        "last_rate": rows["date"].max(),
        "bars": len(world.ends),
        "first_bar_end": sh._iso(world.ends[0]),
        "issue_times": len(live),
        "skipped": skips,
        "beta_last": next((e["beta"] for e in reversed(live) if e["skip"] is None), None),
        "all": score(entries),
    }
    # How often a 20-date look like the registered one would pass: every run of 20 consecutive scored dates
    # that do not overlap.
    ready = sorted(
        {
            e["target_date"]
            for e in live
            if e["skip"] is None and all(e[m]["half"] is not None for m in (*sh.BETAS, "hold"))
        }
    )
    k = LOOK["min_dates"]
    looks = [
        score([e for e in live if e["target_date"] in set(ready[i : i + k])])
        for i in range(0, len(ready) - k + 1, k)
    ]
    out["looks_of_20"] = {
        "n": len(looks),
        "passed": sum(x["winner"] is not None for x in looks),
        "point": {m: sum(x["models"][m]["gates"]["point"] for x in looks) for m in sh.BETAS},
        "band": {
            m: sum(
                all(v for g, v in x["models"][m]["gates"].items() if g != "point") for x in looks
            )
            for m in sh.BETAS
        },
    }
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--shard", choices=SHARDS)
    ap.add_argument("--aggregate", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    if rule_hash() != RULE_SHA256:
        raise SystemExit("the ADR 088 rule no longer hashes to its registered value")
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
