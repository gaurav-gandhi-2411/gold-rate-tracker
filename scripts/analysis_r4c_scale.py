"""ADR 082: the one calibration constant k of the recalibrated premium-aware band R4c.

Analysis-only (GitHub-hosted runner; IBJA data is decrypted there and never written out; only derived
numbers leave it). R4 (ADR 081, hash 6222db29...) failed its frozen gate by over-covering (83.4%, Wilson
[0.802, 0.861]). ADR 081 is not touched. R4c is R4 with its half-width multiplied by one constant k, the
80% conformal quantile (the same rank rule as R4's own q) of |e| / w_R4 over EVERY scored origin of the
ADR 081 walk-forward whose target fix was published before the cut-off below, so that the pooled hit rate
of k x w_R4 over that data is 0.80. Data after the cut-off is never read: ADR 082 is registered after it,
and R4c is judged only on forward days.

Contract of analysis.yml: --list-shards | --shard KEY --out DIR | --aggregate DIR --out FILE.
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
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import analysis_anchored_p4_r4 as ap
from scripts.analysis_range_methods import NOMINAL, wilson

# Origins whose target fix was published at or after this instant are not read (ADR 082 is registered
# on 2026-12-14; nothing from that day on may tune k).
DATA_CUTOFF = datetime(2026, 12, 14, 0, 0, tzinfo=UTC)
BOOTSTRAP_B = 2000
SEED = 42


def rank_quantile(z: np.ndarray) -> float:
    """The conformal rank rule used for q everywhere in ADR 081: the ceil(0.8 (n + 1))-th smallest."""
    zs = np.sort(np.asarray(z, float))
    k = min(len(zs), math.ceil(NOMINAL * (len(zs) + 1)))
    return float(zs[k - 1])


def calibrate(rows: list[dict[str, Any]], cutoff: datetime = DATA_CUTOFF) -> dict[str, Any]:
    """k and its checks from scored rows (ap.score output) with target fix before ``cutoff``."""
    sel = [o for o in rows if o["ft"] < cutoff.timestamp()]
    if len(sel) < 100:
        return {"ready": False, "n": len(sel)}
    z = np.array([abs(o["e"]) / o["wR"] for o in sel])
    k = rank_quantile(z)
    fixes = sorted({(o["fix"], o["ft"]) for o in sel}, key=lambda f: f[1])
    pos = {f: i for i, f in enumerate(fixes)}
    cl = np.array([pos[(o["fix"], o["ft"])] for o in sel])
    members = [np.flatnonzero(cl == i) for i in range(len(fixes))]
    rng = np.random.default_rng(SEED)
    ks = []
    for _ in range(
        BOOTSTRAP_B
    ):  # resample whole target fixes: slots of one fix are not independent
        pick = rng.integers(0, len(members), size=len(members))
        ks.append(rank_quantile(z[np.concatenate([members[c] for c in pick])]))
    out: dict[str, Any] = {
        "ready": True,
        "k": k,
        "k_bootstrap95_by_fix": [float(v) for v in np.percentile(ks, [2.5, 97.5])],
        "origins": len(sel),
        "fixes": len(fixes),
        "cutoff": cutoff.isoformat(),
        "last_target_fix_used": datetime.fromtimestamp(max(o["ft"] for o in sel), UTC).isoformat(),
    }
    tab: dict[str, Any] = {}
    for label, grp in [("all", sel)] + [
        (b, [o for o in sel if o["bucket"] == b]) for b, _, _ in ap.BUCKETS
    ]:
        if not grp:
            continue
        zz = np.array([abs(o["e"]) / o["wR"] for o in grp])
        hit_c = int((zz <= k).sum())
        hit_r4 = int((zz <= 1.0).sum())
        lo, hi = wilson(hit_c, len(grp))
        tab[label] = {
            "n": len(grp),
            "coverage_R4": hit_r4 / len(grp),
            "coverage_R4c_in_sample": hit_c / len(grp),
            "wilson_R4c_in_sample": [lo, hi],
            "mean_width_R4_rs_per_10k": float(np.mean([2 * o["wR"] for o in grp]) * ap.PER_10K),
            "mean_width_R4c_rs_per_10k": float(
                np.mean([2 * k * o["wR"] for o in grp]) * ap.PER_10K
            ),
        }
    out["tables"] = tab
    # Reported, not used for k: k above is the pooled one. The kinds differ in coverage, and the forward
    # judgement sample (ADR 081 Q3: PM targets) is one kind, so the registration must say which it uses.
    by_kind: dict[str, Any] = {}
    for kind in ("AM", "PM"):
        grp = [o for o in sel if o["fix"] == kind]
        if len(grp) < 100:
            continue
        zk = np.array([abs(o["e"]) / o["wR"] for o in grp])
        kk = rank_quantile(zk)
        fx = sorted({o["ft"] for o in grp})
        ix = {f: i for i, f in enumerate(fx)}
        cl_k = np.array([ix[o["ft"]] for o in grp])
        mem_k = [np.flatnonzero(cl_k == i) for i in range(len(fx))]
        rng_k = np.random.default_rng(SEED)
        bs = [
            rank_quantile(
                zk[np.concatenate([mem_k[c] for c in rng_k.integers(0, len(mem_k), len(mem_k))])]
            )
            for _ in range(BOOTSTRAP_B)
        ]
        by_kind[kind] = {
            "origins": len(grp),
            "fixes": len(fx),
            "k": kk,
            "k_bootstrap95_by_fix": [float(v) for v in np.percentile(bs, [2.5, 97.5])],
            "coverage_R4": float((zk <= 1.0).mean()),
            "coverage_with_pooled_k": float((zk <= k).mean()),
        }
    out["by_fix_kind"] = by_kind
    out["note"] = (
        "R4c coverage on these origins is in-sample by construction (k is their own 80% quantile); "
        "it is not evidence. R4c is judged only on forward days after its registration."
    )
    return out


def shard_main() -> dict[str, Any]:  # pragma: no cover - needs decrypted data and network
    from ml import nextfix as nf
    from scripts.analysis_range_intraday import load_hourly

    full = nf.load_ibja_full()
    events = nf.fix_events(full)
    known, logp, gvz_ts, gvz, meta = load_hourly()
    slow, fast = ap.hourly_features(known, logp)
    origins = ap.build_origins(events, known, logp, slow, fast, gvz_ts, gvz)
    res = calibrate(ap.score(origins))
    res["data"] = {**meta, "ibja_days": len(full), "origins_built": len(origins)}
    return res


def main() -> int:  # pragma: no cover - CLI
    ap_ = argparse.ArgumentParser()
    ap_.add_argument("--list-shards", action="store_true")
    ap_.add_argument("--shard")
    ap_.add_argument("--aggregate")
    ap_.add_argument("--out")
    a = ap_.parse_args()
    if a.list_shards:
        print(json.dumps(["main"]))
        return 0
    if a.shard:
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{a.shard}.json").write_text(
            json.dumps(shard_main(), indent=1, default=str), encoding="utf-8"
        )
        return 0
    if a.aggregate:
        files = sorted(Path(a.aggregate).glob("*.json"))
        if [f.stem for f in files] != ["main"]:
            raise SystemExit(f"expected shard files ['main'], found {[f.stem for f in files]}")
        rep = json.loads(files[0].read_text(encoding="utf-8"))
        rep["provenance"] = {
            "run_id": os.environ.get("GITHUB_RUN_ID"),
            "sha": os.environ.get("GITHUB_SHA"),
            "adr": "082",
            "script": "scripts/analysis_r4c_scale.py",
        }
        Path(a.out).write_text(json.dumps(rep, indent=1), encoding="utf-8")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
