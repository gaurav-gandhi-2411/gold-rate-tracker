"""IBJA daily gold rate fetcher.

Data source: ibjarates.com (static HTML, no JavaScript required).

Page structure (verified 2026-05-18):
    Table selector: ``table#TodayRatesTableDataYes``
    Columns: Purity | AM | PM
    Values are in Rs per 10g (e.g. 157821 → Rs 15,782.10 / 10g).

    ibja.co (official IBJA site) was inspected but serves only a single
    AM or PM rate at a time (no dual-column layout). ibjarates.com is the
    sole source that provides both AM and PM in one request.

robots.txt findings (verified 2026-05-18):
    ibja.co:       User-agent: * / Disallow: /cgi-bin/ — scraping allowed
    ibjarates.com: HTTP 404 (no robots.txt) — no restrictions

Usage:
    python -m ml.ibja           # append today's rates and exit
    python -m ml.ibja backfill  # one-time 30-day PDF backfill and exit
"""

from __future__ import annotations

import logging
import math
import numbers
import re
import time
from datetime import UTC, date, datetime, timedelta
from io import StringIO
from pathlib import Path
from urllib.parse import urljoin

import pandas as pd
import requests

from ml.sources.polite_http import USER_AGENT

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
IBJA_PARQUET = DATA_DIR / "ibja_rates.parquet"

_IBJA_URL = "https://ibjarates.com/"
_USER_AGENT = USER_AGENT
_TIMEOUT = 30
_POLITE_DELAY = 1.0  # seconds; ibjarates.com has no Crawl-delay; 1s is conservative
_MAX_FETCH_ATTEMPTS = 3
# Mirrors scraper/scrape.js's retry cadence (5s then 15s) so both CI-side
# fetchers behave consistently against IP-based rate-limiting from GH runners.
_RETRY_BACKOFF_S = (5, 15)

logger = logging.getLogger(__name__)

_PURITY_MAP: dict[str, str] = {
    "Gold 999": "999",
    "Gold 995": "995",
    "Gold 916": "916",
    "Gold 750": "750",
    "Gold 585": "585",
}

# On a day with no rates (Sat/Sun, central holidays, and so far every pre-publish fetch seen),
# ibjarates.com serves the full page with today's table replaced by a notice in this span, e.g.
# "Rates are not published on Central Govt. Holidays & SAT/SUN" (seen 2026-11-01). Over 90
# check-price runs (2026-10-23..11-01) every "no recognised purity rows" failure was this state,
# all 3 attempts failing alike; none was a transient a retry fixed. A missed publish still pages via
# T9 (ml.notifications, >= 2 business days without a new reading).
_NOT_PUBLISHED = re.compile(r'<span[^>]*id="lbl_Message"[^>]*>\s*([^<]{1,200}?)\s*</span>')


class _NotPublishedError(Exception):
    """The page says there are no rates for today; retrying cannot change that."""


# Set by the last fetch_ibja_daily(): the site itself said today's rates are not out yet.
_unpublished = False


def exit_code(appended: bool | None) -> int:
    """The append step's exit code. Rates that are not published yet (every run before the morning fix, a weekend,
    a holiday) are not a failure: only a read that did not work is. A fix that never comes is T9's page."""
    return 0 if appended is not None or _unpublished else 1


def fetch_ibja_daily() -> dict[str, float]:
    """Fetch today's IBJA AM/PM gold rates from ibjarates.com.

    Returns a dict with keys ``am_<purity>`` and ``pm_<purity>`` for each
    recognised purity row. Values are in Rs per 10g.

    Retries up to ``_MAX_FETCH_ATTEMPTS`` times (backoff: ``_RETRY_BACKOFF_S``)
    on any fetch or parse failure — ibjarates.com has started intermittently
    failing from GitHub Actions runner IPs specifically (works fine from
    non-CI IPs), the same failure class as Tanishq's Cloudflare block.
    Returns an empty dict (and logs a summary WARNING) only after every
    attempt fails, except on IBJA's "rates are not published" page (weekends,
    holidays, before the day's first fix): that returns an empty dict after
    one fetch, with the site's notice logged at INFO.
    """
    global _unpublished
    _unpublished = False
    for attempt in range(1, _MAX_FETCH_ATTEMPTS + 1):
        try:
            result = _fetch_and_parse_once(attempt)
        except _NotPublishedError as notice:
            logger.info("ibja: no rates published for today (site notice: %r)", str(notice))
            _unpublished = True
            return {}
        if result:
            return result
        if attempt < _MAX_FETCH_ATTEMPTS:
            delay = _RETRY_BACKOFF_S[attempt - 1]
            logger.warning(
                "ibja: attempt %d/%d failed; retrying in %ds...",
                attempt,
                _MAX_FETCH_ATTEMPTS,
                delay,
            )
            time.sleep(delay)

    logger.warning("ibja: all %d attempts failed — no rates fetched", _MAX_FETCH_ATTEMPTS)
    return {}


