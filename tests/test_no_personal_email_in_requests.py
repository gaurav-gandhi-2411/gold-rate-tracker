"""No request this project makes may carry a personal email address (GG, 2026-12-27).

Two checks: every tracked file that can make or configure a request is searched for any email address, and
the real fetchers are run with the network replaced, so that a header put together at run time is seen too.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
import requests
from ml import ibja
from ml.sources import grt, malabar, polite_http

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://gaurav-gandhi-2411.github.io/gold-rate-tracker/"
EMAIL = re.compile(
    r"[A-Za-z0-9._%+-]+(?:@|%40|\\u0040|\\x40|&#64;)[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"
)
# Addresses that are nobody's mailbox: GitHub's own, reserved names, and Sentry's public key address.
FINE = re.compile(
    r"@(?:users\.noreply\.github\.com|example\.(?:com|invalid)|[a-z0-9.]+\.ingest\.de\.sentry\.io)$"
)


def personal(text: str) -> list[str]:
    return [m for m in EMAIL.findall(text) if not FINE.search(m)]


def code_files() -> list[Path]:
    """Every tracked text file except Markdown (for people), tests, and stored data and report output."""
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True, timeout=60
    ).stdout.decode("utf-8")
    keep = []
    for p in filter(None, out.split("\0")):
        code = Path(p).suffix in (".py", ".js", ".mjs", ".sh", ".yml")
        if p.endswith(".md") or p.startswith("tests/"):
            continue
        if p.startswith(("data/", "reports/", "archive/")) and not code:
            continue
        f = ROOT / p
        if f.is_file() and b"\0" not in f.read_bytes()[:8000]:
            keep.append(f)
    return keep


def test_no_code_or_config_file_holds_a_personal_address() -> None:
    files = code_files()
    names = {f.relative_to(ROOT).as_posix() for f in files}
    must = {"ml/ibja.py", "ml/sources/polite_http.py", "scraper/scrape.js", "app.js", ".github/workflows/check-price.yml", "worker-deadman/src/index.mjs", "Makefile", "ml/requirements.txt"}  # fmt: skip
    assert must <= names
    hits = {
        f.relative_to(ROOT).as_posix(): found
        for f in files
        if f.exists() and (found := personal(f.read_text(encoding="utf-8", errors="replace")))
    }
    assert hits == {}


@pytest.mark.parametrize(
    "bad",
    [
        "x (a.b@gmail.com)",
        "mailto:me@some-host.co.in",
        "?email=me%40gmail.com",
        "a+b@yahoo.co.uk",
        r"a.b\u0040gmail.com",
        "a.b&#64;gmail.com",
    ],
)
def test_the_search_sees_a_personal_address(bad: str) -> None:
    assert personal(bad)


def test_the_search_leaves_the_other_shapes_alone() -> None:
    assert not personal(
        "actions@users.noreply.github.com t@example.com uses: actions/checkout@v7.0.1 chart.js@4.4.6"
    )


class _Reply:
    status_code = 200
    ok = True
    text = "<html></html>"
    content = b"<html></html>"
    headers: dict[str, str] = {}  # noqa: RUF012

    def raise_for_status(self) -> None: ...

    def json(self) -> dict[str, Any]:
        return {}


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, ...]]:
    calls: list[tuple[Any, ...]] = []

    def fake(*args: Any, **kw: Any) -> _Reply:
        calls.append((args, kw))
        return _Reply()

    for name in ("get", "post", "request"):
        monkeypatch.setattr(requests, name, fake)
    monkeypatch.setattr(ibja.time, "sleep", lambda _s: None)
    return calls


def _run(fetch: Any) -> None:
    try:
        fetch()
    except Exception as exc:  # the empty page is refused; only what was sent matters here
        assert not isinstance(exc, (NameError, AttributeError))


@pytest.mark.parametrize(
    "fetch",
    [
        ibja.fetch_ibja_daily,
        ibja._fetch_pdf_frame,
        lambda: ibja._download_pdf_bytes("https://ibjarates.com/rates.pdf"),
        grt.fetch_grt,
        malabar.fetch_malabar,
    ],
    ids=["ibja daily", "ibja backfill page", "ibja backfill pdf", "grt", "malabar"],
)
def test_what_each_fetcher_really_sends(fetch: Any, sent: list[tuple[Any, ...]]) -> None:
    _run(fetch)
    assert sent, "nothing was sent, so nothing was checked"
    for args, kw in sent:
        assert personal(repr((args, kw))) == []
        assert SITE in kw["headers"]["User-Agent"]


def test_one_user_agent() -> None:
    assert ibja._USER_AGENT == polite_http.USER_AGENT
