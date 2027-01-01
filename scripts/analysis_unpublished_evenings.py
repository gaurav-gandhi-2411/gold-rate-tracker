"""What changes when the evenings with no published forecast stop counting as live (GG, 2027-01-01)? Report only.

"Before" is the record as stored. "After" is the same record with ``nextfix.mark_unpublished`` and the days in
data/unpublished_decision_days.json. Nothing is written back. Output: counts, means and the monitors' own numbers; no
price. CI only: the records are encrypted (analysis.yml option unpublished_evenings).
"""

from __future__ import annotations

import sys

# analysis.yml's `plan` job runs this with bare Python (no numpy/pandas) to list shards.
if "--list-shards" in sys.argv:
    print('["main"]')
    raise SystemExit(0)

import argparse
import json
import os
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT)]  # w2_read imports ops_log by name


def state(p3: list[dict[str, Any]], records: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    """Every number that reads the live flag, from one version of the records."""
    from ml import demotion, live_accuracy, live_monitor, nextfix, promotion

    ev = nextfix.evaluate(p3, nextfix.MODEL_VERSION)
    live = live_monitor.live_status(p3)
    status = demotion.demotion_status(p3, ev.get("range_hits"), live=live["error"])
    return {
        "live_days": len(live_monitor.live_days(p3)),
        "accuracy_section": live_accuracy.summary(p3, []).get("after_us_close"),
        "live_only_monitor": live["error"],
        "live_range_monitor": live["coverage"],
        "window_rules": {k: status[k] for k in ("error", "direction", "range")},
        "would_demote": {k: bool(v) for k, v in status["demote"].items()},
        "challengers": {
            name: {
                k: v
                for k, v in promotion.compare(p3, folds, cid=name).items()
                if k in ("n", "gain_estimate", "lower_bound", "lower_bound_clears", "status")
            }
            for name, folds in records.items()
        },
    }


def w2_block(folds: list[dict[str, Any]], unpublished: set[str]) -> dict[str, Any]:
    """W2's one look was taken on 2027-01-01 (w2-read.yml run 53167686847) on all its days. The same numbers
    without the unpublished evenings, for description only: the look is not repeated."""
    from scripts.w2_read import _bucket_stats

    def stats(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
        return _bucket_stats(rows) if rows else None

    days = {str(f["d0"]) for f in folds}
    return {
        "of_its_days_unpublished": sorted(days & unpublished),
        "all_days": stats(folds),
        "published_days_only": stats([f for f in folds if str(f["d0"]) not in unpublished]),
    }


def report(
    p3: list[dict[str, Any]],
    records: dict[str, list[dict[str, Any]]],
    w2: list[dict[str, Any]],
    unpublished: set[str],
) -> dict[str, Any]:
    from ml import nextfix

    fixed = {k: nextfix.mark_unpublished(v, unpublished) for k, v in records.items()}
    p3_fixed = nextfix.mark_unpublished(p3, unpublished)
    changed = [a["d0"] for a, b in zip(p3, p3_fixed, strict=True) if a != b]
    return {
        "evenings_changed": changed,
        "other_fields_changed": sum(
            {k: v for k, v in a.items() if k != "retro"}
            != {k: v for k, v in b.items() if k != "retro"}
            for a, b in zip(p3, p3_fixed, strict=True)
        ),
        "before": state(p3, records),
        "after": state(p3_fixed, fixed),
        "range_test_w2": w2_block(w2, unpublished),
    }


def shard_main() -> dict[str, Any]:  # pragma: no cover - needs decrypted data
    from ml import nextfix, nextfix_w2

    unpublished = nextfix.unpublished_days()
    if unpublished is None:
        raise SystemExit("the unpublished-days file cannot be read")
    records = {
        "ensemble": nextfix.load_oos(nextfix.OOS_PATH),
        **nextfix.load_variant_folds(nextfix.DATA_DIR),
    }
    w2 = json.loads((nextfix.DATA_DIR / nextfix_w2.W2_PATH.name).read_text(encoding="utf-8"))
    return report(nextfix.load_oos(nextfix.P3_OOS_PATH), records, w2["folds"], unpublished)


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
        text = json.dumps(shard_main(), indent=1, default=float)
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
            "script": "scripts/analysis_unpublished_evenings.py",
        }
        Path(a.out).write_text(json.dumps(rep, indent=1) + "\n", encoding="utf-8")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
