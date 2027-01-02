"""Do two sets of installed libraries read the stored parquet files the same way?

    python scripts/parquet_compare_versions.py digest OUT.json [--root DIR] [--rewrite DIR]
    python scripts/parquet_compare_versions.py compare REFERENCE.json OTHER.json LABEL [--content-only]

``digest`` runs once in each environment (the lock file before the change and after it) and writes, per file, the
row count, a hash of the arrow schema and a hash of every value, dtype and index entry. ``--rewrite`` also writes
each file again with this environment, so the other one can read it back. ``compare`` prints row counts and
"match" or "MISMATCH" and exits 1 unless everything matches.

The files are real data and the log is public: no value, no hash and no error text is printed, only file names, row
counts, class names of errors and the verdict (GG, 2027-01-02). The digests stay on the runner.

The files are every parquet path in scripts/data_crypt.py's REGISTRY plus the two committed history seeds. A file
that is not there is a mismatch, not a skip.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.data_crypt import REGISTRY

PLAIN = ("data/history_seed_inr22k_label.parquet", "data/history_seed_inr22k_proxy.parquet")
FILES = tuple(p for p in REGISTRY if p.endswith(".parquet")) + PLAIN


def digest_one(path: Path, rewrite: Path | None) -> dict[str, object]:
    import pandas as pd
    import pyarrow.parquet as pq

    try:
        df = pd.read_parquet(path)
        schema = f"{pq.read_schema(path).remove_metadata()}"
        shape = f"{list(df.columns)}|{[str(t) for t in df.dtypes]}|{df.index.dtype}|{df.index.name}"
        h = hashlib.sha256(shape.encode())
        h.update(pd.util.hash_pandas_object(df, index=True).to_numpy().tobytes())
        if rewrite is not None:
            rewrite.parent.mkdir(parents=True, exist_ok=True)
            df.to_parquet(rewrite)
        return {
            "rows": len(df),
            "schema": hashlib.sha256(schema.encode()).hexdigest(),
            "content": h.hexdigest(),
        }
    except Exception as exc:  # the class name only: an arrow error can quote a value
        return {"error": type(exc).__name__}


def compare(ref: dict, other: dict, label: str, schema: bool = True) -> tuple[bool, list[str]]:
    ok, lines = True, []
    keys = ("rows", "schema", "content") if schema else ("rows", "content")
    for f in FILES:
        a, b = ref.get(f, {"error": "not digested"}), other.get(f, {"error": "not digested"})
        if "error" in a or "error" in b:
            ok = False
            lines.append(
                f"{label}: {f}: MISMATCH, unreadable ({a.get('error', 'ok')} / {b.get('error', 'ok')})"
            )
            continue
        same = {k: a[k] == b[k] for k in keys}
        ok &= all(same.values())
        said = ", ".join(f"{k} {'match' if v else 'MISMATCH'}" for k, v in same.items())
        lines.append(f"{label}: {f}: {a['rows']} / {b['rows']} rows; {said}")
    return ok, lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("digest")
    d.add_argument("out", type=Path)
    d.add_argument("--root", type=Path, default=ROOT)
    d.add_argument("--rewrite", type=Path)
    c = sub.add_parser("compare")
    c.add_argument("reference", type=Path)
    c.add_argument("other", type=Path)
    c.add_argument("label")
    # A rewritten file's stored schema may differ from the original's with the same data (#3353).
    c.add_argument("--content-only", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "digest":
        import pandas as pd
        import pyarrow as pa

        out = {f: digest_one(a.root / f, a.rewrite / f if a.rewrite else None) for f in FILES}
        a.out.write_text(json.dumps(out), encoding="utf-8")
        print(f"pyarrow {pa.__version__}, pandas {pd.__version__}: {len(out)} files digested")
        return 0
    ok, lines = compare(
        json.loads(a.reference.read_text("utf-8")),
        json.loads(a.other.read_text("utf-8")),
        a.label,
        not a.content_only,
    )
    print("\n".join(lines))
    print(f"{a.label}: {'ALL MATCH' if ok else 'MISMATCH'} ({len(lines)} files)")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
