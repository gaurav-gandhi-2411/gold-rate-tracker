"""The site's text fonts stay small and still hold every character and weight the site uses."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FONTS = ("notosans-devanagari-variable.woff2", "notoserif-devanagari-variable.woff2")
LATIN = {"fraunces-variable-latin.woff2": 50_000, "dmsans-variable-latin.woff2": 20_000}
FACES = re.compile(r"@font-face \{[^}]*devanagari-variable[^}]*\}")


def site_text() -> str:
    files = [*ROOT.glob("*.js"), *ROOT.glob("*.html"), *ROOT.glob("hi/**/*.html")]
    return "".join(p.read_text(encoding="utf-8") for p in files)


def test_each_file_stays_small() -> None:
    for name, most in {**dict.fromkeys(FONTS, 80_000), **LATIN}.items():
        assert (ROOT / "fonts" / name).stat().st_size < most, name


def test_every_latin_character_of_the_site_that_the_full_fonts_had_is_kept() -> None:
    pytest.importorskip("fontTools")
    pytest.importorskip("brotli")
    from fontTools.ttLib import TTFont

    # never in the full Latin files, so the reader's own font draws them: arrows left and right, box lines, icons
    never = {0x2190, 0x2192, 0x21BB, 0x2248, 0x2265, 0x25CB, 0x2715, 0x2728, 0x20B9, 0x3A6, 0x3A8}
    used = {
        ord(c) for c in site_text() if ord(c) >= 0x20 and not re.match(r"[\u0900-\u097f\u2500]", c)
    }
    for name in LATIN:
        have = set(TTFont(ROOT / "fonts" / name).getBestCmap())
        gone = used - have - never - ({0x2191, 0x2193} if name.startswith("fraunces") else set())
        assert not gone, (name, sorted(map(hex, gone)))
        assert set(range(0x20, 0x7F)) <= have


def test_every_hindi_character_of_the_site_is_in_the_fonts() -> None:
    pytest.importorskip("fontTools")
    pytest.importorskip("brotli")
    from fontTools.ttLib import TTFont

    indic = r"[\u0900-\u097f\u1cd0-\u1cf9\u200c\u200d\ua830-\ua839\ua8e0-\ua8ff]"
    used = {ord(c) for c in re.findall(indic, site_text())}
    assert len(used) > 50
    for name in FONTS:
        missing = used - set(TTFont(ROOT / "fonts" / name).getBestCmap())
        assert not missing, (name, sorted(map(hex, missing)))


def test_the_style_sheet_asks_for_no_weight_or_character_the_files_lack() -> None:
    css = (ROOT / "style.css").read_text(encoding="utf-8")
    faces = FACES.findall(css)
    assert len(faces) == 2
    for face in faces:
        assert "font-weight: 400 700;" in face
        assert "unicode-range: U+0900-097F, U+200C-200D, U+25CC;" in face
    for name in LATIN:
        assert re.search(
            rf'fonts/{re.escape(name)}"\) format\("woff2"\);\s+font-weight: 400 700;', css
        ), name
    used = {int(w) for w in re.findall(r"font-weight:\s*(\d+)\s*;", css)}
    assert used and min(used) >= 400 and max(used) <= 700, used