def _fetch_and_parse_once(attempt: int) -> dict[str, float]:
    """Single fetch+parse attempt. Returns {} (with diagnostic WARNING) on failure."""
    time.sleep(_POLITE_DELAY)
    headers = {"User-Agent": _USER_AGENT}

    html = _get_with_retry(headers)
    if html is None:
        return {}

    body_len = len(html)
    snippet = html[:500]

    try:
        tables = pd.read_html(StringIO(html))
    except Exception as exc:
        logger.warning(
            "ibja: could not parse HTML tables (attempt %d): %s body_len=%d snippet=%r",
            attempt,
            exc,
            body_len,
            snippet,
        )
        return {}

    if not tables:
        logger.warning(
            "ibja: no tables found on page (attempt %d) body_len=%d snippet=%r",
            attempt,
            body_len,
            snippet,
        )
        return {}

    df = tables[0]
    if df.shape[1] < 3:
        logger.warning(
            "ibja: expected >=3 columns, got %d (attempt %d) body_len=%d snippet=%r",
            df.shape[1],
            attempt,
            body_len,
            snippet,
        )
        return {}

    df.columns = pd.Index([str(c).strip() for c in df.columns])
    purity_col, am_col, pm_col = df.columns[0], df.columns[1], df.columns[2]

    result: dict[str, float] = {}
    for _, row in df.iterrows():
        key = str(row[purity_col]).strip()
        if key not in _PURITY_MAP:
            continue
        suffix = _PURITY_MAP[key]
        # AM and PM are parsed one at a time: a PM cell that is not a number yet ('---') must not
        # drop the AM fix that is already published.
        for name, cell in ((f"am_{suffix}", row[am_col]), (f"pm_{suffix}", row[pm_col])):
            try:
                value = float(str(cell).replace(",", ""))
            except (ValueError, TypeError) as exc:
                logger.warning("ibja: could not parse %s %s: %s", key, name, exc)
                continue
            if is_rate(value):
                result[name] = value
            else:  # a 0 (or negative) is no rate: stored as missing so the real fix can fill it
                logger.info("ibja: %s is %r on the page; stored as missing", name, value)

    if not result:
        notice = _NOT_PUBLISHED.search(html)
        if notice:
            raise _NotPublishedError(notice.group(1))
        logger.warning(
            "ibja: no recognised purity rows parsed from table (attempt %d) body_len=%d snippet=%r",
            attempt,
            body_len,
            snippet,
        )
    return result


def is_rate(value: object) -> bool:
    """True for a real rate: a finite number above zero. 0 and NaN both mean "no fix yet".

    Any real number counts, including numpy integers and float32 (a parquet column can come back as
    int64): an int-typed stored rate is a rate, not a missing one. bool and pd.NA are not rates."""
    if not isinstance(value, numbers.Real) or isinstance(value, bool):
        return False
    as_float = float(value)  # numpy ints and float32 compare as plain floats; typed for mypy
    return math.isfinite(as_float) and as_float > 0


def _get_with_retry(headers: dict[str, str]) -> str | None:
    """GET _IBJA_URL with a single retry on 5xx. Returns HTML str or None."""
    for attempt in range(2):
        try:
            resp = requests.get(_IBJA_URL, headers=headers, timeout=_TIMEOUT)
            if resp.status_code < 500:
                resp.raise_for_status()
                return resp.text
            logger.warning("ibja: HTTP %d on attempt %d", resp.status_code, attempt + 1)
            if attempt == 0:
                time.sleep(_POLITE_DELAY)
        except requests.RequestException as exc:
            logger.warning("ibja: request failed (attempt %d): %s", attempt + 1, exc)
            if attempt == 0:
                time.sleep(_POLITE_DELAY)
    return None


