"""A judge that is not an Ollama model (a separate Claude reader): make its blind files, read its answers back.

    python scripts/lang_blind.py make ta DIR                       # DIR/RUBRIC.txt, DIR/in_1.json ...
    python scripts/lang_blind.py read ta DIR claude-sonnet Anthropic   # from DIR/out_1.json ...

`make` mixes the calibration cases of scripts/lang_judge.py into the real lines, shuffled (seed 42) and
unlabelled, so the reader cannot tell which lines are tests. Give the reader DIR and nothing else. `read` applies
the same keep rule as for every other judge and adds the answers to reports/lang_<code>/, where
`lang_judge.py analyze` picks them up. LLM consensus, not native review.
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lang_judge as lj

SIZE = 101  # lines in one file


def load(path: Path) -> dict | list:
    return json.loads(path.read_text(encoding="utf-8"))


def mixed(code: str) -> tuple[dict, list[tuple[str, str, dict]]]:
    """The case file, and (question id, "case" or "line", entry) in the shuffled order; the same every time."""
    src = lj.ROOT / "reports" / f"lang_{code}"
    spec = load(src / "cases.json")
    rows = [("case", c) for c in spec["cases"]] + [("line", i) for i in load(src / "items.json")]
    random.Random(42).shuffle(rows)
    return spec, [(f"q{n:03d}", kind, r) for n, (kind, r) in enumerate(rows)]


def make(code: str, out: Path) -> None:
    spec, rows = mixed(code)
    out.mkdir(parents=True, exist_ok=True)
    lines = [{"id": q, "kind": r["kind"], "en": r["en"], "text": r["text"]} for q, _, r in rows]
    for n in range(0, len(lines), SIZE):
        lj.save(out / f"in_{n // SIZE + 1}.json", lines[n : n + SIZE])
    rubric = lj.RUBRIC.split("CONTEXT:")[0].replace("Judge ONE candidate", "Judge each candidate")
    text = rubric.format(language=spec["language"], glossary=spec["glossary"])
    (out / "RUBRIC.txt").write_text(text, encoding="utf-8", newline="\n")
    print(len(lines), "lines written to", out)


def read(code: str, folder: Path, name: str, family: str) -> bool:
    _, rows = mixed(code)
    answers: dict = {}
    for p in sorted(folder.glob("out_*.json")):
        answers |= load(p)
    good: list[bool] = []
    bad: list[bool] = []
    unread, cases, judgments = 0, [], {}
    for q, kind, r in rows:
        a = answers.get(q, {})
        s = lj.scores(a)
        if kind == "line":
            judgments[r["id"]] = {
                "en": r["en"],
                "text": r["text"],
                "scores": s,
                "note": a.get("note"),
            }
            continue
        unread += s is None
        if "fails" in r:
            ok = s is not None and s[r["fails"]] < lj.PASS_MIN
            bad.append(ok)
            cases.append({"case": r["id"], "scores": s, "caught": ok, "note": a.get("note")})
        else:
            cells = [s is not None and s[x] >= lj.PASS_MIN for x in lj.CRITERIA]
            good += cells
            cases.append(
                {"case": r["id"], "scores": s, "passed": all(cells), "note": a.get("note")}
            )
    v = lj.verdict(good, bad, unread)
    src = lj.ROOT / "reports" / f"lang_{code}"
    lj.save(
        src / "calibration.json",
        {**load(src / "calibration.json"), name: {"family": family, **v, "rows": cases}},
    )
    lj.save(src / f"judgments_{name}.json", judgments)
    print(
        name,
        v,
        "lines",
        len(judgments),
        "unread",
        sum(j["scores"] is None for j in judgments.values()),
    )
    return v["kept"]


if __name__ == "__main__":
    command, code, folder, *rest = sys.argv[1:]
    if command == "make":
        make(code, Path(folder))
    else:
        sys.exit(0 if read(code, Path(folder), *rest) else 1)
