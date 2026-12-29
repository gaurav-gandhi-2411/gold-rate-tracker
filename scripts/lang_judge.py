"""Blind LLM judging of a new site language, and first: can the local models judge that language at all?

LLM consensus, NOT native review. Zero spend: local Ollama models only, temperature 0, seed 42.

    python scripts/lang_judge.py calibrate ta gemma2:9b qwen3:30b-a3b ...
    node scripts/lang_items.js ta        # every string of i18n-ta.js -> items.json
    python scripts/lang_judge.py judge ta gemma2:9b ...    # resumable; a changed string is judged again
    python scripts/lang_judge.py analyze ta                # agreement.json + contested.md

reports/lang_<code>/cases.json holds the language's name, a compact glossary and constructed cases with known
answers: good lines, and lines with one planted error each (opposite meaning, missing number, broken agreement,
wrong script, rejected term). A judge sees only the English, the candidate, the context and the glossary.

The rule, fixed on 2026-12-28 before the first run. A judge is kept only if
  * at least 90% of all its answers are right (the Hindi audit's rule), and
  * at least 90% of the good lines' answers pass, and
  * at least 80% of the planted errors are caught, and
  * every answer could be read.
The second and third parts are new: good lines give most of the answers, so a judge that passes everything
scores high on the first part alone. A language goes ahead only with kept judges from at least two families.

A line is agreed when every kept judge gives it 4 or 5 on all four questions, and contested otherwise.
`analyze` takes the names of kept judges that were not run (too big for the computer's memory, say). They
are named in the result, and the judges that are left must still come from two families.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CRITERIA = ("natural", "correct", "glossary", "grammar")
PASS_MIN = 4  # 1-5 scale; >= 4 counts as pass
SEED = 42
MIN_ALL, MIN_GOOD, MIN_BAD, MIN_FAMILIES = 0.90, 0.90, 0.80, 2

FAMILIES = {
    "gemma2:9b": "Google Gemma",
    "gemma3:4b": "Google Gemma",
    "llama3.1:8b": "Meta Llama",
    "qwen3:8b": "Alibaba Qwen",
    "qwen3:30b-a3b": "Alibaba Qwen",
    "qwen2.5:14b": "Alibaba Qwen",
    "devstral-small-2:latest": "Mistral",
}

RUBRIC = """You are a careful native {language} reader reviewing text for an Indian gold-jewellery buyer's \
website. Judge ONE candidate {language} string against its English source.

Score each criterion 1-5 (5 = excellent, 1 = clearly bad):
- natural: sounds like everyday {language} a shopper would use, not a literal/textbook translation.
- correct: faithful to the English meaning, fits the context (button vs sentence vs banner), keeps every \
{{placeholder}} and number, adds no claim the English does not make.
- glossary: uses the glossary terms below wherever the concept appears (a rejected term = low score).
- grammar: grammatical, correct spelling, verb and number agreement, punctuation.

GLOSSARY:
{glossary}

CONTEXT: kind={kind}; screen={screen}
ENGLISH SOURCE: {en}
CANDIDATE {upper}: {text}

