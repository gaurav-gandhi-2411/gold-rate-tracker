"""Tests for ml.ibja — all HTTP mocked, no live requests."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import ml.ibja as ibja
import pandas as pd

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

_IBJA_HTML = """\
<html><body>
<table>
  <thead><tr><th>Purity</th><th>AM</th><th>PM</th></tr></thead>
  <tbody>
    <tr><td>Gold 999</td><td>157821</td><td>157739</td></tr>
    <tr><td>Gold 995</td><td>157189</td><td>157107</td></tr>
    <tr><td>Gold 916</td><td>144564</td><td>144490</td></tr>
    <tr><td>Gold 750</td><td>118366</td><td>118304</td></tr>
    <tr><td>Gold 585</td><td>92325</td><td>92278</td></tr>
  </tbody>
</table>
</body></html>
"""

_MISSING_PURITY_HTML = """\
<html><body>
<table>
  <thead><tr><th>Metal</th><th>Buy</th><th>Sell</th></tr></thead>
  <tbody>
    <tr><td>Silver</td><td>100</td><td>101</td></tr>
  </tbody>
</table>
</body></html>
"""


# ---------------------------------------------------------------------------
# fetch_ibja_daily
# ---------------------------------------------------------------------------


def test_fetch_returns_all_purities(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: _IBJA_HTML)
    result = ibja.fetch_ibja_daily()
    assert result["am_999"] == 157821.0
    assert result["pm_999"] == 157739.0
    assert result["am_995"] == 157189.0
    assert result["pm_585"] == 92278.0


def test_fetch_returns_ten_keys(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: _IBJA_HTML)
    result = ibja.fetch_ibja_daily()
    assert len(result) == 10  # 5 purities × 2 (AM + PM)


def test_fetch_network_failure_returns_empty(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: None)
    assert ibja.fetch_ibja_daily() == {}


def test_rates_not_published_yet_are_not_a_failed_step(monkeypatch, tmp_path):
    # Every run before the morning fix ended in exit code 1 (5 of 22 runs, 2026-12-29/30), so a failed read
    # looked the same as an ordinary early morning.
    monkeypatch.setattr("time.sleep", lambda _: None)

    def notice(_attempt):
        raise ibja._NotPublishedError("Rates will be uploaded soon")

    path = tmp_path / "ibja.parquet"
    with monkeypatch.context() as m:
        m.setattr(ibja, "_fetch_and_parse_once", notice)
        assert ibja.exit_code(ibja.append_ibja_today(path)) == 0
    assert not path.exists()
    # the next read fails for real: the earlier answer must not cover it
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: None)
    assert ibja.exit_code(ibja.append_ibja_today(path)) == 1
    assert ibja.exit_code(True) == ibja.exit_code(False) == 0


def test_fetch_empty_html_returns_empty(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: "<html><body></body></html>")
    assert ibja.fetch_ibja_daily() == {}


def test_fetch_unrecognised_purities_returns_empty(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: _MISSING_PURITY_HTML)
    assert ibja.fetch_ibja_daily() == {}


def test_fetch_916_am_correct(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: _IBJA_HTML)
    result = ibja.fetch_ibja_daily()
    assert result["am_916"] == 144564.0


def test_fetch_retries_and_succeeds_on_second_attempt(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    calls = {"n": 0}

    def _fake_get(_h):
        calls["n"] += 1
        return _MISSING_PURITY_HTML if calls["n"] == 1 else _IBJA_HTML

    monkeypatch.setattr(ibja, "_get_with_retry", _fake_get)
    result = ibja.fetch_ibja_daily()
    assert result["am_916"] == 144564.0
    assert calls["n"] == 2


def test_fetch_retries_exhausted_returns_empty(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    calls = {"n": 0}

    def _fake_get(_h):
        calls["n"] += 1
        return _MISSING_PURITY_HTML

    monkeypatch.setattr(ibja, "_get_with_retry", _fake_get)
    assert ibja.fetch_ibja_daily() == {}
    assert calls["n"] == ibja._MAX_FETCH_ATTEMPTS


def test_fetch_failure_logs_diagnostic_context(monkeypatch, caplog):
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: _MISSING_PURITY_HTML)
    with caplog.at_level("WARNING", logger="ml.ibja"):
        ibja.fetch_ibja_daily()
    diagnostic_records = [r for r in caplog.records if "body_len=" in r.message]
    assert diagnostic_records, "expected at least one log record with body_len= diagnostic"
    assert any("Silver" in r.message for r in diagnostic_records)


# The real no-rates state, as ibjarates.com served it on Sunday 2026-11-01 (markup of today's table
# copied verbatim, whitespace squeezed; the page's rate-history tables are left out on purpose:
# third-party rates are not committed in plain text). The history tables after it carry purity
# headers but no "Gold 999"-style rows, so the old parser found nothing and retried 3 times.
_NOT_PUBLISHED_HTML = """\
<html><body>
<table id="TodayRatesTableDataNo" class="tableContainer ctrate"> <tr class="hdie" style="display: none;">
<th>Purity</th> <th>AM</th> <th>PM </th> </tr> <tr> <td colspan="3" class="txt-green padd20"
style="font-weight: 600; padding-top: 45%; text-align: center"> <span id="lbl_Message">Rates are not
published on Central Govt. Holidays & SAT/SUN</span></td> </tr> <tr style="border-top: none">
<td colspan="3" class="txt-green padd20" style="font-weight: 600; padding-top: 25%; color:
transparent;">NA</td> </tr> <tr> <td colspan="3"> <a target="_blank" href="../x.pdf" class="textsmall">
<h6> <i class="fa fa-download"></i>Previous 30 Days</h6> </a> </td> </tr> </table>
<table><tr><th></th><th>999</th><th>995</th><th>916</th></tr>
<tr><td>30/10/2026</td><td>1</td><td>2</td><td>3</td></tr></table>
</body></html>
"""


def test_a_not_published_day_is_one_fetch_no_retries_and_no_warning(monkeypatch, caplog):
    monkeypatch.setattr("time.sleep", lambda _: None)
    calls = {"n": 0}

    def _fake_get(_h):
        calls["n"] += 1
        return _NOT_PUBLISHED_HTML

    monkeypatch.setattr(ibja, "_get_with_retry", _fake_get)
    with caplog.at_level("INFO", logger="ml.ibja"):
        assert ibja.fetch_ibja_daily() == {}
    assert calls["n"] == 1  # retrying cannot make IBJA publish
    assert not [r for r in caplog.records if r.levelname == "WARNING"]
    assert any("Rates are not" in r.message and "published" in r.message for r in caplog.records)


def test_a_notice_does_not_hide_rates_that_are_present(monkeypatch):
    # if a page ever carries both, the rates win
    page = _IBJA_HTML.replace("</table>", '</table><span id="lbl_Message">x</span>')
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: page)
    assert ibja.fetch_ibja_daily()["am_916"] == 144564.0


def test_append_today_on_a_not_published_day_writes_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: _NOT_PUBLISHED_HTML)
    p = tmp_path / "ibja.parquet"
    assert ibja.append_ibja_today(p) is None
    assert not p.exists()


# ---------------------------------------------------------------------------
# load_ibja_parquet
# ---------------------------------------------------------------------------


def test_load_returns_empty_if_missing(tmp_path):
    df = ibja.load_ibja_parquet(tmp_path / "nonexistent.parquet")
    assert isinstance(df, pd.DataFrame)
    assert df.empty


def test_load_returns_dataframe(tmp_path):
    p = tmp_path / "ibja.parquet"
    pd.DataFrame([{"date": "2026-05-18", "am_999": 157821.0}]).to_parquet(p, index=False)
    df = ibja.load_ibja_parquet(p)
    assert len(df) == 1
    assert df.iloc[0]["am_999"] == 157821.0


# ---------------------------------------------------------------------------
# append_ibja_today
# ---------------------------------------------------------------------------


def test_append_creates_parquet(tmp_path, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: _IBJA_HTML)
    p = tmp_path / "ibja.parquet"
    assert ibja.append_ibja_today(p) is True
    assert p.exists()


def test_append_adds_date_column(tmp_path, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: _IBJA_HTML)
    p = tmp_path / "ibja.parquet"
    ibja.append_ibja_today(p)
    df = pd.read_parquet(p)
    assert "date" in df.columns
    assert len(df) == 1


def test_append_does_not_duplicate(tmp_path, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: _IBJA_HTML)
    p = tmp_path / "ibja.parquet"
    ibja.append_ibja_today(p)
    assert ibja.append_ibja_today(p) is False
    assert len(pd.read_parquet(p)) == 1


def test_append_returns_none_on_fetch_failure(tmp_path, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: None)
    p = tmp_path / "ibja.parquet"
    assert ibja.append_ibja_today(p) is None
    assert not p.exists()


def test_append_preserves_existing_rows(tmp_path, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: _IBJA_HTML)
    p = tmp_path / "ibja.parquet"
    seed = pd.DataFrame([{"date": "2026-05-01", "am_999": 155000.0}])
    seed.to_parquet(p, index=False)
    ibja.append_ibja_today(p)
    df = pd.read_parquet(p)
    assert len(df) == 2
    assert "2026-05-01" in df["date"].values


# HTML fixture: AM rates present but PM column is blank (pre-PM-fix scrape)
_IBJA_HTML_AM_ONLY = """\
<html><body>
<table>
  <thead><tr><th>Purity</th><th>AM</th><th>PM</th></tr></thead>
  <tbody>
    <tr><td>Gold 999</td><td>157821</td><td>---</td></tr>
    <tr><td>Gold 995</td><td>157189</td><td>---</td></tr>
    <tr><td>Gold 916</td><td>144564</td><td>---</td></tr>
    <tr><td>Gold 750</td><td>118366</td><td>---</td></tr>
    <tr><td>Gold 585</td><td>92325</td><td>---</td></tr>
  </tbody>
