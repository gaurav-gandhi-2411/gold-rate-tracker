"""The real-PDF parse check (scripts/analysis_ibja_pdf_parse.py) counts what it claims to count."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import analysis_ibja_pdf_parse as a

NAN = float("nan")


def _frame(rows):
    return pd.DataFrame(rows)


def test_equal_cells_mismatches_and_one_sided_nulls_are_each_counted() -> None:
    pdf = _frame(
        [
            {"date": "2026-12-14", "am_916": 100.0, "pm_916": 101.0},
            {"date": "2026-12-15", "am_916": 102.0, "pm_916": NAN},  # PM not on the PDF yet
            {"date": "2026-12-16", "am_916": 103.0, "pm_916": 104.0},  # not stored yet
        ]
    )
    store = _frame(
        [
            {"date": "2026-12-14", "am_916": 100.0, "pm_916": 101.5},  # PM differs by 0.5
            {"date": "2026-12-15", "am_916": 102.0, "pm_916": 999.0},
        ]
    )
    got = a.compare(pdf, store)
    assert got["n_pdf_rows"] == 3
    assert got["n_dates_in_store"] == 2 and got["n_dates_not_in_store"] == 1
    assert got["n_cells_compared"] == 3 and got["n_equal"] == 2 and got["n_mismatch"] == 1
    assert got["max_abs_diff"] == 0.5
    assert got["n_pdf_null_store_value"] == 1 and got["n_store_null_pdf_value"] == 0
    assert (got["first_date"], got["last_date"]) == ("2026-12-14", "2026-12-16")


def test_an_empty_store_compares_nothing_and_says_so() -> None:
    got = a.compare(_frame([{"date": "2026-12-14", "am_916": 1.0}]), pd.DataFrame())
    assert got["n_dates_not_in_store"] == 1 and got["n_cells_compared"] == 0


def test_list_shards_runs_without_site_packages() -> None:
    done = subprocess.run(
        [
            sys.executable,
            "-S",
            str(ROOT / "scripts" / "analysis_ibja_pdf_parse.py"),
            "--list-shards",
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    assert json.loads(done.stdout) == ["all"]
