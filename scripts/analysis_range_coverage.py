"""How often each live window's range held the official rate, against its 80% target (GG, 2027-01-02). Report only.

Per live window, from its own LIVE record only (no shadow record): the share of official rates that landed inside the
range visitors were given, a 95% Wilson interval with n = distinct target rates, and the average width of the range in
Rs per gram of 22K and as a share of the rate it started from. CI only: the records are encrypted (ADR 060; analysis.yml
option range_coverage). Output holds counts, shares and average widths; no single day's price.

The days and hits are exactly the ones the page's "How accurate is it?" section counts (ml/live_accuracy.py): the
script recomputes them its own way and refuses to report if the two disagree.

Plan, written before the first run: a window is "outside its interval" when 0.80 lies outside its Wilson interval.
Three windows, three intervals, no correction: a description, not a test. Nothing is decided from this.
"""

from __future__ import annotations

import sys

# analysis.yml's `plan` job runs this with bare Python (no numpy/pandas) to list shards.
if "--list-shards" in sys.argv:
    print('["main"]')
    raise SystemExit(0)

import argparse
import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT)]

TARGET = 0.80  # the nominal coverage of every live range (ml/nextfix.py NOMINAL, ml/hourly_live.py)


def wilson(k: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    """95% Wilson score interval for k of n."""
    if n == 0:
        return (math.nan, math.nan)
    p = k / n
    den = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (mid - half, mid + half)


def window_block(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """``rows``: one per live day, with ``target`` (what identifies the rate aimed at), ``hit``, ``width``, ``base``.
    A target rate that two rows share counts once (the later row), so n is the number of distinct target rates."""
    by_target: dict[str, dict[str, Any]] = {}
    for r in rows:
        by_target[r["target"]] = r
    distinct = list(by_target.values())
    n = len(distinct)
    k = sum(1 for r in distinct if r["hit"])
    lo, hi = wilson(k, n)
    widths = [r["width"] for r in distinct]
    rel = [r["width"] / r["base"] for r in distinct]
    return {
        "live_days": len(rows),
        "distinct_target_rates": n,
        "inside": k,
        "share_inside": round(k / n, 4) if n else None,
        "wilson95": [round(lo, 4), round(hi, 4)] if n else None,
        "target": TARGET,
        "target_inside_interval": bool(lo <= TARGET <= hi) if n else None,
        "mean_width_rs_per_g": round(sum(widths) / n, 1) if n else None,
        "mean_width_pct_of_rate": round(100 * sum(rel) / n, 3) if n else None,
        "first_day": min(r["day"] for r in distinct) if n else None,
        "last_day": max(r["day"] for r in distinct) if n else None,
    }


def evening_rows(seen: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """P3's live days as the page counts them: the range shown where the record holds it (ADR 091), else the
    walk-forward conformal range (each uses earlier folds only), exactly as ml/live_monitor.live_range_hits."""
    from ml import live_monitor
    from ml.nextfix import MIN_CONFORMAL, conformal_q

    ordered = sorted(seen, key=lambda f: f["d0"])
    walk: dict[str, float] = {}
    for i in range(MIN_CONFORMAL, len(ordered)):
        q = conformal_q(ordered[:i])
        if q is not None:
            f = ordered[i]
            walk[f["d0"]] = q * f["vol"] * f["pm0"]
    rows = []
    for f in live_monitor.live_days(seen):
        if "half_width" in f:
            half, pred = float(f["half_width"]), float(f["pred"])
        elif f["d0"] in walk:
            half, pred = walk[f["d0"]], f["pm0"] * math.exp(f["ret"])
        else:
            continue
        rows.append(
            {
                "day": str(f["d0"]),
                "target": str(f.get("d1") or f["d0"]),
                "hit": abs(f["pm1"] - pred) <= half,
                "width": 2 * half,
                "base": float(f["pm0"]),
            }
        )
    if [r["hit"] for r in rows] != live_monitor.live_range_hits(seen):
        raise SystemExit("evening: recomputed hits differ from the page's own count; not reporting")
    return rows


def daytime_rows(
    folds: list[dict[str, Any]], entries: list[dict[str, Any]], window: str
) -> list[dict[str, Any]]:
    """One fold per base fix (ml/hourly_live.build_folds); the target is the next fix after that base."""
    from ml import hourly_live

    hits = hourly_live.range_hits(folds)
    target_of = {
        str(e["base_date"]): f"{e.get('target_date')} {e.get('target_kind')}"
        for e in entries
        if e.get("window") == window and e.get("target") is not None
    }
    return [
        {
            "day": str(f["d0"]),
            "target": target_of.get(str(f["d0"]), str(f["d0"])),
            "hit": h,
            "width": 2 * float(f["half_width"]),
            "base": float(f["pm0"]),
        }
        for f, h in zip(folds, hits, strict=True)
    ]


def run(now: datetime) -> dict[str, Any]:
    from ml import hourly_live, live_accuracy, nextfix

    data_dir = nextfix.DATA_DIR
    p3_path = data_dir / nextfix.P3_OOS_PATH.name
    folds = nextfix.mark_unpublished(nextfix.load_oos(p3_path), nextfix.unpublished_days())
    _pub, seen = nextfix._published(p3_path, folds, now)
    if seen is None:
        raise SystemExit("the published record is unreadable; not reporting")
    events = nextfix.fix_events(nextfix.load_ibja_full())
    entries = hourly_live.resolve(
        hourly_live.settle_shown(hourly_live.load_record(data_dir), nextfix._page(data_dir)), events
    )
    page = live_accuracy.summary(seen, entries)
    out: dict[str, Any] = {"generated_at": now.isoformat(), "windows": {}}
    rows_by_window = {"after_us_close": evening_rows(seen)}
    for w in hourly_live.WINDOWS:
        rows_by_window[w] = daytime_rows(hourly_live.build_folds(entries, w), entries, w)
    for w, rows in rows_by_window.items():
        block = window_block(rows)
        p = page.get(w)
        block["page_section"] = (
            {"range_days": p["range_days"], "range_held": p["range_held"]} if p else None
        )
        if p and (p["range_days"], p["range_held"]) != (len(rows), sum(r["hit"] for r in rows)):
            raise SystemExit(f"{w}: days or hits differ from the page's section; not reporting")
        out["windows"][w] = block
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shard")
    ap.add_argument("--aggregate")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    if a.shard:
        res = run(datetime.now(UTC))
        Path(a.out).mkdir(parents=True, exist_ok=True)
        (Path(a.out) / f"{a.shard}.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
        print(json.dumps(res, indent=1))
    elif a.aggregate:
        files = sorted(Path(a.aggregate).glob("*.json"))
        if [f.stem for f in files] != ["main"]:
            raise SystemExit(f"expected shard main, found {[f.stem for f in files]}")
        res = json.loads(files[0].read_text(encoding="utf-8"))
        Path(a.out).write_text(json.dumps(res, indent=1), encoding="utf-8")
        print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
