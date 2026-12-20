from __future__ import annotations

import json
import sys
from pathlib import Path

out = Path(sys.argv[1])
items = json.loads((out / "items.json").read_text(encoding="utf-8"))
cal = json.loads((out / "calibration.json").read_text(encoding="utf-8"))
kept = [m for m, r in cal.items() if r["kept"]] + ["claude"]
dropped = [m for m, r in cal.items() if not r["kept"]]
print("calibration:", {m: (r["accuracy"], r["kept"]) for m, r in cal.items()})
J = {}
for f in out.glob("judgments_*.jsonl"):
    rows = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
    J[rows[0]["model"]] = {r["id"]: r for r in rows}
C = ("natural", "correct", "glossary", "grammar")
summary = {
    "kept_judges": kept,
    "dropped_judges": dropped,
    "per_judge_pass_rate": {},
    "contested": [],
}
for m in kept + dropped:
    cells = [
        J[m][i["id"]]["scores"][c] >= 4
        for i in items
        if J.get(m, {}).get(i["id"], {}).get("scores")
        for c in C
    ]
    parse_fail = sum(1 for i in items if not J.get(m, {}).get(i["id"], {}).get("scores"))
    summary["per_judge_pass_rate"][m] = {
        "pass_cells": sum(cells),
        "cells": len(cells),
        "parse_failures": parse_fail,
    }
all_pass = 0
for i in items:
    fails = {}
    for m in kept:
        s = J.get(m, {}).get(i["id"], {}).get("scores")
        if s is None:
            fails[m] = "no score"
            continue
        bad = {c: s[c] for c in C if s[c] < 4}
        if bad:
            fails[m] = {"scores": bad, "note": J[m][i["id"]].get("note")}
    if fails:
        summary["contested"].append(
            {"id": i["id"], "key": i["key"], "en": i["en"], "hi": i["hi"], "flags": fails}
        )
    else:
        all_pass += 1
summary["items"] = len(items)
summary["passed_by_every_kept_judge"] = all_pass
(out / "summary_r3.json").write_text(
    json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
)
print(json.dumps(summary, ensure_ascii=False, indent=1))