</table>
</body></html>
"""


def test_append_upsert_fills_null_pm916_when_fresh_fetch_has_value(tmp_path, monkeypatch):
    """If today's row exists with pm_916=NaN and a later fetch has a valid pm_916,
    append_ibja_today must UPDATE the row (upsert) rather than skip.

    This is the fix for the pm_916=NaN accumulation: early CI runs (pre-PM-fix)
    write null pm_916; post-PM-fix runs now fill it in. Without the upsert, valid
    calibration pairs would never accumulate and calibration would stay locked.
    """
    monkeypatch.setattr("time.sleep", lambda _: None)
    p = tmp_path / "ibja.parquet"

    # Step 1: early-morning run — AM-only HTML → pm_916 absent from rates dict.
    # The row is written with NaN pm_916 (column missing from rates).
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: _IBJA_HTML_AM_ONLY)
    result_am = ibja.append_ibja_today(p)
    assert result_am is True
    df_am = pd.read_parquet(p)
    assert len(df_am) == 1
    assert pd.isna(df_am.iloc[0].get("pm_916", float("nan")))

    # Step 2: post-PM-fix run — full HTML → pm_916 present.
    # append_ibja_today must detect today's row has null pm_916 and update it.
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: _IBJA_HTML)
    result_pm = ibja.append_ibja_today(p)
    assert result_pm is True  # returns True = row updated
    df_pm = pd.read_parquet(p)
    assert len(df_pm) == 1  # still only one row for today
    assert not pd.isna(df_pm.iloc[0]["pm_916"])
    assert df_pm.iloc[0]["pm_916"] == 144490.0  # value from _IBJA_HTML


def test_append_skips_when_pm916_already_present(tmp_path, monkeypatch):
    """If today's row already has a valid pm_916, skip (no double-write)."""
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: _IBJA_HTML)
    p = tmp_path / "ibja.parquet"
    ibja.append_ibja_today(p)
    # Second call: pm_916 is already present — must skip
    result = ibja.append_ibja_today(p)
    assert result is False
    assert len(pd.read_parquet(p)) == 1


