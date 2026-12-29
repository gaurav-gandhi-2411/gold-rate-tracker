"""Take ADR 088's one look at the silver forecast, once, on the runner.

    python scripts/adr088_look_run.py --record data/adr088_shadow.json [--dry-run]

The record is encrypted (ADR 060), so only its own workflow can read it: ``shadow-088.yml`` runs this after the
record is stored. The scoring is the registered one, unchanged: ``scripts/analysis_silver_088.score``, and for the
second range of addendum 1 ``scripts/analysis_silver_088b``, whose ``decide`` names what goes on the page:

  * before 20 target dates it prints that count and nothing else, without reading a rate or a forecast's error;
  * the look is on the first 20 dates; later ones are left out, so a late run gives the same answer;
  * a taken look is saved as ONE ops-log line and only then printed, as one ``ADR088-RESULT`` line: averages over
    dates, never an entry or a rate. If it cannot be saved, the run fails and prints no result;
  * an announced look is not announced again. Its result line is printed on every run until it is committed as
    ``reports/adr088/look.json``, so a run that dies after saving cannot lose it: the first 20 dates and their
    logged entries never change, so it is the same result. Once committed, nothing is computed;
  * if the ops log cannot be read, nothing is computed and the run fails.

It puts nothing on the page.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT)]

import adr082_look_run as gold
import ops_log

TITLE = "look taken: adr088:silver"
RESULT = "reports/adr088/look.json"
RESULT_TAG = "ADR088-RESULT"


def announced(ops_text: str | None) -> bool | None:
    """Whether the ops log has our line; None when the log could not be read (never guessed)."""
    if ops_text is None:
        return None
    for line in ops_text.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict) and e.get("source") == gold.SOURCE and e.get("title") == TITLE:
            return True
    return False


def sentence(res: dict[str, Any]) -> str:
    """The outcome with its measured numbers. No semicolon: the daily summary keeps what precedes one."""
    tried = {m: r for m, r in res["models"].items() if m != "hold"}
    won = res["promoted"]
    m = won["version"] if won else min(tried, key=lambda k: tried[k]["mae_pct"])
    r = tried[m]
    held = res["second"]["models"][m] if won and won["range"] == "second" else r
    head = "PASSED" if won else "did not pass and nothing changes"
    return (
        f"the silver forecast {head}, over {res['dates']} days: {'' if won else 'its best version had '}"
        f"{r['mae_pct']:.2f}% miss against {res['models']['hold']['mae_pct']:.2f}% for no change, "
        f"range held {100 * held['coverage']:.0f}% (aim 80%)"
    )


def detail(res: dict[str, Any]) -> str:
    def failed(r: dict[str, Any]) -> str:
        return "+".join(g for g, ok in r["gates"].items() if not ok) or "none"

    won = res["promoted"]
    return ", ".join(
        [f"promoted={won['version'] + '/' + won['range'] if won else 'none'}"]
        + [
            f"{m}: p={r['p_point']:.4f}/{r['p_band']:.4f} width={r['width_ratio']:.2f}x failed={failed(r)} "
            f"second range: held={100 * b['coverage']:.0f}% p={max(b['p_band'].values()):.4f} failed={failed(b)}"
            for m, r in res["models"].items()
            if m != "hold"
            for b in [res["second"]["models"][m]]
        ]
    )


def _save(body: str, env: dict[str, str], gh: ops_log.GhFn) -> bool:
    """Save the ops-log line; True only when it is known to be there."""
    repo = env.get("GITHUB_REPOSITORY", "")
    if not repo:
        return False
    entry = ops_log.entry_json(gold.SOURCE, TITLE, body, env, datetime.now(UTC))
    try:
        ops_log.append_entry(entry, repo, f"ops-log: {gold.SOURCE}: {TITLE} [skip ci]", gh)
        return True
    except ops_log.OpsLogWriteError as exc:
        print(f"adr088-look: ops log write failed ({type(exc).__name__})")
    return bool(announced(gold._read_ops(env, gh)))  # a timed-out write may have landed


def process(
    path: Path,
    ops_text: str | None,
    root: Path,
    env: dict[str, str],
    dry_run: bool = False,
    gh: ops_log.GhFn = ops_log.run_gh,
) -> int:
    from ml import shadow_088 as sh
    from scripts.analysis_silver_088 import score
    from scripts.analysis_silver_088b import decide, score_second

    told = announced(ops_text)
    if told is None:
        print("adr088-look: ops log unreadable; nothing computed")
        return 1
    if (root / RESULT).exists():
        print("adr088-look: look already taken")
        return 0
    rec = sh.load_record(path)
    counts = sh.count_summary(rec)
    if counts["dates"] < counts["needed"]:
        print(
            f"adr088-look: counts only, {counts['dates']} days; the look needs {counts['needed']}"
        )
        return 0
    try:
        one = score(rec["entries"], dates=counts["needed"])
        two = score_second(rec["entries"], dates=counts["needed"])
        res = {
            "rule_sha256": rec["rule_sha256"],
            **one,
            "second": {"rule_b_sha256": rec["rule_b_sha256"], **two},
            "promoted": decide(one, two),
        }
        body = f"silver: {sentence(res)}; {detail(res)}"
    except Exception as exc:  # its text could hold a rate, and this log is public
        print(f"adr088-look: FAILED ({type(exc).__name__}); nothing announced")
        return 1
    if not told and not dry_run and not _save(body, env, gh):
        print("adr088-look: the look could not be saved in the ops log; result not printed")
        return 1
    print(RESULT_TAG, json.dumps(res, sort_keys=True, separators=(",", ":"), default=float))
    print(f"adr088-look: {'look taken earlier,' if told else 'NEW LOOK'} {sentence(res)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--record", type=Path, required=True)
    ap.add_argument("--dry-run", action="store_true", help="compute, but record nothing")
    args = ap.parse_args(argv)
    if not args.record.exists():
        print("adr088-look: no record file")
        return 1
    env = dict(os.environ)
    return process(args.record, gold._read_ops(env), ROOT, env, args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
