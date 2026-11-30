"""ADR 074 W2 range read: counts only until the frozen 40 forward days, then the one pre-registered read.

    python scripts/w2_read.py --record data/nextfix_w2_bandbucket_oos.json [--dry-run]
    python scripts/w2_read.py --check-done          # exit 0 = the read has been announced

W2 (``p3_bandbucket``, ml/nextfix_w2.py) is a shadow range for P3. ADR 074 freezes how it is judged:
coverage of the nominal 80% with a 95% Wilson interval (adequate if the interval contains 0.80) and mean
range width at most 10% above P3's on the same days, with at least 40 forward decision days before any
statement, each bucket also reported on its own. Nothing about W2 is read before then.

* Before 40 forward days this prints the fold count and the days still needed. It touches no coverage
  field and computes no coverage, width or interval (a test pins that with a record that has none).
* From 40 days it computes the frozen read once, prints aggregates only (never a fold or a price), writes
  ONE ops-log line (source ``dated-looks``, title ``look taken: adr074:w2_range``) unless one exists, and
  adds a job-summary section. Later runs find the line and stop before computing anything.
* It refuses to compute if the spec in this file no longer hashes to the value recorded in ADR 074.
* The read is descriptive. W2 never changes the live range; a pass only makes it eligible for a code PR
  and an ADR 072 amendment, which is GG's decision.

Run by ``w2-read.yml`` on the runner (the record is encrypted, ADR 060). Stdlib plus scripts/ops_log.py.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from pathlib import Path
from typing import Any

import ops_log

SOURCE = "dated-looks"  # = scripts/dated_look_record.py SOURCE
TITLE = "look taken: adr074:w2_range"
# The frozen specification of ADR 074 (docs/adr/074-weakness-shadows-preregistration.md), verbatim.
SPEC: dict[str, Any] = {
    "w1": {"m_clip": [1.0, 2.0], "min_folds": 30, "window": 60},
    "w2": {"bucket_split": "median_abs_ret_over_vol_60", "min_bucket_folds": 15},
    "w3": {"feasibility_by": "2026-10-23", "min_mondays": 15, "split": "sunday_open"},
    "coverage_nominal": 0.8,
    "width_cap": 1.1,
    "min_forward_days_w2": 40,
}
SPEC_SHA256 = "f6a3fe6c50cc17997e2844441e49737bd3be0f32cd990ddde44b2daf77801cb0"
MIN_DAYS = int(SPEC["min_forward_days_w2"])
NOMINAL = float(SPEC["coverage_nominal"])
WIDTH_CAP = float(SPEC["width_cap"])
Z95 = 1.959964


def spec_hash() -> str:
    blob = json.dumps(SPEC, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()


def wilson(k: int, n: int, z: float = Z95) -> list[float]:
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def _folds(record: Any) -> list[dict[str, Any]]:
    if not isinstance(record, dict):
        return []
    return [f for f in record.get("folds", []) if isinstance(f, dict) and "d0" in f]


def counts(record: Any) -> dict[str, Any]:
    """The only thing computed before the frozen day count: how many forward folds exist."""
    folds = _folds(record)
    return {"n": len(folds), "need": MIN_DAYS, "open": len(folds) >= MIN_DAYS}


def _bucket_stats(folds: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(folds)
    k2 = sum(1 for f in folds if f["covered_w2"])
    w2 = sum(float(f["width_w2"]) for f in folds)
    w3 = sum(float(f["width_p3"]) for f in folds)
    return {
        "n": n,
        "coverage_w2": round(k2 / n, 4),
        "wilson95_w2": wilson(k2, n),
        "coverage_p3": round(sum(1 for f in folds if f["covered_p3"]) / n, 4),
        "width_ratio_w2_over_p3": round(w2 / w3, 4) if w3 > 0 else None,
    }


def read(record: Any) -> dict[str, Any]:
    """The frozen read. Called only when ``counts(record)['open']``; computes the coverage and width."""
    folds = _folds(record)
    total = _bucket_stats(folds)
    lo, hi = total["wilson95_w2"]
    ratio = total["width_ratio_w2_over_p3"]
    covers = lo <= NOMINAL <= hi
    narrow = ratio is not None and ratio <= WIDTH_CAP
    if covers and narrow:
        verdict = (
            f"W2 range adequate: coverage {total['coverage_w2']} (Wilson95 {lo}-{hi} contains {NOMINAL}), "
            f"width {ratio} of P3's (cap {WIDTH_CAP})"
        )
    else:
        why = []
        if not covers:
            why.append(f"Wilson95 {lo}-{hi} does not contain {NOMINAL}")
        if not narrow:
            why.append(f"width {ratio} of P3's is above the cap {WIDTH_CAP}")
        verdict = f"W2 range not adequate: {'; '.join(why)}"
    by_bucket = {}
    for name in sorted({str(f.get("bucket", "")) for f in folds}):
        by_bucket[name] = _bucket_stats([f for f in folds if str(f.get("bucket", "")) == name])
    return {"verdict": verdict, "total": total, "by_bucket": by_bucket}


def announced(ops_text: str | None) -> bool | None:
    """True/False from the ops log; None when it could not be read (never guessed)."""
    if ops_text is None:
        return None
    for line in ops_text.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict) and e.get("source") == SOURCE and e.get("title") == TITLE:
            return True
    return False


def _read_ops(env: dict[str, str], gh: ops_log.GhFn = ops_log.run_gh) -> str | None:
    repo = env.get("GITHUB_REPOSITORY", "")
    if not repo:
        return None
    try:
        got = ops_log.read_remote(repo, gh)
    except ops_log.OpsLogWriteError:
        return None
    return got[1] if got else ""


def _summary(env: dict[str, str], text: str, out) -> None:
    path = env.get("GITHUB_STEP_SUMMARY", "")
    if not path:
        return
    try:
        with Path(path).open("a", encoding="utf-8") as fh:
            fh.write(f"### ADR 074 W2 range read\n\n{text}\n\n")
    except OSError:
        print("w2-read: could not write the job summary", file=out)


def process(
    record: Any,
    ops_text: str | None,
    dry_run: bool,
    env: dict[str, str],
    out,
    gh: ops_log.GhFn = ops_log.run_gh,
) -> int:
    if spec_hash() != SPEC_SHA256:
        print(
            "w2-read: REFUSED, the frozen ADR 074 spec no longer hashes to its recorded value",
            file=out,
        )
        return 0
    c = counts(record)
    if not c["open"]:
        line = f"counts only: {c['n']} of {c['need']} forward decision days; nothing is read before {c['need']}"
        print(f"w2-read: {line}", file=out)
        _summary(env, line, out)
        return 0
    if announced(ops_text) is not False:
        why = "already announced" if announced(ops_text) else "ops log unreadable; nothing computed"
        print(f"w2-read: {why}", file=out)
        _summary(env, why, out)
        return 0
    r = read(record)
    body = f"{r['verdict']}; n={r['total']['n']}; buckets " + ", ".join(
        f"{k}: n={v['n']} cov {v['coverage_w2']}" for k, v in r["by_bucket"].items()
    )
    print(f"w2-read: {body}", file=out)
    _summary(env, f"NEW READ {body}", out)
    if dry_run:
        print(f"w2-read (dry run): would record {TITLE}: {body}", file=out)
    else:
        ops_log.record(SOURCE, TITLE, f"w2_range: {body}", environ=env, stream=out, gh=gh)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--record", type=Path)
    ap.add_argument("--check-done", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    env = dict(os.environ)
    ops_text = _read_ops(env)
    if args.check_done:
        state = announced(ops_text)
        print({True: "announced", False: "not announced", None: "ops log unreadable"}[state])
        return {True: 0, False: 1, None: 2}[state]
    if args.record is None or not args.record.exists():
        print("w2-read: no record file; nothing to read")
        return 0
    try:
        record = json.loads(args.record.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        print("w2-read: the record is unreadable; nothing read")
        return 0
    return process(record, ops_text, args.dry_run, env, sys.stdout)


if __name__ == "__main__":
    sys.exit(main())
