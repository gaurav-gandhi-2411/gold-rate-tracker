"""Take ADR 082's looks on the runner (the bands once, P4 up to three times), each once, and announce the outcome.

    python scripts/adr082_look_run.py --record RECORD.json [--folds FOLDS.json] [--dry-run]
    python scripts/adr082_look_run.py --check-done          # exit 0 = no look is left to take

The record is encrypted (ADR 060), so only a workflow can read it: ``adr082-look.yml`` runs this daily, as
``w2-read.yml`` does for ADR 074. The rules are ``scripts/look_adr082.py``'s and nothing here changes them:

  * before a look's registered number of paired days it prints that count and nothing else (the look tool
    counts before it reads a price);
  * the look day is the first target day with enough paired fixes, which depends on counts alone, and
    later entries are left out;
  * a taken look is saved as ONE ops-log entry (source ``dated-looks``), and only then printed as one
    ``ADR082-RESULT`` line (aggregates only, never an entry or a price). If the entry cannot be saved the
    run fails and prints no result. ``scripts/look_outcomes.py`` turns the entry into one plain line of the
    next daily summary;
  * P4's looks (60, 100 and 150 days, Interpretation 6) come in order. The entry also says which windows have
    passed so far; the next look tests the others, and there is none once both have passed. If that cannot be
    read, nothing is computed;
  * a look already announced, or whose result is committed under ``reports/``, is not computed again. If the
    ops log cannot be read nothing is computed and the run fails.

It promotes nothing. ``scripts/apply_adr082_look.py`` turns a result into the promotion change.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
# `python scripts/x.py` puts only scripts/ on the path; ``ml`` is in the root
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT)]

import ops_log

SOURCE = "dated-looks"  # = scripts/dated_look_record.py SOURCE
P4_LOOKS = (60, 100, 150)  # = look_adr082.P4_LOOKS, which needs numpy (a test compares them)
LOOKS = ("bands", *(f"p4-{n}" for n in P4_LOOKS))
RESULT_FILES = {"bands": "adr082_band_look.json"} | {
    f"p4-{n}": f"adr082_p4_look_{n}.json" for n in P4_LOOKS
}
RESULT_TAG = "ADR082-RESULT"
WINDOW_WORDS = {"after_us_close": "after the US close", "after_morning_rate": "in the morning"}
PASSED = re.compile(r"passed so far=(none|[a-z_]+(?:\+[a-z_]+)?)$")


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


def passed_so_far(ops_text: str, reports: Path) -> set[str]:
    """The windows P4 has passed in, from every look taken. Raises when a taken look does not say."""
    said: dict[str, set[str]] = {}
    for line in ops_text.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict) or e.get("source") != SOURCE:
            continue
        for k in LOOKS[1:]:
            m = PASSED.search(str(e.get("body", ""))) if e.get("title") == title(k) else None
            if m:
                said[k] = set() if m[1] == "none" else set(m[1].split("+"))
    for k in LOOKS[1:]:
        if (reports / RESULT_FILES[k]).exists():
            r = json.loads((reports / RESULT_FILES[k]).read_text(encoding="utf-8"))
            said[k] = set(r["passed_before"]) | set(r["promoted_in"])
    taken = (announced(ops_text) or set()) | committed(reports)
    won = set().union(*said.values())
    if set(said) != taken - {"bands"} or not won <= set(WINDOW_WORDS):
        raise ValueError("a taken P4 look does not say which windows passed")
    return won


def left_to_take(ops_text: str, reports: Path) -> list[str]:
    """The looks still to come, in order; none for P4 once it has passed in both windows."""
    done = (announced(ops_text) or set()) | committed(reports)
    p4_over = passed_so_far(ops_text, reports) == set(WINDOW_WORDS)
    return [k for k in LOOKS if k not in done and not (p4_over and k != "bands")]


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
    later = [n for n in P4_LOOKS if n > res["look"]]
    if won:
        head = "P4 PASSED " + " and ".join(WINDOW_WORDS[w] for w in won)
    elif later:
        head = f"P4 has not passed yet, nothing changes and the next look is at {later[0]} days"
    else:
        head = "P4 did not pass and nothing changes, this was the last look"
    return head + ": " + ", ".join(one(w) for w in res["windows"])


def detail(look: str, res: dict[str, Any]) -> str:
    """The test numbers for the ops log, after the sentence."""
    rows = res["bands"] if look == "bands" else res["windows"]
    text = ", ".join(f"{k}: DM p={r['dm']['p']:.5f} n={r['dm']['n']}" for k, r in rows.items())
    if look == "bands":
        return text
    won = [w for w in WINDOW_WORDS if w in res["passed_before"] or w in res["promoted_in"]]
    return f"{text}, passed so far={'+'.join(won) or 'none'}"


def _summary(env: dict[str, str], text: str) -> None:
    path = env.get("GITHUB_STEP_SUMMARY", "")
    if not path:
        return
    try:
        with Path(path).open("a", encoding="utf-8") as fh:
            fh.write(f"### ADR 082 looks\n\n{text}\n\n")
    except OSError:
        print("adr082-look: could not write the job summary")


def _save(look: str, body: str, env: dict[str, str], gh: ops_log.GhFn) -> bool:
    """Save the look's ops-log entry; True only when it is known to be there."""
    repo = env.get("GITHUB_REPOSITORY", "")
    if not repo:
        return False
    entry = ops_log.entry_json(SOURCE, title(look), body, env, datetime.now(UTC))
    try:
        ops_log.append_entry(entry, repo, f"ops-log: {SOURCE}: {title(look)} [skip ci]", gh)
        return True
    except ops_log.OpsLogWriteError as exc:
        print(f"adr082-look: ops log write failed ({type(exc).__name__})")
    return look in (announced(_read_ops(env, gh)) or set())  # a timed-out write may have landed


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
        return 1
    done = told | committed(reports)
    try:
        passed = passed_so_far(ops_text or "", reports)
    except (ValueError, KeyError, TypeError) as exc:
        print(
            f"adr082-look: {type(exc).__name__}: a taken P4 look is unreadable; nothing computed",
            file=out,
        )
        return 1
    rc = 0
    lines = []
    p4_open = True  # a later P4 look waits for the one before it
    for look in LOOKS:
        if look in done:
            lines.append(f"{look}: look already taken")
            continue
        if look != "bands" and (not p4_open or len(passed) == len(WINDOW_WORDS)):
            continue
        try:
            if look == "bands":
                res = lk.band_look(rec, folds)
            else:
                res = lk.p4_look(rec, folds, int(look[3:]), tuple(sorted(passed)))
        except lk.TooEarlyError as exc:
            lines.append(f"{'bands' if look == 'bands' else 'p4'}: counts only, {exc}")
            p4_open = p4_open and look == "bands"
            continue
        except Exception as exc:  # its text could hold a price, and this log is public
            lines.append(f"{look}: FAILED ({type(exc).__name__}); nothing announced")
            rc = 1
            p4_open = p4_open and look == "bands"
            continue
        text = band_sentence(res) if look == "bands" else p4_sentence(res)
        body = f"{look}: {text}; {detail(look, res)}"
        if not dry_run and not _save(look, body, env, gh):
            lines.append(f"{look}: the look could not be saved in the ops log; result not printed")
            rc = 1
            p4_open = p4_open and look == "bands"
            continue
        if look != "bands":
            passed |= set(res["promoted_in"])
        blob = json.dumps(res, sort_keys=True, separators=(",", ":"), default=float)
        print(f"{RESULT_TAG} {look} {blob}", file=out)
        lines.append(f"{look}: NEW LOOK {text}")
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
        if ops_text is None:
            print("ops log unreadable")
            return 2
        try:
            left = left_to_take(ops_text, ROOT / "reports")
        except (ValueError, KeyError, TypeError):
            print("a taken P4 look is unreadable")
            return 2
        print(f"looks still to take: {', '.join(left) or 'none'}")
        return 1 if left else 0
    from ml import nextfix

    if args.record is None or not args.record.exists():
        print("adr082-look: no record file")
        return 1
    rec = json.loads(args.record.read_text(encoding="utf-8"))
    folds = nextfix.load_oos(args.folds or nextfix.P3_OOS_PATH)
    if not folds:  # load_oos gives [] for a missing or still encrypted file: not "0 paired days"
        print("adr082-look: no live model record; nothing computed")
        return 1
    return process(rec, folds, ops_text, ROOT / "reports", env, sys.stdout, args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
