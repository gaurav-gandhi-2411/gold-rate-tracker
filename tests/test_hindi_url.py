"""The Hindi and Tamil URLs /hi/ and /ta/ (docs/design/SEARCH_DISCOVERY.md 3.1): generated copies of index.html
that are truthfully in their language to a search engine, name their twins, and serve from the same files."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from scripts import build_hi_page as hp
from scripts import shell_build_tags as tags

ROOT = Path(__file__).resolve().parent.parent
HOME = "https://gaurav-gandhi-2411.github.io/gold-rate-tracker/"
CODES = ("hi", "ta")
ALTERNATES = [("en", HOME), ("hi", HOME + "hi/"), ("ta", HOME + "ta/"), ("x-default", HOME)]
EN = (ROOT / "index.html").read_text(encoding="utf-8")
PAGE = {c: (ROOT / c / "index.html").read_text(encoding="utf-8") for c in CODES}
STRINGS = {c: (ROOT / hp.STRINGS_FILE[c]).read_text(encoding="utf-8") for c in CODES}


def _hreflang(page: str) -> list[tuple[str, str]]:
    return re.findall(r'<link rel="alternate" hreflang="([^"]+)" href="([^"]+)" />', page)


def test_every_language_page_is_covered_here() -> None:
    assert tuple(hp.STRINGS_FILE) == CODES


@pytest.mark.parametrize("code", CODES)
def test_the_page_is_exactly_what_the_generator_writes(code: str) -> None:
    # Any change to index.html (a build-tag bump, a new tag) must be carried over by re-running
    # python scripts/build_hi_page.py; a hand edit to a generated page fails here too.
    assert hp.expected(code) == PAGE[code]


@pytest.mark.parametrize("code", CODES)
def test_the_page_is_in_its_language_whatever_is_stored(code: str) -> None:
    assert f'<html lang="{code}" data-forced-lang="{code}">' in PAGE[code]
    assert EN.startswith('<!doctype html>\n<html lang="en">\n')  # never forced on /
    # the head script reads the forced language before the stored one
    m = re.search(r"<script>\s*\(function \(\) \{(.*?)\}\)\(\);", EN, re.S)
    assert m is not None
    script = m.group(1)
    assert script.index('getAttribute("data-forced-lang")') < script.index("localStorage.getItem")


@pytest.mark.parametrize("code", CODES)
def test_base_comes_before_every_relative_url_in_the_head(code: str) -> None:
    head = PAGE[code].split("</head>", 1)[0]
    base = head.index('<base href="../" />')
    first_relative = min(
        m.start() for m in re.finditer(r'(?:src|href)="(?!https?:|#|\.\./)[^"]+"', head)
    )
    assert base < first_relative
    # the head script's font preloads are relative URLs created at run time: after <base> too
    assert base < head.index("devanagari-preload-sans")


@pytest.mark.parametrize(
    ("code", "searched"), [("hi", "सोने का भाव"), ("ta", "தங்கம் விலை")]
)  # the phrase people search for (glossary term)
def test_title_and_descriptions_are_the_languages_own_strings(code: str, searched: str) -> None:
    said = hp.page_strings(code, STRINGS[code])
    assert f"<title>{said['pageTitle']}</title>" in PAGE[code]
    for attr in ('name="description"', 'property="og:description"', 'name="twitter:description"'):
        assert f'<meta {attr} content="{said["pageDescription"]}" />' in PAGE[code]
    for attr in ('property="og:title"', 'name="twitter:title"'):
        assert f'<meta {attr} content="{said["pageTitle"]}" />' in PAGE[code]
    assert searched in said["pageTitle"]


def test_each_page_is_its_own_canonical() -> None:
    canonical = r'<link rel="canonical" href="([^"]+)"'
    assert re.findall(canonical, EN) == [HOME]
    for code in CODES:
        assert re.findall(canonical, PAGE[code]) == [f"{HOME}{code}/"]
        assert f'<meta property="og:url" content="{HOME}{code}/" />' in PAGE[code]


def test_every_page_carries_the_same_reciprocal_hreflang_set() -> None:
    assert all(_hreflang(page) == ALTERNATES for page in (EN, *PAGE.values()))


def test_the_sitemap_names_every_url_with_the_same_alternates() -> None:
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9", "x": "http://www.w3.org/1999/xhtml"}
    urls = ET.parse(ROOT / "sitemap.xml").getroot().findall("s:url", ns)
    want = [(p, HOME + hp.url_path(c, p)) for p in ("", *hp.SUB_PAGES) for c in ("en", *CODES)]
    assert [u.findtext("s:loc", None, ns) for u in urls] == [url for _, url in want]
    for (page, _), u in zip(want, urls, strict=True):
        alts = [(a.get("hreflang"), a.get("href")) for a in u.findall("x:link", ns)]
        assert alts == hp.alternates(page)
    assert hp.alternates("") == ALTERNATES


@pytest.mark.parametrize("code", CODES)
def test_the_page_is_served_cached_and_build_tagged(code: str) -> None:
    sw = (ROOT / "service-worker.js").read_text(encoding="utf-8")
    for name in (f"{code}/", hp.STRINGS_FILE[code]):
        assert f'"./{name}"' in sw
    assert f"{code}/index.html" in tags.TAGGED_PAGES
    config = (ROOT / "_config.yml").read_text(encoding="utf-8")
    assert not re.search(rf"^\s*-\s*(?:{code}/?|i18n-{code}\.js)\s*$", config, re.M)  # published


def test_only_the_tamil_page_loads_the_tamil_strings_right_after_the_shared_ones() -> None:
    order = [path for path, _ in tags.refs(PAGE["ta"]) if path.endswith(".js")]
    assert order.index("i18n-ta.js") == order.index("i18n.js") + 1 < order.index("app.js")
    assert "i18n-ta.js" not in EN and "i18n-ta.js" not in PAGE["hi"]


def test_the_language_list_offers_every_page() -> None:
    m = re.search(r'<select class="lang-toggle" id="lang-toggle".*?</select>', EN, re.S)
    assert m is not None
    assert re.findall(r'<option value="(\w+)"', m.group(0)) == ["en", *CODES]


def test_the_generator_refuses_an_index_it_does_not_recognise() -> None:
    with pytest.raises(ValueError, match="exactly one match"):
        hp.build("hi", EN.replace('<link rel="canonical"', '<link rel="x"'), STRINGS["hi"])
    with pytest.raises(ValueError, match=r"no i18n\.js script tag"):
        hp.build("ta", EN.replace('src="i18n.js', 'src="x.js'), STRINGS["ta"])


# --- Pages of their own (SUB_PAGES), in every language ---
SUB = [(p, c) for p in hp.SUB_PAGES for c in ("en", *CODES)]


def test_every_generated_file_is_exactly_what_the_generator_writes() -> None:
    for name, want in hp.outputs().items():
        assert (ROOT / name).read_text(encoding="utf-8") == want, name


@pytest.mark.parametrize(("page", "code"), SUB)
def test_a_sub_page_is_its_own_page_in_its_language(page: str, code: str) -> None:
    path = hp.url_path(code, page)
    html_ = (ROOT / path / "index.html").read_text(encoding="utf-8")
    forced = "" if code == "en" else f' data-forced-lang="{code}"'
    assert f'<html lang="{code}"{forced} data-page="{page}">' in html_
    assert f'<base href="{"../" * path.count("/")}" />' in html_
    assert re.findall(r'<link rel="canonical" href="([^"]+)"', html_) == [HOME + path]
    assert f'<meta property="og:url" content="{HOME}{path}" />' in html_
    assert _hreflang(html_) == hp.alternates(page)
    said = hp.page_strings(code, STRINGS.get(code, STRINGS["hi"]), page)
    assert f"<title>{said['pageTitle']}</title>" in html_
    # one heading, its own script instead of the main page's, and no part of the main page's body
    assert html_.count("<h1") == 1
    scripts = [name for name, _ in tags.refs(html_) if name.endswith(".js")]
    assert hp.SUB_PAGES[page]["script"] in scripts and "app.js" not in scripts
    assert scripts.index("common.js") < scripts.index(hp.SUB_PAGES[page]["script"])
    assert ("chart.js" in html_) == bool(hp.SUB_PAGES[page].get("chart"))
    assert 'id="section-home"' not in html_
    # a reader who chose Tamil goes to the same page in Tamil
    assert f'location.replace("{hp.url_path("ta", page)}"' in html_
    # served, cached and build-tagged
    assert f"{path}index.html" in tags.TAGGED_PAGES
    assert f'"./{path}"' in (ROOT / "service-worker.js").read_text(encoding="utf-8")


@pytest.mark.parametrize("code", ["en", *CODES])
def test_links_to_the_sites_other_pages_stay_in_the_language(code: str) -> None:
    html_ = (ROOT / hp.url_path(code, "") / "index.html").read_text(encoding="utf-8")
    links = re.findall(r'href="([^"]*)" data-lang-href="([^"]*)"', html_)
    assert len(links) >= 2
    assert all(href == (hp.url_path(code, "") + target or "./") for href, target in links)
