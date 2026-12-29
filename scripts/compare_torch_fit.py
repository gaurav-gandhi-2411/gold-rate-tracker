"""Does another torch version change the next-rate forecast? GG's rule (2026-12-28) on 100 invented training sets.

    python scripts/compare_torch_fit.py fit OUT.json       # once in each environment
    python scripts/compare_torch_fit.py compare OLD NEW    # exit 0: accept, 1: do not

Accept only if every value is the same after its normal rounding, and no raw gap reaches 1e-4 relative. torch is one
half of the forecast (ml/nextfix.predict: the mean of ridge and MLP); the other half does not use it and is left out.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
SETS, BASE, MAX_REL = 100, 12_000.0, 1e-4  # BASE: an invented rate in Rs/g, near the real level


def fit(out: Path) -> None:
    import numpy as np
    import torch
    from ml import nextfix

    rng = np.random.default_rng(42)
    got = []
    for _ in range(SETS):
        n, k = int(rng.integers(60, 900)), int(rng.integers(3, 9))
        x = rng.normal(size=(n, k)) * rng.uniform(0.001, 0.02, size=k)
        y = x @ rng.normal(size=k) + rng.standard_t(4, size=n) * 0.004
        row = rng.normal(size=(1, k)) * 0.01
        got.append(float(nextfix._mlp_predict(x, y, row)[0]).hex())
    out.write_text(json.dumps({"torch": torch.__version__, "fits": got}), encoding="utf-8")


def compare(old: list[float], new: list[float]) -> dict[str, float]:
    rel = sorted(abs(a - b) / abs(a) for a, b in zip(old, new, strict=True))
    pred = [(BASE * math.exp(a / 2), BASE * math.exp(b / 2)) for a, b in zip(old, new, strict=True)]
    return {
        "sets": len(rel),
        "relative_gap_median": rel[len(rel) // 2],
        "relative_gap_max": rel[-1],
        "relative_gaps_at_limit_or_over": sum(r >= MAX_REL for r in rel),
        "stored_to_0.01_differ": sum(round(a, 2) != round(b, 2) for a, b in pred),
        "shown_to_1_differ": sum(round(a) != round(b) for a, b in pred),
        "largest_move_rs": max(abs(a - b) for a, b in pred),
    }


def accepted(r: dict[str, float]) -> bool:
    return not (r["relative_gaps_at_limit_or_over"] or r["stored_to_0.01_differ"])


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "fit":
        fit(Path(argv[1]))
        return 0
    if len(argv) == 3 and argv[0] == "compare":
        a, b = (json.loads(Path(p).read_text(encoding="utf-8")) for p in argv[1:])
        r = compare(*([float.fromhex(v) for v in d["fits"]] for d in (a, b)))
        print(json.dumps({"old": a["torch"], "new": b["torch"], **r, "accept": accepted(r)}))
        return 0 if accepted(r) else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
