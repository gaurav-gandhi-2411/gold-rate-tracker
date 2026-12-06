"""Fill the eight null May-2026 PM cells of the IBJA store from IBJA's archived 30-day PDF.

GG decided on 2026-11-30 to backfill ONLY these eight existing rows (05-19..22, 05-25..27, 05-29),
filling NULL cells only, never overwriting a stored value. Source: the Wayback Machine capture
20260615044446 of ibjarates.com, whose embedded 30-day PDF (generated 2026-06-12) carries a PM rate
for each of the eight days. The three other captures in the window (05-30, 06-10, 06-23) no longer
serve their PDF (HTTP 404), so there is no second PDF; the cross-check is that the PDF's AM cells
for the same rows equal the AM cells already stored (a stored AM is IBJA's own AM fix, fetched live
on the day), reported as a count.

It prints aggregates only (counts, and the calibration's slope, intercept and 80% band half-width
before and after); never a rate (ADR 060). Without --write it changes nothing.

    python scripts/ibja_wayback_pm_backfill.py [--write]
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from pathlib import Path
from urllib.parse import urljoin

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ml import ibja
from ml.calibration import NOMINAL_COVERAGE_PCT, fit_calibration

logger = logging.getLogger(__name__)

CAPTURE = "20260615044446"
CAPTURE_URL = "https://www.ibjarates.com/"
DATES = (
    "2026-05-19",
    "2026-05-20",
    "2026-05-21",
    "2026-05-22",
    "2026-05-25",
    "2026-05-26",
    "2026-05-27",
    "2026-05-29",
)
_UA = {"User-Agent": "gold-rate-tracker/wayback-backfill (research)"}
_TIMEOUT = 120


def fetch_capture_pdf(capture: str = CAPTURE, url: str = CAPTURE_URL) -> tuple[bytes, str]:
    """The PDF linked from one archived capture of the IBJA home page, plus its archived URL."""
    html = requests.get(
        f"https://web.archive.org/web/{capture}id_/{url}", headers=_UA, timeout=_TIMEOUT
    )
    html.raise_for_status()
    m = re.search(r'href="([^"]*30DaysPdf[^"]*\.pdf)"', html.text, re.IGNORECASE)
    if not m:
        raise RuntimeError(f"no 30-day PDF link in capture {capture}")
    pdf_url = urljoin(url, m.group(1))
    pdf = requests.get(
        f"https://web.archive.org/web/{capture}id_/{pdf_url}", headers=_UA, timeout=_TIMEOUT
    )
    pdf.raise_for_status()
    return pdf.content, pdf_url


def fill_dates(
    existing: pd.DataFrame, pdf_rows: pd.DataFrame, dates: tuple[str, ...] = DATES
) -> tuple[pd.DataFrame, dict]:
    """Fill NULL ``pm_*`` cells of the named rows from the PDF. Pure.

    Never touches another row, an AM cell, or a stored rate. Returns (frame, aggregate report).
    """
    out = existing.copy()
    src = pdf_rows[pdf_rows["date"].isin(dates)].drop_duplicates("date").set_index("date")
    pm_cols = [c for c in src.columns if c.startswith("pm_")]
    am_cols = [c for c in src.columns if c.startswith("am_")]
    filled_cells = 0
    rows_changed = 0
    am_checked = am_equal = 0
    for idx, d in out["date"].items():
        if d not in dates or d not in src.index:
            continue
        hit = False
        for col in pm_cols:
            if (
                col in out.columns
                and not ibja.is_rate(out.at[idx, col])
                and ibja.is_rate(src.at[d, col])
            ):
                out.at[idx, col] = src.at[d, col]
                filled_cells += 1
                hit = True
        rows_changed += int(hit)
        for col in am_cols:
            if (
                col in out.columns
                and ibja.is_rate(out.at[idx, col])
                and ibja.is_rate(src.at[d, col])
            ):
                am_checked += 1
                am_equal += int(abs(float(out.at[idx, col]) - float(src.at[d, col])) < 0.5)
    report = {
        "dates_requested": len(dates),
        "dates_in_store": int(out["date"].isin(dates).sum()),
        "dates_in_pdf": int(src.index.isin(dates).sum()),
        "rows_changed": rows_changed,
        "pm_cells_filled": filled_cells,
        "am_cells_cross_checked": am_checked,
        "am_cells_equal_to_store": am_equal,
    }
    return out, report


def calibration_summary(ibja_df: pd.DataFrame, data_dir: Path) -> dict:
    """Slope, intercept and the 80% band half-width of a fresh fit on this store (derived only)."""
    prices = json.loads((data_dir / "prices.json").read_text(encoding="utf-8"))
    rows = [
        {"date": r["timestamp"][:10], "22k": float(r["22k"])}
        for r in prices
        if r.get("timestamp") and r.get("22k") is not None
    ]
    tq = pd.DataFrame(rows).sort_values("date").groupby("date").last().reset_index()
    p = fit_calibration(ibja_df, tq)
    q = (p.residual_abs_quantiles or {}).get(str(NOMINAL_COVERAGE_PCT))
    return {
        "n_pairs": p.n_observations,
        "slope": round(p.slope, 6),
        "intercept": round(p.intercept, 3),
        "band_half_width_80": None if q is None else round(float(q), 3),
        "residual_std_oos": None if p.residual_std_oos is None else round(p.residual_std_oos, 3),
        "n_oos": p.n_oos,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--write", action="store_true", help="write the parquet (default: report only)")
    ap.add_argument("--data-dir", type=Path, default=ROOT / "data")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    path = args.data_dir / "ibja_rates.parquet"
    existing = ibja.load_ibja_parquet(path)
    pdf_bytes, pdf_url = fetch_capture_pdf()
    pdf_rows = ibja._parse_ibja_pdf(pdf_bytes)
    print(f"capture {CAPTURE}; pdf {pdf_url.rsplit('/', 1)[-1]}; parsed rows {len(pdf_rows)}")
    filled, report = fill_dates(existing, pdf_rows)
    print("fill report:", json.dumps(report))
    null_before = int((~existing["pm_916"].map(ibja.is_rate)).sum())
    null_after = int((~filled["pm_916"].map(ibja.is_rate)).sum())
    print(f"rows with a null pm_916: before {null_before}, after {null_after}")
    try:
        print("calibration BEFORE:", json.dumps(calibration_summary(existing, args.data_dir)))
        print("calibration AFTER: ", json.dumps(calibration_summary(filled, args.data_dir)))
    except Exception as exc:
        print(f"calibration comparison unavailable: {type(exc).__name__}: {exc}")
    if report["rows_changed"] != len(DATES):
        print("NOT every requested date was filled; refusing to write")
        return 1 if args.write else 0
    if args.write:
        filled.to_parquet(path, index=False)
        print(f"wrote {path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
