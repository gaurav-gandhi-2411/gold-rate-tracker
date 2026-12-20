"""The Hindi URL /hi/ (docs/design/SEARCH_DISCOVERY.md 3.1): a generated copy of index.html that is
truthfully Hindi to a search engine, names its English twin, and serves from the same files."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from scripts import build_hi_page as hp
from scripts import shell_build_tags as tags

ROOT = Path(__file__).resolve().parent.parent
HOME = "https://gaurav-gandhi-2411.github.io/gold-rate-tracker/"
HI = (ROOT / "hi" / "index.html").read_text(encoding="utf-8")
EN = (ROOT / "index.html").read_text(encoding="utf-8")
I18N = (ROOT / "i18n.js").read_text(encoding="utf-8")


def _head(page: str) -> str:
    return page.split("</head>", 1)[0]


def _hreflang(page: str) -> list[tuple[str, str]]:
    return re.findall(r'<link rel="alternate" hreflang="([^"]+)" href="([^"]+)" />', page)


def test_the_hindi_page_is_exactly_what_the_generator_writes() -> None:
    # Any change to index.html (a build-tag bump, a new tag) must be carried over by re-running
    # python scripts/build_hi_page.py; a hand edit to hi/index.html fails here too.
    assert hp.expected() == HI


def test_the_page_is_hindi_whatever_is_stored() -> None:
    assert '<html lang="hi" data-forced-lang="hi">' in HI
    assert EN.startswith('<!doctype html>\n<html lang="en">\n')  # never forced on /
    # the head script reads the forced language before the stored one
    script = re.search(r"<script>\s*\(function \(\) \{(.*?)\}\)\(\);", EN, re.S).group(1)
    assert script.index('getAttribute("data-forced-lang")') < script.index("localStorage.getItem")


def test_base_comes_before_every_relative_url_in_the_head() -> None:
    head = _head(HI)
    base = head.index('<base href="../" />')
    first_relative = min(
        m.start() for m in re.finditer(r'(?:src|href)="(?!https?:|#|\.\./)[^"]+"', head)
    )
    assert base < first_relative
    # the head script's font preloads are relative URLs created at run time: after <base> too
    assert base < head.index("devanagari-preload-sans")


def test_title_and_descriptions_are_the_audited_hindi_strings() -> None:
    hi = hp.hindi_strings(I18N)
    assert f"<title>{hi['pageTitle']}</title>" in HI
    for attr in ('name="description"', 'property="og:description"', 'name="twitter:description"'):
        assert f'<meta {attr} content="{hi["pageDescription"]}" />' in HI
    for attr in ('property="og:title"', 'name="twitter:title"'):
        assert f'<meta {attr} content="{hi["pageTitle"]}" />' in HI
    assert "सोने का भाव" in hi["pageTitle"]  # the phrase people search for (glossary term)


def test_each_page_is_its_own_canonical() -> None:
    assert re.findall(r'<link rel="canonical" href="([^"]+)"', EN) == [HOME]
    assert re.findall(r'<link rel="canonical" href="([^"]+)"', HI) == [HOME + "hi/"]
    assert f'<meta property="og:url" content="{HOME}hi/" />' in HI


def test_both_pages_carry_the_same_reciprocal_hreflang_set() -> None:
    want = [("en", HOME), ("hi", HOME + "hi/"), ("x-default", HOME)]
    assert _hreflang(EN) == want
    assert _hreflang(HI) == want


def test_the_sitemap_names_both_urls_with_the_same_alternates() -> None:
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9", "x": "http://www.w3.org/1999/xhtml"}
    urls = ET.parse(ROOT / "sitemap.xml").getroot().findall("s:url", ns)
    assert [u.find("s:loc", ns).text for u in urls] == [HOME, HOME + "hi/"]
    for u in urls:
        alts = [(a.get("hreflang"), a.get("href")) for a in u.findall("x:link", ns)]
        assert alts == [("en", HOME), ("hi", HOME + "hi/"), ("x-default", HOME)]


def test_the_page_is_served_cached_and_build_tagged() -> None:
    sw = (ROOT / "service-worker.js").read_text(encoding="utf-8")
    assert '"./hi/index.html"' in sw  # sw_shell_files.py allows files only
    assert "hi/index.html" in tags.TAGGED_PAGES
    config = (ROOT / "_config.yml").read_text(encoding="utf-8")
    assert not re.search(r"^\s*-\s*hi/?\s*$", config, re.M)  # the Pages build publishes hi/


def test_the_generator_refuses_an_index_it_does_not_recognise() -> None:
    import pytest

    with pytest.raises(ValueError, match="exactly one match"):
        hp.build(EN.replace('<link rel="canonical"', '<link rel="x"'), I18N)