def load_ibja_parquet(path: Path | None = None) -> pd.DataFrame:
    """Load ibja_rates.parquet. Returns empty DataFrame if file does not exist."""
    p = path or IBJA_PARQUET
    if not p.exists():
        return pd.DataFrame()
    return pd.read_parquet(p)


def latest_ibja_date(path: Path | None = None) -> date | None:
    """Most recent date with a non-null pm_916 row in ibja_rates.parquet.

    Returns None if the parquet is missing/empty/unreadable/has no valid pm_916
    row — a fresh or reset store is not a capture failure, so callers should
    treat None as "nothing to gate on" rather than an error.
    """
    try:
        df = load_ibja_parquet(path)
        if df.empty or "pm_916" not in df.columns:
            return None
        valid = df[df["pm_916"] > 0]  # NaN and 0 both mean "no PM fix"
        if valid.empty:
            return None
        return pd.to_datetime(valid["date"]).max().date()
    except Exception as exc:
        logger.warning("latest_ibja_date: could not read ibja_rates.parquet: %s", exc)
        return None


def business_days_since(last_date: date, today: date) -> int:
    """Count weekdays (Mon-Fri) strictly after last_date, through today inclusive.

    IBJA never publishes Sat/Sun ("Rates are not published on Central Govt.
    Holidays & SAT/SUN"), so a weekend gap is not a capture failure — it's the
    calendar working as expected. This is why the gap is measured in business
    days, not wall-clock hours: a Friday-close reading is 0 business-days stale
    all weekend (correct — nothing was missed), 1 on Monday before that day's
    own publish lands (also expected — just hasn't arrived yet), and only
    reaches 2+ when an actual weekday publish opportunity was missed. Does not
    know about ad-hoc govt holidays (unpredictable, no calendar available) — an
    isolated one-off holiday just delays the gap count by one day, the same
    tolerance already accepted for T10's snapshot-gap check.
    """
    gap = 0
    d = last_date
    while d < today:
        d += timedelta(days=1)
        if d.weekday() < 5:  # Monday=0 ... Friday=4
            gap += 1
    return gap


def compute_ibja_gap_business_days(
    now_ist: datetime,
    path: Path | None = None,
) -> int | None:
    """Business-day gap since the most recent valid IBJA pm_916 reading.

    Returns None when there is no valid IBJA data at all (missing/empty
    parquet) — nothing to gate on, distinct from a genuine gap of 0+.
    """
    last = latest_ibja_date(path)
    if last is None:
        return None
    return business_days_since(last, now_ist.date())


def append_ibja_today(path: Path | None = None) -> bool | None:
    """Fetch today's IBJA rates and append (or update) the parquet store.

    The PM fix publishes at ~17:00 IST; the AM fix at ~09:30 IST.  Early CI
    runs (pre-AM) may write today's row with null rates.  When a fresh fetch
    has a valid pm_916 and the stored row has a null pm_916, the existing row
    is updated in-place so that post-PM-fix runs fill in the complete data.
    Without this upsert, the write-once skip would leave pm_916 null forever,
    blocking calibration from accumulating valid overlap pairs.

    Returns:
        True   — new row appended or existing row updated with PM rate
        False  — already in parquet and up to date (no-op, not an error)
        None   — fetch failed; parquet not updated
    """
    rates = fetch_ibja_daily()
    if not rates:
        # fetch_ibja_daily already logged why: a WARNING for a real failure, INFO for a no-publish
        # day. Paging for a missed publish is T9's job (business-day gap), not this line's.
        logger.info("ibja: no rates fetched — parquet not updated")
        return None

    today = date.today().isoformat()
    existing = load_ibja_parquet(path)

    if not existing.empty and "date" in existing.columns and today in existing["date"].values:
        # Row exists — check if pm_916 is null and the new fetch has a valid value.
        # The pm_916 column may not exist at all if a pre-AM-fix run only wrote am_ data.
        new_pm = rates.get("pm_916")
        if "pm_916" in existing.columns:
            existing_pm_series = existing.loc[existing["date"] == today, "pm_916"]
            # a stored 0 is as missing as NaN: it was written before the PM fix was published
            existing_pm_null = existing_pm_series.empty or not is_rate(existing_pm_series.iloc[0])
        else:
            existing_pm_null = True  # column absent → treat as null

        if is_rate(new_pm) and existing_pm_null:
            # Upsert: write all rates from the fresh fetch into the existing row,
            # adding new columns (e.g. pm_916) if they weren't present before.
            for col, val in rates.items():
                existing.loc[existing["date"] == today, col] = val
            existing.loc[existing["date"] == today, "fetched_at"] = datetime.now(UTC).isoformat()
            p = path or IBJA_PARQUET
            p.parent.mkdir(parents=True, exist_ok=True)
            existing.to_parquet(p, index=False)
            logger.info("ibja: updated pm_916 for %s (was null, now %.1f)", today, new_pm)
            return True
        logger.info("ibja: %s already in parquet — skipping", today)
        return False

    row = {"date": today, "fetched_at": datetime.now(UTC).isoformat(), **rates}
    combined = pd.concat([existing, pd.DataFrame([row])], ignore_index=True)

    p = path or IBJA_PARQUET
    p.parent.mkdir(parents=True, exist_ok=True)
    combined.to_parquet(p, index=False)
    logger.info("ibja: appended %s to parquet (%d rows total)", today, len(combined))
    return True


