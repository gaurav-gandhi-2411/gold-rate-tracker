"""A row written before the PM fix is completed on a later run (the May 2026 case), never overwritten."""

from __future__ import annotations

from datetime import date

import pandas as pd
from ml import ibja


def _store(path, rows):
    pd.DataFrame(rows).to_parquet(path, index=False)


def _pdf(rows):
    return lambda: pd.DataFrame(rows)


def test_may_replay_fills_only_the_null_pm_cells_and_leaves_the_rest(tmp_path):
    p = tmp_path / "ibja.parquet"
    # Synthetic numbers: this replays the SHAPE of 2026-05-19..22 (AM written, PM never refreshed).
    _store(
        p,
        [
            {
                "date": "2026-05-18",
                "am_916": 100.0,
                "pm_916": 101.0,
                "am_999": 110.0,
                "pm_999": 111.0,
            },
            {
                "date": "2026-05-19",
                "am_916": 102.0,
                "pm_916": float("nan"),
                "am_999": 112.0,
                "pm_999": float("nan"),
            },
            {"date": "2026-05-20", "am_916": 103.0, "pm_916": 0.0, "am_999": 113.0, "pm_999": 0.0},
        ],
    )
    pdf = _pdf(
        [
            {
                "date": "2026-05-18",
                "am_916": 999.0,
                "pm_916": 999.0,
                "am_999": 999.0,
                "pm_999": 999.0,
            },
            {
                "date": "2026-05-19",
                "am_916": 555.0,
                "pm_916": 104.0,
                "am_999": 555.0,
                "pm_999": 114.0,
            },
            {
                "date": "2026-05-20",
                "am_916": 555.0,
                "pm_916": 105.0,
                "am_999": 555.0,
                "pm_999": 115.0,
            },
        ]
    )
    n = ibja.refresh_recent_null_pm(p, today=date(2026, 5, 22), pdf_loader=pdf)
    out = ibja.load_ibja_parquet(p).set_index("date")
    assert n == 2
    assert out.loc["2026-05-19", "pm_916"] == 104.0 and out.loc["2026-05-19", "pm_999"] == 114.0
    assert out.loc["2026-05-20", "pm_916"] == 105.0  # a stored 0 is no rate
    assert out.loc["2026-05-19", "am_916"] == 102.0  # a non-null AM is never overwritten
    assert out.loc["2026-05-18", "pm_916"] == 101.0  # a non-null PM is never overwritten


def test_nothing_published_stays_null(tmp_path):
    p = tmp_path / "ibja.parquet"
    _store(p, [{"date": "2026-05-19", "am_916": 102.0, "pm_916": float("nan")}])
    pdf = _pdf([{"date": "2026-05-19", "am_916": 102.0, "pm_916": float("nan")}])
    assert ibja.refresh_recent_null_pm(p, today=date(2026, 5, 22), pdf_loader=pdf) == 0
    assert pd.isna(ibja.load_ibja_parquet(p).loc[0, "pm_916"])


def test_the_pdf_is_not_fetched_when_no_recent_row_needs_it(tmp_path):
    p = tmp_path / "ibja.parquet"
    _store(p, [{"date": "2026-05-21", "am_916": 1.0, "pm_916": 2.0}])

    def boom():
        raise AssertionError("PDF fetched without a null PM row")

    assert ibja.refresh_recent_null_pm(p, today=date(2026, 5, 22), pdf_loader=boom) == 0


def test_today_and_rows_older_than_the_lookback_are_left_alone(tmp_path):
    p = tmp_path / "ibja.parquet"
    _store(
        p,
        [
            {"date": "2026-05-01", "am_916": 1.0, "pm_916": float("nan")},  # older than 7 days
            {"date": "2026-05-22", "am_916": 1.0, "pm_916": float("nan")},  # today: the daily path
        ],
    )

    def boom():
        raise AssertionError("PDF fetched for a row outside the window")

    assert ibja.refresh_recent_null_pm(p, today=date(2026, 5, 22), pdf_loader=boom) == 0


def test_an_unavailable_pdf_changes_nothing(tmp_path):
    p = tmp_path / "ibja.parquet"
    _store(p, [{"date": "2026-05-19", "am_916": 1.0, "pm_916": float("nan")}])
    before = p.read_bytes()
    assert (
        ibja.refresh_recent_null_pm(p, today=date(2026, 5, 22), pdf_loader=lambda: pd.DataFrame())
        == 0
    )
    assert p.read_bytes() == before
