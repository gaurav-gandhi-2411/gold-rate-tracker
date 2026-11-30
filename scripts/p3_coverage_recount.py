"""Recompute P3's live range coverage and its Wilson 95% interval from the fold records.

Read-only. Needs data/nextfix_p3_oos.json decrypted (a CI runner with DATA_ENC_KEY). Prints
aggregates only: the live day count, how many days the stated range held, the rate, the Wilson
interval computed here from those two counts, and the same interval from ml.metrics as a cross-check.
It never prints a rate or a fold. Same fold selection as scripts/build_model_status.py
(`ml.promotion.forward_days` from the common start, `range_hits` walk-forward conformal hits).

    python scripts/p3_coverage_recount.py [--since 2026-10-07]
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FOLDS = ROOT / "data" / "nextfix_p3_oos.json"
STATUS = ROOT / "data" / "model_status_weekly.json"
Z95 = 1.959963984540054


def wilson(k: int, n: int, z: float = Z95) -> tuple[float, float]:
    """Wilson score interval for k successes of n. Pure."""
    if n <= 0:
        raise ValueError("n must be positive")
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return centre - half, centre + half


def recount(folds: list[dict], since: str) -> dict:
    from ml import promotion as pr

    live = pr.forward_days(folds, since)
    hits = pr.range_hits(folds)
    scored = [d for d in live if d in hits]
    k = sum(1 for d in scored if hits[d])
    n = len(scored)
    lo, hi = wilson(k, n) if n else (None, None)
    return {"live_days": len(live), "n": n, "k": k, "lo": lo, "hi": hi}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--since", default=None, help="first live decision day (default: the status file's)"
    )
    args = ap.parse_args(argv)
    try:
        raw = json.loads(FOLDS.read_text(encoding="utf-8"))
        folds = raw["folds"] if isinstance(raw, dict) else raw
        since = args.since or json.loads(STATUS.read_text(encoding="utf-8"))["common_start"]
        out = recount(folds, since)
    except Exception as err:  # unreadable input is "could not verify", never a pass
        print(f"P3-COVERAGE: cannot recount ({type(err).__name__}: {err})")
        return 2
    if not out["n"]:
        print(f"P3-COVERAGE: no scored live days since {since}")
        return 1
    from ml.metrics import wilson_confidence_interval

    x_lo, x_hi = wilson_confidence_interval(out["k"], out["n"])
    # ml.metrics uses z = 1.96, this file 1.959964: the bounds differ in the 5th decimal only
    agree = abs(x_lo - out["lo"]) < 1e-3 and abs(x_hi - out["hi"]) < 1e-3
    print(f"P3-COVERAGE: since {since}: live days {out['live_days']}, scored {out['n']}")
    print(f"P3-COVERAGE: range held {out['k']} of {out['n']} = {out['k'] / out['n']:.4f}")
    print(f"P3-COVERAGE: Wilson 95% [{out['lo']:.4f}, {out['hi']:.4f}] (target 0.80)")
    print(f"P3-COVERAGE: ml.metrics cross-check [{x_lo:.4f}, {x_hi:.4f}] agree={agree}")
    return 0 if agree else 1


if __name__ == "__main__":
    raise SystemExit(main())
