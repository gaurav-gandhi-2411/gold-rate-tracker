"""Throwaway: run the blind language judges on GitHub runners (CPU), because the laptop's GPU is in use.

Shards: <lang>--<model>--<part>. Hindi: the items in reports/hindi_new/items.json, plus the judge's own calibration
cases. Tamil: the lines of reports/lang_ta whose answers are missing or outdated. Same prompts, seed and settings as
scripts/hindi_audit_judge.py and scripts/lang_judge.py. LLM consensus, not native review.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import hindi_audit_judge as hj
import lang_judge as lj

VERSION = "v0.40.12"  # the laptop's version, whose answers these are compared with
SHA = "f8adcb7e08d272283a4bd3abc18cf581afe37e64b2aee04fda4f407f215485ba"
URL = f"https://github.com/ollama/ollama/releases/download/{VERSION}/ollama-linux-amd64.tar.zst"
PARTS = {
    ("hi", "gemma2:9b"): 2,
    ("hi", "llama3.1:8b"): 2,
    ("ta", "gemma2:9b"): 2,
    ("ta", "qwen2.5:14b"): 3,
}


def shards() -> list[str]:
    return [
        f"{c}--{m.replace(':', '_')}--{k}of{n}" for (c, m), n in PARTS.items() for k in range(n)
    ]


def serve(model: str) -> None:
    home = Path(os.environ["RUNNER_TEMP"]) / "ollama"
    home.mkdir()
    tar = home / "o.tar.zst"
    urllib.request.urlretrieve(URL, tar)
    got = hashlib.sha256(tar.read_bytes()).hexdigest()
    if got != SHA:
        raise SystemExit(f"unexpected download: {got}")
    subprocess.run(["tar", "--zstd", "-xf", str(tar), "-C", str(home)], check=True)
    tar.unlink()
    exe = str(home / "bin" / "ollama")
    subprocess.Popen([exe, "serve"], env={**os.environ, "OLLAMA_MODELS": str(home / "models")})
    for _ in range(60):
        try:
            urllib.request.urlopen("http://localhost:11434/api/version", timeout=5).read()
            break
        except OSError:
            time.sleep(1)
    subprocess.run(
        [exe, "pull", model], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )


def hindi(model: str) -> list[dict]:
    items = json.loads((ROOT / "reports/hindi_new/items.json").read_text(encoding="utf-8"))
    return [{**i, "text": i["hi"]} for i in items]


def tamil(model: str) -> list[dict]:
    d = ROOT / "reports/lang_ta"
    items = json.loads((d / "items.json").read_text(encoding="utf-8"))
    old = json.loads((d / f"judgments_{model.replace(':', '_')}.json").read_text(encoding="utf-8"))

    def fresh(i: dict) -> bool:
        s = old.get(i["id"])
        return bool(s and s["text"] == i["text"] and s["en"] == i["en"] and s["scores"])

    return [i for i in items if not fresh(i)]


def run(shard: str, out: Path) -> None:
    code, name, part = shard.split("--")
    model = name.replace("_", ":")
    k, n = map(int, part.split("of"))
    todo = (hindi if code == "hi" else tamil)(model)[k::n]
    out.mkdir(parents=True, exist_ok=True)
    print(shard, len(todo), "lines", flush=True)
    serve(model)
    got, t0 = {}, time.time()
    if code == "hi":
        language, glossary = "Hindi", hj.GLOSSARY
    else:
        spec = json.loads((ROOT / "reports/lang_ta/cases.json").read_text(encoding="utf-8"))
        language, glossary = spec["language"], spec["glossary"]
    for it in todo:
        r = lj.ask(
            model,
            lj.RUBRIC.format(
                language=language, upper=language.upper(), glossary=glossary, kind=it["kind"],
                screen=it.get("screen", "main page") if code == "hi" else "main page", en=it["en"], text=it["text"],
            ),
        )  # fmt: skip
        got[it["id"]] = {
            "en": it["en"],
            "text": it["text"],
            "scores": lj.scores(r),
            "note": r.get("note"),
        }
        print(it["id"], got[it["id"]]["scores"], f"{time.time() - t0:.0f}s", flush=True)
        (out / f"{shard}.json").write_text(
            json.dumps(got, ensure_ascii=False, indent=1), encoding="utf-8"
        )
    if not todo:
        (out / f"{shard}.json").write_text("{}", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--list-shards", action="store_true")
    ap.add_argument("--shard")
    ap.add_argument("--out")
    ap.add_argument("--aggregate")
    a = ap.parse_args()
    if a.list_shards:
        print(json.dumps(shards()))
    elif a.shard:
        run(a.shard, Path(a.out))
    else:
        rep: dict[str, dict] = {}
        for p in sorted(Path(a.aggregate).rglob("*.json")):
            code, name, _ = p.stem.split("--")
            rep.setdefault(f"{code}|{name.replace('_', ':')}", {}).update(
                json.loads(p.read_text(encoding="utf-8"))
            )
        Path(a.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
        print({k: len(v) for k, v in rep.items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