# ---------------------------------------------------------------------------
# Fixtures for backfill_ibja_from_pdf tests
# ---------------------------------------------------------------------------

_IBJA_HTML_WITH_PDF_LINK = """\
<html><body>
<table id="TodayRatesTableDataYes" class="tableContainer ctrate">
  <tr><th>Purity</th><th>AM</th><th>PM </th></tr>
  <tr>
    <td>Gold 999</td>
    <td><span id="lblGold999_AM">157821</span></td>
    <td><span id="lblGold999_PM">157739</span></td>
  </tr>
</table>
<a href="../UploadedFiles/30DaysPdf/Pdf_3078_20260518_Daily Opening and Closing Market Rate.pdf">
  Previous 30 Days
</a>
</body></html>
"""

_FIXTURE_PDF_PATH = Path(__file__).parent / "fixtures" / "ibja_30day_sample.pdf"


def _make_backfill_df() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "date": "2026-05-18",
                "fetched_at": "2026-05-18T00:00:00+00:00",
                "am_999": 157821.0,
                "pm_999": 157739.0,
                "am_995": 157189.0,
                "pm_995": 157107.0,
                "am_916": 144564.0,
                "pm_916": 144489.0,
                "am_750": 118366.0,
                "pm_750": 118304.0,
                "am_585": 92325.0,
                "pm_585": 92277.0,
            },
            {
                "date": "2026-05-15",
                "fetched_at": "2026-05-18T00:00:00+00:00",
                "am_999": 158159.0,
                "pm_999": 158210.0,
                "am_995": 157526.0,
                "pm_995": 157577.0,
                "am_916": 144874.0,
                "pm_916": 144920.0,
                "am_750": 118619.0,
                "pm_750": 118658.0,
                "am_585": 92523.0,
                "pm_585": 92553.0,
            },
        ]
    )


