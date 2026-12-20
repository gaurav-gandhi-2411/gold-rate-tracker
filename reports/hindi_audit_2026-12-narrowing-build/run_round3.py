"""Round 3 of the blind Hindi check: the narrowing card's FINAL build strings (i18n.js nr* keys).

Reuses scripts/hindi_audit_judge.py (rubric, glossary, calibration cases, judge loop) unchanged,
pointing its OUT at this scratch directory. Judges: llama3.1:8b (Meta), qwen2.5:14b (Alibaba),
gemma3:4b (Google), as in round 2; Claude is judged separately by a blind subagent.

Usage: python run_round3.py <repo root> <out dir>
"""

from __future__ import annotations

import json
import random
import re
import sys
from pathlib import Path

repo, out = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(repo / "scripts"))
import hindi_audit_judge as hj

hj.OUT = out
hj.JUDGES.update(
    {"qwen2.5:14b": "Alibaba Qwen", "gemma3:4b": "Google Gemma", "llama3.1:8b": "Meta Llama"}
)
MODELS = ["llama3.1:8b", "qwen2.5:14b", "gemma3:4b"]

KIND = {
    "nrTitle": "heading",
    "nrUpdated": "short label",
    "nrLead": "sentence",
    "nrRowsAria": "screen-reader label",
    "nrRowHours": "short label",
    "nrLatest": "badge",
    "nrNote": "sentence",
    "nrLiveRecord": "sentence",
    "nrLoading": "status message",
    "nrError": "error message",
    "nrRetry": "button",
    "nrEmpty": "sentence",
    "nrEmptyNext": "sentence",
    "nrEmptyNeutral": "sentence",
}


def strings(text: str) -> tuple[dict[str, str], dict[str, str]]:
    found: list[tuple[str, str]] = []
    for line in text.splitlines():
        m = re.match(r"\s*(nr[A-Za-z]+): (?:\(\{[^}]*\}\) => `(.*)`|\"(.*)\"),", line)
        if m:
            found.append((m.group(1), m.group(2) if m.group(2) is not None else m.group(3)))
    n = len(KIND)
    assert len(found) == 2 * n, len(found)
    en, hi = dict(found[:n]), dict(found[n:])
    assert set(en) == set(hi) == set(KIND)

    def tok(s: str) -> str:
        return re.sub(r"\$\{(\w+)\}", r"{\1}", s)

    return {k: tok(v) for k, v in en.items()}, {k: tok(v) for k, v in hi.items()}


def main() -> None:
    out.mkdir(parents=True, exist_ok=True)
    en, hi = strings((repo / "i18n.js").read_text(encoding="utf-8"))
    keys = list(KIND)
    random.Random(hj.SEED).shuffle(keys)  # author-blind order
    items = [
        {
            "id": f"b{i + 1:02d}",
            "key": k,
            "kind": KIND[k],
            "screen": "main page",
            "which": "new",
            "en": en[k],
            "hi": hi[k],
        }
        for i, k in enumerate(keys)
    ]
    (out / "items.json").write_text(
        json.dumps(items, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    hj.calibrate(MODELS)
    for m in MODELS:
        hj.judge(m, "all")
    print("done", flush=True)


if __name__ == "__main__":
    main()