REFRESH_LOOKBACK_DAYS = 7  # how far back a null PM cell is looked for each run


def _fetch_pdf_frame() -> pd.DataFrame:
    """The 30-day archive PDF parsed into rows (empty on any failure; each step logs why)."""
    time.sleep(_POLITE_DELAY)
    html = _get_with_retry({"User-Agent": _USER_AGENT})
    pdf_url = _extract_pdf_url(html) if html else None
    pdf_bytes = _download_pdf_bytes(pdf_url) if pdf_url else None
    return _parse_ibja_pdf(pdf_bytes) if pdf_bytes else pd.DataFrame()


def refresh_recent_null_pm(
    path: Path | None = None,
    today: date | None = None,
    lookback_days: int = REFRESH_LOOKBACK_DAYS,
    pdf_loader=_fetch_pdf_frame,
) -> int:
    """Fill a PM cell that is still null on a row of the last ``lookback_days`` days.

    ``append_ibja_today`` only ever upserts TODAY's row. A row written before the 17:00 IST fix
    stays null once the day is over unless a run lands after the fix on the same IST date, and
    the monthly backfill sees a 30-day window only (2026-05-19..29: eight rows stayed null for
    months). So every run looks back, and only when such a row exists reads the archive PDF.
    Only NULL cells are filled; a stored value is never overwritten. The PDF is fetched only if a
    row needs it. Returns the number of rows completed (0 = nothing to do or nothing published).
    """
    p = path or IBJA_PARQUET
    existing = load_ibja_parquet(p)
    if existing.empty or "date" not in existing.columns or "pm_916" not in existing.columns:
        return 0
    day = today or date.today()
    cutoff = (day - timedelta(days=lookback_days)).isoformat()
    recent = existing[(existing["date"] >= cutoff) & (existing["date"] < day.isoformat())]
    stale = recent[~recent["pm_916"].map(is_rate)]
    if stale.empty:
        return 0
    pdf_rows = pdf_loader()
    if pdf_rows.empty:
        logger.info("ibja: refresh: %d recent row(s) with a null PM; PDF unavailable", len(stale))
        return 0
    pdf_rows = pdf_rows[pdf_rows["date"].isin(set(stale["date"]))]
    merged, changed = _fill_null_rates(existing, pdf_rows)
    if changed:
        merged.to_parquet(p, index=False)
        logger.info("ibja: refresh: completed %d recent row(s) from the PDF", changed)
    return changed


def _extract_pdf_url(html: str) -> str | None:
    """Extract the absolute 30-day PDF URL from ibjarates.com HTML.

    The link has href like ``../UploadedFiles/30DaysPdf/Pdf_XXXX_timestamp_....pdf``.
    urljoin resolves it correctly against the base URL.
    """
    match = re.search(r'href="([^"]*30DaysPdf[^"]*\.pdf)"', html, re.IGNORECASE)
    if not match:
        return None
    return urljoin(_IBJA_URL, match.group(1))


def _download_pdf_bytes(url: str) -> bytes | None:
    """Download a PDF and return raw bytes, or None on error."""
    headers = {"User-Agent": _USER_AGENT}
    try:
        resp = requests.get(url, headers=headers, timeout=_TIMEOUT)
        resp.raise_for_status()
        return resp.content
    except requests.RequestException as exc:
        logger.warning("ibja: PDF download failed (%s): %s", url, exc)
        return None


