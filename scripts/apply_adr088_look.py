"""Turn ADR 088's taken look into the change that carries out its outcome.

    python scripts/apply_adr088_look.py --result RESULT.json --sw-version v140-20270128-silver-forecast

RESULT.json is the ``ADR088-RESULT`` line of the look's run (scripts/adr088_look_run.py). It is committed as
``reports/adr088/look.json`` either way. If a version passed, ``PROMOTED`` in ``ml/silver_live.py`` names it and the
page's flag ``silver_forecast`` goes on with a new page version (GG approved this in advance on 2026-12-28). If none
passed, nothing else changes.

It decides nothing: the winner is worked out again from the result's own numbers and must agree with the result.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT)]

from apply_adr082_look import _swap
from look_adr082 import wilson
from ml.experiment_family_088 import RULE, RULE_SHA256

VERSIONS = ("fit", "one", "half")


def winner(res: dict[str, Any]) -> str | None:
    """The version the frozen rule promotes, from the result's numbers. Raises when the result disagrees."""
    look = RULE["look"]
    n = res["dates"]
    if res["rule_sha256"] != RULE_SHA256 or set(res["models"]) != {*VERSIONS, "hold"}:
        raise ValueError("the result was made under another rule")
    if n != look["min_dates"]:
        raise ValueError("not the registered look: it has another number of days")
    p_max = 0.05 / len(VERSIONS)
    low, high = look["band"]["coverage"]
    hold = res["models"]["hold"]
    passed = {}
    for name in VERSIONS:
        r = res["models"][name]
        lo, hi = wilson(r["coverage"] * n, n)
        if (
            r["p_point"] <= p_max
            and r["p_band"] <= p_max
            and r["mae_pct"] < hold["mae_pct"]
            and r["interval_score_pct"] < hold["interval_score_pct"]
            and low <= r["coverage"] <= high
            and lo <= 0.80 <= hi
            and r["width_pct"] <= 1.10 * hold["width_pct"]
        ):
            passed[name] = r["mae_pct"]
    won = min(passed, key=lambda k: passed[k]) if passed else None
    if won != res["winner"]:
        raise ValueError(f"the result says {res['winner']}, its numbers say {won}")
    return won


def apply(res: dict[str, Any], root: Path) -> str | None:
    """Write the outcome into ``root`` and return the winner. Nothing is written on a bad result."""
    won = winner(res)
    if won:
        _swap(
            root,
            [
                (
                    "ml/silver_live.py",
                    r"^PROMOTED: str \| None = None\b",
                    f'PROMOTED: str | None = "{won}"',
                ),
                ("flags.js", r"^  silver_forecast: false,", "  silver_forecast: true,"),
            ],
        )
    out = root / "reports" / "adr088" / "look.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return won


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--result", type=Path, required=True)
    ap.add_argument("--sw-version", help="the page's new version; needed when a version passed")
    args = ap.parse_args(argv)
    res = json.loads(args.result.read_text(encoding="utf-8"))
    if winner(res) and not args.sw_version:
        ap.error("a passed look needs --sw-version")
    won = apply(res, ROOT)
    if won:  # flags.js is a page asset: a returning visitor gets it only with a new version
        for cmd in (["scripts/bump_sw_version.py", args.sw_version], ["scripts/build_hi_page.py"]):
            subprocess.run([sys.executable, *cmd], cwd=ROOT, check=True)
    print(f"ADR 088: promoted {won or 'nothing'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