Answer ONLY with JSON: {{"natural": n, "correct": n, "glossary": n, "grammar": n, "note": "<=12 words"}}"""


def wait_turn(model: str) -> None:
    """Two programs using two models make Ollama reload one for every call (15 s a line, for both).

    Wait while a model that is not ours is loaded; Ollama drops it five minutes after its last use.
    """
    while True:
        with urllib.request.urlopen("http://localhost:11434/api/ps", timeout=30) as r:
            loaded = [m["name"] for m in json.loads(r.read())["models"]]
        if all(name == model for name in loaded):
            return
        time.sleep(20)


def ask(model: str, prompt: str) -> dict:
    wait_turn(model)
    body = json.dumps(
        {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0, "seed": SEED, "num_predict": 200},
            **({"think": False} if model.startswith("qwen3") else {}),
        }
    ).encode()
    req = urllib.request.Request(
        "http://localhost:11434/api/generate",
        data=body,
        headers={"Content-Type": "application/json"},
    )
    for attempt in range(4):  # Ollama 500s transiently while swapping models
        try:
            with urllib.request.urlopen(req, timeout=900) as r:
                raw = json.loads(r.read())["response"]
            break
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError):
            if attempt == 3:
                return {"parse_error": "request failed"}
            time.sleep(20)
    m = re.search(r"\{.*\}", re.sub(r"<think>.*?</think>", "", raw, flags=re.S), flags=re.S)
    try:
        return json.loads(m.group(0)) if m else {"parse_error": raw[:200]}
    except json.JSONDecodeError:
        return {"parse_error": raw[:200]}


def scores(r: dict) -> dict[str, int] | None:
    try:
        s = {c: int(r[c]) for c in CRITERIA}
    except (KeyError, TypeError, ValueError):
        return None
    return s if all(1 <= v <= 5 for v in s.values()) else None


def verdict(good: list[bool], bad: list[bool], unread: int) -> dict:
    """The keep rule above, from the per-answer results. Pure."""
    both = good + bad
    share = {
        "all": sum(both) / len(both),
        "good_passed": sum(good) / len(good),
        "errors_caught": sum(bad) / len(bad),
    }
    kept = (
        share["all"] >= MIN_ALL
        and share["good_passed"] >= MIN_GOOD
        and share["errors_caught"] >= MIN_BAD
        and unread == 0
    )
    return {
        **{k: round(v, 3) for k, v in share.items()},
        "n_good": len(good),
        "n_errors": len(bad),
        "unread": unread,
        "kept": kept,
    }


def calibrate(code: str, models: list[str]) -> bool:
    out = ROOT / "reports" / f"lang_{code}"
    spec = json.loads((out / "cases.json").read_text(encoding="utf-8"))
    path = out / "calibration.json"
    result = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    for m in models:
        good: list[bool] = []
        bad: list[bool] = []
        unread, rows, t0 = 0, [], time.time()
        for c in spec["cases"]:
            r = ask(
                m,
                RUBRIC.format(
                    language=spec["language"], upper=spec["language"].upper(), glossary=spec["glossary"],
                    kind=c["kind"], screen="main page", en=c["en"], text=c["text"],
                ),
            )  # fmt: skip
            s = scores(r)
            unread += s is None
            if "fails" in c:  # one planted error, judged on its own criterion only
                ok = s is not None and s[c["fails"]] < PASS_MIN
                bad.append(ok)
                rows.append({"case": c["id"], "scores": s, "caught": ok, "note": r.get("note")})
            else:
                cells = [s is not None and s[x] >= PASS_MIN for x in CRITERIA]
                good += cells
                rows.append(
                    {"case": c["id"], "scores": s, "passed": all(cells), "note": r.get("note")}
                )
        v = verdict(good, bad, unread)
        result[m] = {"family": FAMILIES[m], **v, "rows": rows}
        path.write_text(
            json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n"
        )
        print(m, v, f"{time.time() - t0:.0f}s", flush=True)
    kept = {m: v["family"] for m, v in result.items() if v["kept"]}
    ok = len(set(kept.values())) >= MIN_FAMILIES
    print(f"{spec['language']}: kept {sorted(kept)}; can be judged: {ok}")
    return ok


def judge(code: str, models: list[str]) -> None:
    out = ROOT / "reports" / f"lang_{code}"
    spec = json.loads((out / "cases.json").read_text(encoding="utf-8"))
    items = json.loads((out / "items.json").read_text(encoding="utf-8"))
    for m in models:
        path = out / f"judgments_{m.replace(':', '_')}.json"
        old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        new, t0 = {}, time.time()
        for n, it in enumerate(items):
            seen = old.get(it["id"])
            if seen and seen["text"] == it["text"] and seen["en"] == it["en"] and seen["scores"]:
                new[it["id"]] = seen
                continue
            r = ask(
                m,
                RUBRIC.format(
                    language=spec["language"], upper=spec["language"].upper(), glossary=spec["glossary"],
                    kind=it["kind"], screen="main page", en=it["en"], text=it["text"],
                ),
            )  # fmt: skip
            new[it["id"]] = {
                "en": it["en"],
                "text": it["text"],
                "scores": scores(r),
                "note": r.get("note"),
            }
            save(path, {**old, **new})  # what is done so far, and the not yet revisited old answers
            if n % 25 == 0:
                print(m, n, "/", len(items), f"{time.time() - t0:.0f}s", flush=True)
        save(path, new)
        unread = sum(v["scores"] is None for v in new.values())
        print(
            m, "done:", len(new), "lines,", unread, "unread", f"{time.time() - t0:.0f}s", flush=True
        )


def save(path: Path, data: dict) -> None:
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n"
    )


def passed(j: dict) -> bool:
    return j["scores"] is not None and min(j["scores"].values()) >= PASS_MIN


def kappa(a: list[bool], b: list[bool]) -> float | None:
    """Agreement beyond chance; None when a judge gave one answer throughout, where it means nothing."""
    n = len(a)
    pa, pb = sum(a) / n, sum(b) / n
    if pa in (0, 1) or pb in (0, 1):
        return None
    pe = pa * pb + (1 - pa) * (1 - pb)
    return round((sum(x == y for x, y in zip(a, b, strict=True)) / n - pe) / (1 - pe), 3)


def analyze(code: str, left_out: list[str]) -> None:
    out = ROOT / "reports" / f"lang_{code}"
    items = json.loads((out / "items.json").read_text(encoding="utf-8"))
    cal = json.loads((out / "calibration.json").read_text(encoding="utf-8"))
    able = [m for m, v in cal.items() if v["kept"]]
    kept = [m for m in able if m not in left_out]
    if len({cal[m]["family"] for m in kept}) < MIN_FAMILIES:
        raise SystemExit(f"judges {kept} are not from {MIN_FAMILIES} families")
    votes = {}
    for m in kept:
        path = out / f"judgments_{m.replace(':', '_')}.json"
        votes[m] = json.loads(path.read_text(encoding="utf-8"))
        for it in items:  # a missing or outdated answer must never read as a pass
            if votes[m].get(it["id"], {}).get("text") != it["text"]:
                raise SystemExit(
                    f"{m} has not judged the current text of {it['id']}; run judge first"
                )
    ids = [it["id"] for it in items]
    ok = {m: [passed(votes[m][i]) for i in ids] for m in kept}
    fails = {i: [m for m in kept if not passed(votes[m][i])] for i in ids}
    result = {
        "label": "LLM consensus, not native review",
        "judges": {m: cal[m]["family"] for m in kept},
        "dropped_at_calibration": [m for m, v in cal.items() if not v["kept"]],
        "able_but_not_run": [m for m in able if m in left_out],
        "lines": len(ids),
        "agreed": sum(not f for f in fails.values()),
        "contested_by_one": sum(len(f) == 1 for f in fails.values()),
        "contested_by_more": sum(len(f) > 1 for f in fails.values()),
        "pass_rate": {m: round(sum(v) / len(v), 3) for m, v in ok.items()},
        "pairs": [
            {
                "judges": [a, b],
                "same_answer": round(
                    sum(x == y for x, y in zip(ok[a], ok[b], strict=True)) / len(ids), 3
                ),
                "kappa": kappa(ok[a], ok[b]),
            }
            for n, a in enumerate(kept)
            for b in kept[n + 1 :]
        ],
    }
    save(out / "agreement.json", result)
    lines = ["| Line | English | Text | Flagged by |", "|---|---|---|---|"]
    for it in sorted(items, key=lambda x: -len(fails[x["id"]])):
        if fails[it["id"]]:
            why = "; ".join(
                f"{m} {[votes[m][it['id']]['scores'][c] for c in CRITERIA] if votes[m][it['id']]['scores'] else 'unread'}"
                f": {votes[m][it['id']]['note']}"
                for m in fails[it["id"]]
            )
            lines.append(
                "| "
                + " | ".join(
                    x.replace("|", "/") for x in (f"`{it['id']}`", it["en"], it["text"], why)
                )
                + " |"
            )
    head = (
        f"# Contested lines ({code})\n\nLLM consensus, not native review. Every line that at least one kept judge "
        "scored below 4 on a question. Scores are in the order natural, correct, glossary, grammar.\n\n"
    )
    (out / "contested.md").write_text(
        head + "\n".join(lines) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(result, ensure_ascii=False, indent=1))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("command", choices=["calibrate", "judge", "analyze"])
    ap.add_argument("code")
    ap.add_argument("models", nargs="*")
    a = ap.parse_args(argv)
    unknown = [m for m in a.models if m not in FAMILIES]
    if unknown or (a.command != "analyze" and not a.models):
        ap.error(f"name judges from {sorted(FAMILIES)}; got {a.models}")
    if a.command == "judge":
        judge(a.code, a.models)
        return 0
    if a.command == "analyze":
        analyze(a.code, a.models)
        return 0
    return 0 if calibrate(a.code, a.models) else 1


if __name__ == "__main__":
    sys.exit(main())
