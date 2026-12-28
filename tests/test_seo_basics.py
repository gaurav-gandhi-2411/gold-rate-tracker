"""Search basics (docs/design/SEARCH_DISCOVERY.md section 2): one canonical URL, a sitemap of
indexable pages only, and the Pages build serves the sitemap."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOME = "https://gaurav-gandhi-2411.github.io/gold-rate-tracker/"
NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}


def test_home_page_has_exactly_one_canonical_link_to_the_home_url() -> None:
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    links = re.findall(r'<link\s+rel="canonical"\s+href="([^"]+)"', html)
    assert links == [HOME]


def test_home_page_carries_the_search_console_verification_tag_once() -> None:
    # Google re-checks this tag; losing it silently un-verifies the property (GG 2026-12-20)
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    tags = re.findall(r'<meta\s+name="google-site-verification"\s+content="([^"]+)"', html)
    assert tags == ["YxQ6SZ1EQrSYvxbRQNo8__fkRkko51akL6-y66B36s4"]
    head = html.split("</head>", 1)[0]
    assert "google-site-verification" in head


def test_canonical_agrees_with_og_url() -> None:
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    assert f'<meta property="og:url" content="{HOME}" />' in html


def test_sitemap_lists_only_indexable_pages() -> None:
    locs = [e.text for e in ET.parse(ROOT / "sitemap.xml").getroot().findall("s:url/s:loc", NS)]
    assert locs == [
        HOME + p
        for p in (
            "",
            "hi/",
            "ta/",
            "tools/",
            "hi/tools/",
            "ta/tools/",
            "silver/",
            "hi/silver/",
            "ta/silver/",
        )
    ]
    # how-we-know.html is noindex: listing it would contradict itself
    assert 'content="noindex"' in (ROOT / "how-we-know.html").read_text(encoding="utf-8")
    assert not any("how-we-know" in (loc or "") for loc in locs)


def test_sitemap_is_not_excluded_from_the_pages_build() -> None:
    config = (ROOT / "_config.yml").read_text(encoding="utf-8")
    assert "sitemap.xml" not in config
