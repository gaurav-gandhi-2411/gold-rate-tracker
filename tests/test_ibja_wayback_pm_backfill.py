"""The May PM backfill fills only the named rows' null PM cells and never overwrites a value."""

from __future__ import annotations

import pandas as pd
from scripts.ibja_wayback_pm_backfill import DATES, fill_dates

NAN = float("nan")


def _store() -> pd.DataFrame:
    rows = [
        # synthetic numbers; the shape of the real case: AM stored, PM null
        {"date": d, "am_916": 100.0, "pm_916": NAN, "am_999": 110.0, "pm_999": NAN}
        for d in DATES
    ]
    rows.append(
        {"date": "2026-05-18", "am_916": 90.0, "pm_916": NAN, "am_999": 91.0, "pm_999": NAN}
    )
    rows.append(
        {"date": "2026-05-28", "am_916": 95.0, "pm_916": 96.0, "am_999": 97.0, "pm_999": 98.0}
    )
    return pd.DataFrame(rows)


def _pdf() -> pd.DataFrame:
    rows = [
        {"date": d, "am_916": 100.0, "pm_916": 101.0, "am_999": 110.0, "pm_999": 111.0}
        for d in DATES
    ]
    rows.append({"date": "2026-05-18", "am_916": 1.0, "pm_916": 2.0, "am_999": 1.0, "pm_999": 2.0})
    rows.append({"date": "2026-05-28", "am_916": 5.0, "pm_916": 6.0, "am_999": 7.0, "pm_999": 8.0})
    return pd.DataFrame(rows)


def test_fills_exactly_the_eight_rows_and_touches_nothing_else():
    out, rep = fill_dates(_store(), _pdf())
    by = out.set_index("date")
    assert rep["rows_changed"] == 8 and rep["pm_cells_filled"] == 16
    assert all(by.loc[d, "pm_916"] == 101.0 and by.loc[d, "pm_999"] == 111.0 for d in DATES)
    assert pd.isna(by.loc["2026-05-18", "pm_916"])  # null but not one of the eight: left alone
    assert by.loc["2026-05-28", "pm_916"] == 96.0  # a stored value is not overwritten
    assert (by.loc[list(DATES), "am_916"] == 100.0).all()  # AM cells untouched


def test_the_am_cross_check_counts_agreement_and_disagreement():
    pdf = _pdf()
    pdf.loc[pdf["date"] == DATES[0], "am_916"] = 150.0  # the archive disagrees with the store
    _, rep = fill_dates(_store(), pdf)
    assert rep["am_cells_cross_checked"] == 16
    assert rep["am_cells_equal_to_store"] == 15


def test_a_date_missing_from_the_pdf_is_not_filled():
    pdf = _pdf()
    pdf = pdf[pdf["date"] != DATES[3]]
    _, rep = fill_dates(_store(), pdf)
    assert rep["rows_changed"] == 7 and rep["dates_in_pdf"] == 7


def test_the_input_frame_is_not_modified():
    store = _store()
    before = store.copy()
    fill_dates(store, _pdf())
    pd.testing.assert_frame_equal(store, before)