# PDF column index of each stored rate (0=Date, 11 and 12 are silver and ignored).
_PDF_COLUMNS = {
    "am_999": 1,
    "pm_999": 2,
    "am_995": 3,
    "pm_995": 4,
    "am_916": 5,
    "pm_916": 6,
    "am_750": 7,
    "pm_750": 8,
    "am_585": 9,
    "pm_585": 10,
}


def _pdf_cell(row: list, idx: int) -> float:
    """One PDF table cell as a rate, or NaN when it is blank, '-' or not a number."""
    try:
        return float(str(row[idx]).replace(",", "").strip())
    except (ValueError, TypeError, IndexError):
        return float("nan")


def _null_non_rates(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Set every stored rate cell that is 0 or negative to NaN (never touches a positive or NaN
    cell). Returns (frame, number of cells changed): a stored 0 is no rate, and the PDF may not
    have a value to replace it with (IBJA published nothing for that fix)."""
    out = df.copy()
    changed = 0
    for col in [c for c in out.columns if c.startswith(("am_", "pm_"))]:
        bad = out[col].notna() & ~(out[col] > 0)
        changed += int(bad.sum())
        out.loc[bad, col] = float("nan")
    return out, changed


def _parse_ibja_pdf(pdf_bytes: bytes) -> pd.DataFrame:
    """Parse ibjarates.com 30-day PDF bytes into ibja_rates schema rows.

    Column layout (positional, verified 2026-05-18):
        0=Date, 1=G999 AM, 2=G999 PM, 3=G995 AM, 4=G995 PM,
        5=G916 AM, 6=G916 PM, 7=G750 AM, 8=G750 PM, 9=G585 AM, 10=G585 PM,
        11=S999 AM (silver, ignored), 12=S999 PM (silver, ignored)
    Rows 0 and 1 are header/units; data rows start at index 2.
    Weekend rows have 'SAT' or 'SUN' in col[1]; holiday rows have 'Holiday'.
    """
    try:
        import pdfplumber
    except ImportError:
        logger.warning("ibja: pdfplumber not installed; PDF backfill unavailable")
        return pd.DataFrame()

    import io

    rows: list[dict] = []
    now_utc = datetime.now(UTC).isoformat()
    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            for page in pdf.pages:
                tables = page.extract_tables()
                if not tables:
                    continue
                for row in tables[0][2:]:  # skip header + units rows
                    if not row[0]:
                        continue
                    am_val = str(row[1]).strip() if row[1] else ""
                    if am_val in ("SUN", "SAT") or "Holiday" in am_val:
                        continue
                    try:
                        date_iso = pd.to_datetime(row[0].strip(), format="%d-%b-%y").strftime(
                            "%Y-%m-%d"
                        )
                    except (ValueError, TypeError):
                        logger.warning("ibja: PDF: could not parse date '%s'", row[0])
                        continue
                    # One cell at a time: a '-' (a fix IBJA did not publish, e.g. the PM fix of
                    # 2026-11-10) is a missing rate for THAT cell only; it used to drop the whole row,
                    # so the backfill could never complete or correct that day.
                    cells = {name: _pdf_cell(row, idx) for name, idx in _PDF_COLUMNS.items()}
                    if not any(v == v for v in cells.values()):  # all NaN: nothing was published
                        logger.warning("ibja: PDF: no rate published in the row for %s", row[0])
                        continue
                    rows.append({"date": date_iso, "fetched_at": now_utc, **cells})
    except Exception as exc:
        logger.warning("ibja: pdfplumber failed: %s", exc)
        return pd.DataFrame()

    frame = pd.DataFrame(rows)
    rate_cols = [c for c in frame.columns if c.startswith(("am_", "pm_"))]
    frame[rate_cols] = frame[rate_cols].where(frame[rate_cols] > 0)  # a 0 or negative is no rate
    return frame


def _fill_null_rates(existing: pd.DataFrame, pdf_rows: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Complete stored rows that have a null rate from the PDF's row for the same day.

    A stored row can be partial: the run that wrote it came before that day's PM fix, and the run
    that would have filled it never merged its data PR (2026-10-14: the sync token expired, so the
    PM fix of that day was never stored). The date-only skip below would then keep that row
    incomplete forever. Only NULL cells are filled; a value already stored is never overwritten.
    Returns (frame, number of rows changed).
    """
    if existing.empty or pdf_rows.empty:
        return existing, 0
    existing = existing.copy()
    changed = 0
    rate_cols = [c for c in pdf_rows.columns if c.startswith(("am_", "pm_"))]
    by_date = pdf_rows.set_index("date")
    for col in rate_cols:
        if col not in existing.columns:
            existing[col] = float("nan")
    touched: set[str] = set()
    for idx, d in existing["date"].items():
        if d not in by_date.index:
            continue
        src = by_date.loc[d]
        if isinstance(src, pd.DataFrame):  # duplicated date in the PDF: take the first row
            src = src.iloc[0]
        for col in rate_cols:
            if not is_rate(existing.at[idx, col]) and is_rate(src[col]):  # a stored 0 is no rate
                existing.at[idx, col] = src[col]
                touched.add(d)
    changed = len(touched)
    return existing, changed


def backfill_ibja_from_pdf(path: Path | None = None) -> int:
    """Fetch ibjarates.com, extract the 30-day PDF URL, download, parse, append.

    Idempotent: rows whose date already exists in the parquet are skipped, except that a stored
    row with a NULL rate is completed from the PDF (``_fill_null_rates``).
    Returns the count of rows appended or completed (0 on failure or if already current).
    """
    time.sleep(_POLITE_DELAY)
    html = _get_with_retry({"User-Agent": _USER_AGENT})
    if html is None:
        logger.warning("ibja: backfill_ibja_from_pdf: HTML fetch failed")
        return 0

    pdf_url = _extract_pdf_url(html)
    if pdf_url is None:
        logger.warning("ibja: backfill_ibja_from_pdf: no PDF URL found in HTML")
        return 0
    logger.info("ibja: backfill PDF URL: %s", pdf_url)

    pdf_bytes = _download_pdf_bytes(pdf_url)
    if pdf_bytes is None:
        return 0

    df_new = _parse_ibja_pdf(pdf_bytes)
    if df_new.empty:
        logger.warning("ibja: backfill_ibja_from_pdf: PDF parse returned empty DataFrame")
        return 0

    existing = load_ibja_parquet(path)
    filled = 0
    cleaned = 0
    if not existing.empty and "date" in existing.columns:
        existing, cleaned = _null_non_rates(existing)  # a stored 0 -> missing, then fillable
        if cleaned:
            logger.info(
                "ibja: backfill_ibja_from_pdf: %d stored rate cell(s) of 0 set to missing", cleaned
            )
        existing, filled = _fill_null_rates(existing, df_new)
        known_dates = set(existing["date"].values)
        df_new = df_new[~df_new["date"].isin(known_dates)].reset_index(drop=True)

    if df_new.empty and filled == 0 and cleaned == 0:
        logger.info("ibja: backfill_ibja_from_pdf: no new rows (all dates already present)")
        return 0

    p = path or IBJA_PARQUET
    p.parent.mkdir(parents=True, exist_ok=True)
    combined = pd.concat([existing, df_new], ignore_index=True) if not df_new.empty else existing
    combined.to_parquet(p, index=False)
    logger.info(
        "ibja: backfill_ibja_from_pdf: appended %d rows, completed %d partial rows, "
        "cleaned %d zero cell(s) (%d total)",
        len(df_new),
        filled,
        cleaned,
        len(combined),
    )
    return len(df_new) + filled + cleaned


if __name__ == "__main__":
    import argparse

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="IBJA gold rate data")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("append", help="Append today's rates (default)")
    sub.add_parser("backfill", help="One-time 30-day PDF backfill")
    args = parser.parse_args()
    if args.cmd == "backfill":
        n = backfill_ibja_from_pdf()
        raise SystemExit(0 if n >= 0 else 1)
    else:
        # True (appended) and False (already present) are both success — exit 0.
        # None: the fetch failed (exit 1), or nothing is published yet (exit 0).
        appended = append_ibja_today()
        try:  # a refresh problem must never fail the append step
            refresh_recent_null_pm()
        except Exception as exc:
            logger.warning("ibja: refresh of recent null PM cells failed: %s", exc)
        raise SystemExit(exit_code(appended))