# ---------------------------------------------------------------------------
# _extract_pdf_url
# ---------------------------------------------------------------------------


def test_extract_pdf_url_found():
    url = ibja._extract_pdf_url(_IBJA_HTML_WITH_PDF_LINK)
    assert url is not None
    assert url.startswith("https://ibjarates.com/")
    assert url.endswith(".pdf")
    assert "30DaysPdf" in url


def test_extract_pdf_url_not_found():
    assert ibja._extract_pdf_url("<html><body></body></html>") is None


# ---------------------------------------------------------------------------
# _parse_ibja_pdf — uses real fixture PDF (tests/fixtures/ibja_30day_sample.pdf)
# ---------------------------------------------------------------------------


def test_parse_ibja_pdf_row_count():
    pdf_bytes = _FIXTURE_PDF_PATH.read_bytes()
    df = ibja._parse_ibja_pdf(pdf_bytes)
    assert len(df) == 21  # 21 trading days in the fixture (SAT/SUN/holidays filtered)


def test_parse_ibja_pdf_columns_present():
    pdf_bytes = _FIXTURE_PDF_PATH.read_bytes()
    df = ibja._parse_ibja_pdf(pdf_bytes)
    assert {"date", "am_916", "pm_916", "am_999", "pm_999"} <= set(df.columns)


def test_parse_ibja_pdf_sample_values():
    pdf_bytes = _FIXTURE_PDF_PATH.read_bytes()
    df = ibja._parse_ibja_pdf(pdf_bytes)
    row = df[df["date"] == "2026-05-18"].iloc[0]
    assert row["am_916"] == 144564.0
    assert row["pm_916"] == 144489.0


def test_parse_ibja_pdf_no_weekend_rows():
    pdf_bytes = _FIXTURE_PDF_PATH.read_bytes()
    df = ibja._parse_ibja_pdf(pdf_bytes)
    # Fixture: 18-Apr-26=SAT, 19-Apr-26=SUN — both must be absent
    assert "2026-04-18" not in df["date"].values
    assert "2026-04-19" not in df["date"].values


def test_parse_ibja_pdf_no_holiday_rows():
    pdf_bytes = _FIXTURE_PDF_PATH.read_bytes()
    df = ibja._parse_ibja_pdf(pdf_bytes)
    assert "2026-05-01" not in df["date"].values  # Labour Day / market holiday in fixture


def test_parse_ibja_pdf_date_format():
    pdf_bytes = _FIXTURE_PDF_PATH.read_bytes()
    df = ibja._parse_ibja_pdf(pdf_bytes)
    assert df["date"].str.match(r"\d{4}-\d{2}-\d{2}").all()


def test_parse_ibja_pdf_empty_bytes():
    assert ibja._parse_ibja_pdf(b"not a pdf").empty


# ---------------------------------------------------------------------------
# backfill_ibja_from_pdf
# ---------------------------------------------------------------------------


