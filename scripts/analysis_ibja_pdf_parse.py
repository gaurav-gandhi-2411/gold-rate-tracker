"""Real IBJA 30-day PDF through the installed pdfplumber, compared with the stored rates (GG, 2026-12-17).

#4767 moved pdfplumber 0.11.10 -> 0.11.11 (and pypdfium2 5.12.1 -> 5.15.2). The repo's IBJA tests use
a fake pdfplumber, so they cannot show the real parse still works. This fetches the live archive PDF
with ``ml.ibja._fetch_pdf_frame`` (the production path), parses it with whatever the lock installed, and
compares every rate cell with ``data/ibja_rates.parquet`` (decrypted on CI) for the same date.

Prints aggregates only: counts, the max absolute difference, the date span. No rate or row is printed.
Contract: scripts/analysis_<name>.py in .github/workflows/analysis.yml (one shard, "all").
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SHARDS = ["all"]
TOLERANCE = 0.005  # stored rates are rupees with at most 2 decimals


def compare(pdf, store) -> dict:
    """Per-cell comparison of the PDF frame with the store on shared dates (both ibja_rates schema)."""
    import math

    cols = [c for c in pdf.columns if c.startswith(("am_", "pm_"))]
    store_by_date = {str(r["date"])[:10]: r for _, r in store.iterrows()} if not store.empty else {}
    out = {
        "n_pdf_rows": len(pdf),
        "n_dates_in_store": 0,
        "n_dates_not_in_store": 0,
        "n_cells_compared": 0,
        "n_equal": 0,
        "n_mismatch": 0,
        "max_abs_diff": 0.0,
        "n_pdf_null_store_value": 0,
        "n_store_null_pdf_value": 0,
        "first_date": None,
        "last_date": None,
    }
    dates = sorted(str(d)[:10] for d in pdf["date"]) if len(pdf) else []
    if dates:
        out["first_date"], out["last_date"] = dates[0], dates[-1]
    for _, row in pdf.iterrows():
        s = store_by_date.get(str(row["date"])[:10])
        if s is None:
            out["n_dates_not_in_store"] += 1
            continue
        out["n_dates_in_store"] += 1
        for c in cols:
            a, b = row.get(c), s.get(c) if c in s else None
            a_null = a is None or (isinstance(a, float) and math.isnan(a))
            b_null = b is None or (isinstance(b, float) and math.isnan(b))
            if a_null and b_null:
                continue
            if a_null:
                out["n_pdf_null_store_value"] += 1
                continue
            if b_null:
                out["n_store_null_pdf_value"] += 1
                continue
            out["n_cells_compared"] += 1
            d = abs(float(a) - float(b))
            out["max_abs_diff"] = max(out["max_abs_diff"], round(d, 4))
            if d <= TOLERANCE:
                out["n_equal"] += 1
            else:
                out["n_mismatch"] += 1
    return out


def shard_main() -> dict:
    from importlib.metadata import version

    from ml import ibja

    pdf = ibja._fetch_pdf_frame()
    store = ibja.load_ibja_parquet()
    result = {
        "pdfplumber": version("pdfplumber"),
        "pypdfium2": version("pypdfium2"),
        "pdf_fetched": not pdf.empty,
        "store_rows": len(store),
    }
    if not pdf.empty:
        result.update(compare(pdf, store))
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--list-shards", action="store_true")
    ap.add_argument("--shard")
    ap.add_argument("--aggregate")
    ap.add_argument("--out")
    args = ap.parse_args(argv)
    if args.list_shards:
        print(json.dumps(SHARDS))
        return 0
    if args.shard:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        result = shard_main()
        print(json.dumps(result, indent=2))
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{args.shard}.json").write_text(json.dumps(result), encoding="utf-8")
        return 0
    if args.aggregate:
        merged = {
            p.stem: json.loads(p.read_text(encoding="utf-8"))
            for p in sorted(Path(args.aggregate).glob("*.json"))
        }
        print(json.dumps(merged, indent=2))
        Path(args.out).write_text(json.dumps(merged), encoding="utf-8")
        return 0
    ap.error("one of --list-shards, --shard, --aggregate")
    return 2


if __name__ == "__main__":
    sys.exit(main())
