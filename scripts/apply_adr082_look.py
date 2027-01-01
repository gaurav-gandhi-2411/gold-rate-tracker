"""Turn a taken ADR 082 look into the change that carries out its outcome (ADR 082, Interpretations 1-6).

    python scripts/apply_adr082_look.py --look bands --result RESULT.json --merge-day 2027-01-05 \\
        --sw-version v130-20270105-narrower-range
    python scripts/apply_adr082_look.py --look p4-60 --result RESULT.json      # or p4-100, p4-150

RESULT.json is the ``ADR082-RESULT`` line of the look's run (scripts/adr082_look_run.py). Both outcomes commit
it as ``reports/adr082_band_look.json`` or ``reports/adr082_p4_look_<days>.json``.

  * a band passed: ``PROMOTED_BAND`` and ``PROMOTED_BAND_ON`` (the first target day after the merge day) in
    ``ml/adr082_live.py``, and ``narrowing_range`` on in ``flags.js`` with a new page version. That is the
    narrowing card, a range only (GG pre-approved, 2026-12-27);
  * P4 passed in a window: ``PROMOTED_P4`` names it, beside a window that passed at an earlier look;
  * nothing passed: only the result file is written.

It decides nothing: the winner is worked out again from the result's own numbers and must agree with what the
result says, and ``tests/test_adr082_promotion.py`` lets the switches be on only for a committed winner.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import adr082_look_run as run
import look_adr082 as lk

ROOT = Path(__file__).resolve().parent.parent
LIVE = "ml/adr082_live.py"


def winner(look: str, res: dict[str, Any]) -> list[str]:
    """What the frozen rules promote, from the result's numbers. Raises when the result disagrees."""
    if (
        res["rule_sha256"] != lk.RULE_SHA256
        or res["interpretation_2_sha256"] != lk.INTERPRETATION_2_SHA256
    ):
        raise ValueError("the result was made under another rule")
    if look == "bands":
        if res["interpretation_1_sha256"] != lk.INTERPRETATION_1_SHA256:
            raise ValueError("the result was made under another rule")
        if set(res["bands"]) != set(lk.BANDS) or res["paired_days"] < lk.BAND_DAYS_NEEDED:
            raise ValueError("not a complete band look")
        judged = {}
        for name, b in res["bands"].items():
            lo, hi = lk.wilson(b["coverage"] * res["paired_days"], res["paired_days"])
            ok = (
                lk.COVERAGE_RANGE[0] <= b["coverage"] <= lk.COVERAGE_RANGE[1]
                and lo <= lk.NOMINAL <= hi
                and b["mean_width_ln"] / res["live"]["mean_width_ln"] <= lk.WIDTH_MAX_RATIO
                and b["mean_winkler"] < res["live"]["mean_winkler"]
                and b["dm"]["p"] < lk.DM_P_MAX
            )
            judged[name] = {"passes": ok, "mean_winkler": b["mean_winkler"]}
        won = lk.pick(judged)
        if won != res["promoted"]:
            raise ValueError(f"the result says {res['promoted']}, its numbers say {won}")
        return [won] if won else []
    if res.get("interpretation_6_sha256") != lk.INTERPRETATION_6_SHA256:
        raise ValueError("the result was made under another rule")
    need, before = res["look"], res["passed_before"]
    if (
        look != f"p4-{need}"
        or not res["windows"]
        or sorted([*before, *res["windows"]]) != sorted(lk.P4_WINDOWS)
        or any(min(r["paired_days"], r["dm"]["n"]) < need for r in res["windows"].values())
    ):
        raise ValueError("not a complete P4 look")
    wins = lk.p4_passes({w: r["dm"]["p"] for w, r in res["windows"].items()}, need)
    if wins != res["promoted_in"]:
        raise ValueError(f"the result says {res['promoted_in']}, its numbers say {wins}")
    return wins


def first_target_day(merge_day: date) -> str:
    """The first weekday after the merge day: the first PM fix whose issue slots all come after it."""
    d = merge_day + timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d.isoformat()


def _swap(root: Path, edits: list[tuple[str, str, str]]) -> None:
    """Make every (file, pattern, new text) edit, or raise before any file is written."""
    texts: dict[str, str] = {}
    for rel, pattern, new in edits:
        text = texts.get(rel) or (root / rel).read_bytes().decode("utf-8")
        texts[rel], n = re.subn(pattern, lambda _m, new=new: new, text, flags=re.MULTILINE)
        if n != 1:
            raise ValueError(f"{rel}: expected one line like {pattern!r} (is it on already?)")
    for rel, text in texts.items():
        (root / rel).write_bytes(text.encode("utf-8"))


def _p4_line(windows: list[str]) -> str:
    names = ", ".join(f'"{w}"' for w in windows)
    return f"PROMOTED_P4: frozenset[str] = frozenset({'{' + names + '}' if names else ''})"


def apply(look: str, res: dict[str, Any], root: Path, merge_day: date | None) -> list[str]:
    """Write the outcome into ``root`` and return the winner(s). Nothing is written on a bad result."""
    won = winner(look, res)
    if won and look == "bands":
        if merge_day is None:
            raise ValueError("a promoted band needs --merge-day")
        band, on = r"^PROMOTED_BAND: str \| None = ", r"^PROMOTED_BAND_ON: str \| None = "
        day = first_target_day(merge_day)
        _swap(
            root,
            [
                (LIVE, band + r"None\b", f'PROMOTED_BAND: str | None = "{won[0]}"'),
                (LIVE, on + r"None\b", f'PROMOTED_BAND_ON: str | None = "{day}"'),
                ("flags.js", r"^  narrowing_range: false,", "  narrowing_range: true,"),
            ],
        )
    elif won:
        on = [w for w in lk.P4_WINDOWS if w in won or w in res["passed_before"]]
        # the switch must name exactly the windows that passed before, or the earlier look was never applied
        _swap(
            root,
            [(LIVE, "^" + re.escape(_p4_line(res["passed_before"])) + r"(?=\s|$)", _p4_line(on))],
        )
    (root / "reports" / run.RESULT_FILES[look]).write_text(
        json.dumps(res, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )
    return won


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--look", choices=run.LOOKS, required=True)
    ap.add_argument("--result", type=Path, required=True)
    ap.add_argument("--merge-day", type=date.fromisoformat, help="UTC day the change is merged")
    ap.add_argument("--sw-version", help="the page's new version; needed when a band is promoted")
    args = ap.parse_args(argv)
    res = json.loads(args.result.read_text(encoding="utf-8"))
    page = bool(winner(args.look, res)) and args.look == "bands"
    if page and not (args.merge_day and args.sw_version):
        ap.error("a promoted band needs --merge-day and --sw-version")
    won = apply(args.look, res, ROOT, args.merge_day)
    if page:  # flags.js is a page asset: a returning visitor gets it only with a new version
        for cmd in (["scripts/bump_sw_version.py", args.sw_version], ["scripts/build_hi_page.py"]):
            subprocess.run([sys.executable, *cmd], cwd=ROOT, check=True)
    print(f"ADR 082 {args.look}: promoted {won or 'nothing'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