def test_backfill_from_pdf_creates_parquet(tmp_path, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: _IBJA_HTML_WITH_PDF_LINK)
    monkeypatch.setattr(ibja, "_download_pdf_bytes", lambda _url: b"pdf")
    monkeypatch.setattr(ibja, "_parse_ibja_pdf", lambda _b: _make_backfill_df())
    p = tmp_path / "ibja.parquet"
    count = ibja.backfill_ibja_from_pdf(p)
    assert count == 2
    assert p.exists()


def test_backfill_from_pdf_columns_present(tmp_path, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: _IBJA_HTML_WITH_PDF_LINK)
    monkeypatch.setattr(ibja, "_download_pdf_bytes", lambda _url: b"pdf")
    monkeypatch.setattr(ibja, "_parse_ibja_pdf", lambda _b: _make_backfill_df())
    p = tmp_path / "ibja.parquet"
    ibja.backfill_ibja_from_pdf(p)
    df = pd.read_parquet(p)
    assert {"date", "am_916", "pm_916"} <= set(df.columns)


def test_backfill_from_pdf_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: _IBJA_HTML_WITH_PDF_LINK)
    monkeypatch.setattr(ibja, "_download_pdf_bytes", lambda _url: b"pdf")
    monkeypatch.setattr(ibja, "_parse_ibja_pdf", lambda _b: _make_backfill_df())
    p = tmp_path / "ibja.parquet"
    count1 = ibja.backfill_ibja_from_pdf(p)
    count2 = ibja.backfill_ibja_from_pdf(p)
    assert count1 == 2
    assert count2 == 0
    assert len(pd.read_parquet(p)) == 2


def test_backfill_from_pdf_no_pdf_url(tmp_path, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: "<html><body></body></html>")
    p = tmp_path / "ibja.parquet"
    assert ibja.backfill_ibja_from_pdf(p) == 0


def test_backfill_from_pdf_html_failure(tmp_path, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: None)
    p = tmp_path / "ibja.parquet"
    assert ibja.backfill_ibja_from_pdf(p) == 0


def test_backfill_from_pdf_download_failure(tmp_path, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: _IBJA_HTML_WITH_PDF_LINK)
    monkeypatch.setattr(ibja, "_download_pdf_bytes", lambda _url: None)
    p = tmp_path / "ibja.parquet"
    assert ibja.backfill_ibja_from_pdf(p) == 0


def test_backfill_from_pdf_preserves_existing_rows(tmp_path, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: _IBJA_HTML_WITH_PDF_LINK)
    monkeypatch.setattr(ibja, "_download_pdf_bytes", lambda _url: b"pdf")
    monkeypatch.setattr(ibja, "_parse_ibja_pdf", lambda _b: _make_backfill_df())
    p = tmp_path / "ibja.parquet"
    seed = pd.DataFrame([{"date": "2026-04-01", "am_999": 150000.0}])
    seed.to_parquet(p, index=False)
    count = ibja.backfill_ibja_from_pdf(p)
    df = pd.read_parquet(p)
    assert count == 2
    assert len(df) == 3
    assert "2026-04-01" in df["date"].values


def _stub_pdf(monkeypatch, rows: pd.DataFrame) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    monkeypatch.setattr(ibja, "_get_with_retry", lambda _h: _IBJA_HTML_WITH_PDF_LINK)
    monkeypatch.setattr(ibja, "_download_pdf_bytes", lambda _url: b"pdf")
    monkeypatch.setattr(ibja, "_parse_ibja_pdf", lambda _b: rows)


def test_backfill_completes_a_stored_row_whose_pm_rate_is_null(tmp_path, monkeypatch):
    """2026-10-14: the run that wrote the AM row never merged, so the PM fix was never stored."""
    pdf = _make_backfill_df()
    _stub_pdf(monkeypatch, pdf)
    p = tmp_path / "ibja.parquet"
    pm_true = float(pdf.loc[pdf["date"] == "2026-05-18", "pm_916"].iloc[0])
    partial = pdf[pdf["date"] == "2026-05-18"].copy()
    partial["pm_916"] = float("nan")
    partial["pm_999"] = float("nan")
    partial.to_parquet(p, index=False)
    count = ibja.backfill_ibja_from_pdf(p)
    df = pd.read_parquet(p).set_index("date")
    assert count == 2  # one stored row completed + the other PDF day appended
    assert df.loc["2026-05-18", "pm_916"] == pm_true
    assert df.loc["2026-05-18", "am_916"] == 144564.0  # untouched
    assert ibja.backfill_ibja_from_pdf(p) == 0  # now complete: a second run changes nothing


