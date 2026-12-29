"""Turn ADR 088's taken look into the change that carries out its outcome.

    python scripts/apply_adr088_look.py --result RESULT.json --sw-version v140-20270128-silver-forecast

RESULT.json is the ``ADR088-RESULT`` line of the look's run (scripts/adr088_look_run.py). It is committed as
``reports/adr088/look.json`` either way. If a version passed, ``PROMOTED`` in ``ml/silver_live.py`` names it with
the range it is shown with (ADR 088's or addendum 1's), and the page's flag ``silver_forecast`` goes on with a new page version (GG approved this in advance on 2026-12-28). If none
passed, nothing else changes.

It decides nothing: the outcome is worked out again from the result's own numbers and must agree with the result.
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
from ml.experiment_family_088b import RULE_B, RULE_B_SHA256

VERSIONS = ("fit", "one", "half")
P_RANGE = 0.05 / (2 * len(VERSIONS))  # addendum 1: every test of either range


def _held(r: dict[str, Any], n: int, low: float, high: float) -> bool:
    lo, hi = wilson(r["coverage"] * n, n)
    return low <= r["coverage"] <= high and lo <= 0.80 <= hi


def _first_passes(res: dict[str, Any], v: str) -> bool:
    """ADR 088's own gates, as registered."""
    r, hold = res["models"][v], res["models"]["hold"]
    return (
        _point_passes(res, v)
        and r["p_band"] <= 0.05 / len(VERSIONS)
        and r["interval_score_pct"] < hold["interval_score_pct"]
        and _held(r, res["dates"], *RULE["look"]["band"]["coverage"])
        and r["width_pct"] <= 1.10 * hold["width_pct"]
    )


def _point_passes(res: dict[str, Any], v: str) -> bool:
    r = res["models"][v]
    return r["p_point"] <= 0.05 / len(VERSIONS) and r["mae_pct"] < res["models"]["hold"]["mae_pct"]


def _second_passes(res: dict[str, Any], v: str) -> bool:
    """Addendum 1's gates: against both ranges for no change."""
    two = res["second"]
    r = two["models"][v]
    return _held(r, res["dates"], *RULE_B["look"]["second_range"]["coverage"]) and all(
        r["p_band"][k] <= P_RANGE
        and r["interval_score_pct"] < hold["interval_score_pct"]
        and r["width_pct"] <= 1.10 * hold["width_pct"]
        for k, hold in two["hold"].items()
    )


def outcome(res: dict[str, Any]) -> tuple[str, str] | None:
    """The version and the range that the two frozen rules promote. Raises when the result disagrees."""
    n = res["dates"]
    two = res["second"]
    if res["rule_sha256"] != RULE_SHA256 or two["rule_b_sha256"] != RULE_B_SHA256:
        raise ValueError("the result was made under another rule")
    if set(res["models"]) != {*VERSIONS, "hold"} or set(two["models"]) != set(VERSIONS):
        raise ValueError("the result has other versions")
    if set(two["hold"]) != {"first", "second"}:
        raise ValueError("the second range was not compared with both ranges for no change")
    if n != RULE["look"]["min_dates"] or two["dates"] != n:
        raise ValueError("not the registered look: it has another number of days")
    mae = {v: res["models"][v]["mae_pct"] for v in VERSIONS}
    first = [v for v in VERSIONS if _first_passes(res, v)]
    won = min(first, key=mae.__getitem__) if first else None
    if won != res["winner"]:
        raise ValueError(f"the result says {res['winner']}, its numbers say {won}")
    ranges: dict[str, dict[str, float]] = {v: {} for v in VERSIONS}
    for v in first:  # the addendum's stricter p, on top of ADR 088's own gates
        if res["models"][v]["p_band"] <= P_RANGE:
            ranges[v]["first"] = res["models"][v]["interval_score_pct"]
    for v in VERSIONS:
        if _point_passes(res, v) and _second_passes(res, v):
            ranges[v]["second"] = two["models"][v]["interval_score_pct"]
    able = [v for v in VERSIONS if ranges[v]]
    got = None
    if able:
        v = min(able, key=mae.__getitem__)
        got = (v, min(ranges[v], key=ranges[v].__getitem__))
    said = res["promoted"] and (res["promoted"]["version"], res["promoted"]["range"])
    if got != said:
        raise ValueError(f"the result promotes {said}, its numbers promote {got}")
    return got


def apply(res: dict[str, Any], root: Path) -> tuple[str, str] | None:
    """Write the outcome into ``root`` and return it. Nothing is written on a bad result."""
    won = outcome(res)
    if won:
        _swap(
            root,
            [
                (
                    "ml/silver_live.py",
                    r"^PROMOTED: tuple\[str, str\] \| None = None\b",
                    f'PROMOTED: tuple[str, str] | None = ("{won[0]}", "{won[1]}")',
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
    if outcome(res) and not args.sw_version:
        ap.error("a passed look needs --sw-version")
    won = apply(res, ROOT)
    if won:  # flags.js is a page asset: a returning visitor gets it only with a new version
        for cmd in (["scripts/bump_sw_version.py", args.sw_version], ["scripts/build_hi_page.py"]):
            subprocess.run([sys.executable, *cmd], cwd=ROOT, check=True)
    print(f"ADR 088: promoted {' with range '.join(won) if won else 'nothing'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
