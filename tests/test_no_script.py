"""The pages before any script has run, or with JavaScript off: light on a light device, a notice that says why there are
no rates, and the page's own language in its text."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from scripts import build_hi_page as hp

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "style.css").read_text(encoding="utf-8")
EN = (ROOT / "index.html").read_text(encoding="utf-8")
PAGES = {name: text for name, text in hp.outputs().items() if name.endswith(".html")}


def _tokens(selector: str) -> dict[str, str]:
    body = CSS.split("\n" + selector + " {\n", 1)[1].split("\n}\n", 1)[0]
    body = re.sub(r"/\*.*?\*/", "", body, flags=re.S)
    return {k: v.strip() for k, v in re.findall(r"([\w-]+):\s*([^;]+);", body)}


@pytest.mark.parametrize("page", ["", '[data-page="silver"]'])
def test_the_light_colours_without_a_script_are_the_light_colours(page: str) -> None:
    chosen = _tokens(f':root{page}[data-theme="light"]')
    assert len(chosen) >= 12
    copy = CSS.split(
        f"@media (prefers-color-scheme: light) {{\n  :root{page}:not([data-theme]) {{\n", 1
    )[1]
    copy = copy.split("\n  }\n}\n", 1)[0]
    assert {k: v.strip() for k, v in re.findall(r"([\w-]+):\s*([^;]+);", copy)} == chosen


def test_every_light_rule_has_its_twin_without_a_script() -> None:
    # .theme-sun / .theme-moon belong to the switch, which needs JavaScript
    chosen = re.findall(
        r'^:root((?:\[data-page="silver"\])?)\[data-theme="light"\]([^{]*)\{', CSS, re.M
    )
    twins = re.findall(
        r'^  :root((?:\[data-page="silver"\])?):not\(\[data-theme\]\)([^{]*)\{', CSS, re.M
    )
    assert [c for c in chosen if ".theme-" not in c[1]] == twins


def test_every_page_says_why_there_are_no_rates_without_javascript() -> None:
    for name, text in {"index.html": EN, **PAGES}.items():
        assert text.count("<noscript>") == 1, name


def test_the_hindi_pages_carry_hindi_text_before_any_script() -> None:
    hindi = {n: t for n, t in PAGES.items() if n.startswith("hi/")}
    assert len(hindi) == 1 + len(hp.SUB_PAGES)
    strings = (ROOT / "i18n.js").read_text(encoding="utf-8")
    block = strings[strings.index("\n  hi: {") :]
    for name, text in hindi.items():
        filled = 0
        for key, said in re.findall(r'data-i18n="(\w+)"[^<>]*>([^<]*)</', text):
            m = re.search(rf'\n +{key}: ("(?:[^"\\]|\\.)*"),', block)
            if m is None:
                continue  # built by a function: the script fills it in
            want = json.loads(m.group(1))
            assert said.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">") == want, (
                name,
                key,
            )
            filled += 1
        assert filled >= 5, name
    assert "Please turn on JavaScript" not in "".join(hindi.values())


def test_the_site_name_is_on_the_home_page_only() -> None:
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', EN, re.S)
    assert m is not None
    data = json.loads(m.group(1))
    assert (data["@type"], data["url"]) == ("WebSite", hp.HOME)
    assert all("ld+json" not in t for t in PAGES.values())


def test_a_filled_text_is_escaped_and_a_built_one_is_left_alone() -> None:
    strings = '\n  hi: {\n    a: "x < y & z",\n    b: ({ n }) => `${n}`,\n'
    page = '<p data-i18n="a">old</p><p data-i18n="b">kept</p>'
    want = '<p data-i18n="a">x &lt; y &amp; z</p><p data-i18n="b">kept</p>'
    assert hp.fill_text("hi", strings, page) == want


def test_close_buttons_can_be_tapped_and_source_links_do_not_rely_on_colour() -> None:
    for name in ("pwa-help-close", "install-prompt-close", "first-visit-close"):
        rule = CSS.split(f"\n.{name} {{\n", 1)[1].split("}", 1)[0]
        for side in ("min-width", "min-height"):
            size = re.search(rf"{side}: (\d+)px;", rule)
            assert size is not None and int(size.group(1)) >= 24, (name, side)
    assert re.search(r"^\.calc-disclaimer a \{ text-decoration: underline;", CSS, re.M)