def test_backfill_never_overwrites_a_stored_rate(tmp_path, monkeypatch):
    pdf = _make_backfill_df()
    _stub_pdf(monkeypatch, pdf)
    p = tmp_path / "ibja.parquet"
    stored = pdf.copy()
    stored.loc[stored["date"] == "2026-05-18", "pm_916"] = 1.0  # differs from the PDF on purpose
    stored.to_parquet(p, index=False)
    assert ibja.backfill_ibja_from_pdf(p) == 0
    assert pd.read_parquet(p).set_index("date").loc["2026-05-18", "pm_916"] == 1.0


def test_backfill_adds_a_rate_column_the_stored_file_lacks(tmp_path, monkeypatch):
    pdf = _make_backfill_df()
    _stub_pdf(monkeypatch, pdf)
    p = tmp_path / "ibja.parquet"
    pd.DataFrame([{"date": "2026-05-18", "am_916": 144564.0}]).to_parquet(p, index=False)
    assert ibja.backfill_ibja_from_pdf(p) == 2  # 1 completed, 1 appended
    row = pd.read_parquet(p).set_index("date").loc["2026-05-18"]
    assert row["pm_916"] == 144489.0 and row["am_916"] == 144564.0


# ---------------------------------------------------------------------------
# ADR 025 — IBJA-primary business-day gap (T9/T9_ESCALATE + display backstop)
# ---------------------------------------------------------------------------


def test_business_days_since_weekend_is_zero_gap():
    """Friday close is 0 business-days stale all weekend — expected, not a gap."""
    fri = date(2026, 7, 17)
    assert ibja.business_days_since(fri, date(2026, 7, 18)) == 0  # Saturday
    assert ibja.business_days_since(fri, date(2026, 7, 19)) == 0  # Sunday


def test_business_days_since_monday_before_publish_is_one():
    """Monday (before that day's own publish lands) is 1 — normal, not an outage."""
    fri = date(2026, 7, 17)
    assert ibja.business_days_since(fri, date(2026, 7, 20)) == 1  # Monday


def test_business_days_since_two_missed_weekdays_is_two():
    """A genuinely missed weekday (e.g. Monday holiday, still stale Tuesday) counts up."""
    fri = date(2026, 7, 17)
    assert ibja.business_days_since(fri, date(2026, 7, 21)) == 2  # Tuesday


def test_business_days_since_same_day_is_zero():
    assert ibja.business_days_since(date(2026, 7, 17), date(2026, 7, 17)) == 0


def test_latest_ibja_date_missing_file_returns_none(tmp_path):
    assert ibja.latest_ibja_date(tmp_path / "missing.parquet") is None


def test_latest_ibja_date_all_null_pm916_returns_none(tmp_path):
    p = tmp_path / "ibja.parquet"
    pd.DataFrame({"date": ["2026-07-16", "2026-07-17"], "pm_916": [None, None]}).to_parquet(
        p, index=False
    )
    assert ibja.latest_ibja_date(p) is None


def test_latest_ibja_date_returns_max_valid_row(tmp_path):
    p = tmp_path / "ibja.parquet"
    pd.DataFrame(
        {"date": ["2026-07-15", "2026-07-16", "2026-07-17"], "pm_916": [144000.0, None, 144500.0]}
    ).to_parquet(p, index=False)
    assert ibja.latest_ibja_date(p) == date(2026, 7, 17)


def test_compute_ibja_gap_business_days_missing_parquet_returns_none(tmp_path):
    now_ist = datetime(2026, 7, 18, 14, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
    assert ibja.compute_ibja_gap_business_days(now_ist, tmp_path / "missing.parquet") is None


def test_compute_ibja_gap_business_days_weekend_is_zero(tmp_path):
    p = tmp_path / "ibja.parquet"
    pd.DataFrame({"date": ["2026-07-17"], "pm_916": [144000.0]}).to_parquet(p, index=False)
    now_ist = datetime(2026, 7, 18, 14, 0, tzinfo=ZoneInfo("Asia/Kolkata"))  # Saturday
    assert ibja.compute_ibja_gap_business_days(now_ist, p) == 0
