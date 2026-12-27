"""Take ADR 082's two looks on the runner, each once, and announce the outcome.

    python scripts/adr082_look_run.py --record RECORD.json [--folds FOLDS.json] [--dry-run]
    python scripts/adr082_look_run.py --check-done          # exit 0 = both looks taken

The record is encrypted (ADR 060), so only a workflow can read it: ``adr082-look.yml`` runs this daily, as
``w2-read.yml`` does for ADR 074. The rules are ``scripts/look_adr082.py``'s and nothing here changes them:

  * before a look's registered number of paired days it prints that count and nothing else (the look tool
    counts before it reads a price);
  * the look day is the first target day with enough paired fixes, which depends on counts alone, and
    later entries are left out, so a repeated run gives the same answer;
  * a taken look is printed as one ``ADR082-RESULT`` line (aggregates only, never an entry or a price) and
    recorded as ONE ops-log entry (source ``dated-looks``). ``scripts/look_outcomes.py`` turns that entry
    into one plain line of the next daily summary;
  * a look already announced, or whose result is committed under ``reports/``, is not computed again. If the
    ops log cannot be read nothing is computed.

It promotes nothing. ``scripts/apply_adr082_look.py`` turns a result into the promotion change.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ops_log

ROOT = Path(__file__).resolve().parent.parent
SOURCE = "dated-looks"  # = scripts/dated_look_record.py SOURCE
LOOKS = ("bands", "p4")
RESULT_FILES = {"bands": "adr082_band_look.json", "p4": "adr082_p4_look.json"}
RESULT_TAG = "ADR082-RESULT"
WINDOW_WORDS = {"after_us_close": "after the US close", "after_morning_rate": "in the morning"}


def title(look: str) -> str:
    return f"look taken: adr082:{look}"


def announced(ops_text: str | None) -> set[str] | None:
    """The looks with an ops-log entry of ours; None when the log could not be read (never guessed)."""
    if ops_text is None:
        return None
    titles = set()
    for line in ops_text.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict) and e.get("source") == SOURCE:
            titles.add(str(e.get("title", "")))
    return {k for k in LOOKS if title(k) in titles}


def committed(reports: Path) -> set[str]:
    return {k for k in LOOKS if (reports / RESULT_FILES[k]).exists()}


def _pct(x: float) -> str:
    return f"{100 * x:.0f}%"


def band_sentence(res: dict[str, Any]) -> str:
    """The outcome with its measured numbers. No semicolon: the daily summary keeps what precedes one."""

    def one(name: str) -> str:
        b = res["bands"][name]
        return f"{name} held {_pct(b['coverage'])} at {b['width_ratio']:.2f}x today's width"

    days = f"over {res['paired_days']} days (aim 80%)"
    won = res["promoted"]
    if won:
        return f"the narrower range PASSED, {days} {one(won)}"
    return f"no narrower range passed and nothing changes, {days} " + ", ".join(
        one(name) for name in res["bands"]
    )


def p4_sentence(res: dict[str, Any]) -> str:
    def one(w: str) -> str:
        r = res["windows"][w]
        return (
            f"{WINDOW_WORDS[w]} {100 * r['mae_ln_p4']:.2f}% miss against {100 * r['mae_ln_live']:.2f}%"
            f" over {r['paired_days']} days"
        )

    won = res["promoted_in"]
    head = (
        "P4 PASSED " + " and ".join(WINDOW_WORDS[w] for w in won)
        if won
        else "P4 did not pass and nothing changes"
    )
    return head + ": " + ", ".join(one(w) for w in res["windows"])


def detail(look: str, res: dict[str, Any]) -> str:
    """The test numbers for the ops log, after the sentence."""
    rows = res["bands"] if look == "bands" else res["windows"]
    return ", ".join(f"{k}: DM p={r['dm']['p']:.4f} n={r['dm']['n']}" for k, r in rows.items())


def _summary(env: dict[str, str], text: str) -> None:
    path = env.get("GITHUB_STEP_SUMMARY", "")
    if not path:
        return
    try:
        with Path(path).open("a", encoding="utf-8") as fh:
            fh.write(f"### ADR 082 looks\n\n{text}\n\n")
    except OSError:
        print("adr082-look: could not write the job summary")


def process(
    rec: dict[str, Any],
    folds: list[dict[str, Any]],
    ops_text: str | None,
    reports: Path,
    env: dict[str, str],
    out: Any,
    dry_run: bool = False,
    gh: ops_log.GhFn = ops_log.run_gh,
) -> int:
    import look_adr082 as lk  # numpy: not on the runner's own python, where --check-done runs

    told = announced(ops_text)
    if told is None:
        print("adr082-look: ops log unreadable; nothing computed", file=out)
        return 0
    done = told | committed(reports)
    rc = 0
    lines = []
    for look in LOOKS:
        if look in done:
            lines.append(f"{look}: look already taken")
            continue
        try:
            res = (lk.band_look if look == "bands" else lk.p4_look)(rec, folds)
        except lk.TooEarlyError as exc:
            lines.append(f"{look}: counts only, {exc}")
            continue
        except Exception as exc:  # its text could hold a price, and this log is public
            lines.append(f"{look}: FAILED ({type(exc).__name__}); nothing announced")
            rc = 1
            continue
        text = band_sentence(res) if look == "bands" else p4_sentence(res)
        blob = json.dumps(res, sort_keys=True, separators=(",", ":"), default=float)
        print(f"{RESULT_TAG} {look} {blob}", file=out)
        lines.append(f"{look}: NEW LOOK {text}")
        if not dry_run:
            body = f"{look}: {text}; {detail(look, res)}"
            ops_log.record(SOURCE, title(look), body, environ=env, stream=out, gh=gh)
    print("\n".join(f"adr082-look: {x}" for x in lines), file=out)
    _summary(env, "\n".join(f"- {x}" for x in lines))
    return rc


def _read_ops(env: dict[str, str], gh: ops_log.GhFn = ops_log.run_gh) -> str | None:
    repo = env.get("GITHUB_REPOSITORY", "")
    if not repo:
        return None
    try:
        got = ops_log.read_remote(repo, gh)
    except ops_log.OpsLogWriteError:
        return None
    return got[1] if got else ""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--record", type=Path)
    ap.add_argument("--folds", type=Path)
    ap.add_argument("--check-done", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="compute, but record nothing")
    args = ap.parse_args(argv)
    env = dict(os.environ)
    ops_text = _read_ops(env)
    if args.check_done:
        told = announced(ops_text)
        if told is None:
            print("ops log unreadable")
            return 2
        left = [k for k in LOOKS if k not in told | committed(ROOT / "reports")]
        print(f"looks still to take: {', '.join(left) or 'none'}")
        return 1 if left else 0
    from ml import nextfix

    if args.record is None or not args.record.exists():
        print("adr082-look: no record file")
        return 1
    rec = json.loads(args.record.read_text(encoding="utf-8"))
    folds = nextfix.load_oos(args.folds or nextfix.P3_OOS_PATH)
    return process(rec, folds, ops_text, ROOT / "reports", env, sys.stdout, args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
