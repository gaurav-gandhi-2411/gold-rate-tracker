"""The two Hindi fonts stay small and still hold every Hindi character and weight the site uses."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FONTS = ("notosans-devanagari-variable.woff2", "notoserif-devanagari-variable.woff2")
FACES = re.compile(r"@font-face \{[^}]*devanagari-variable[^}]*\}")


def site_text() -> str:
    files = [*ROOT.glob("*.js"), *ROOT.glob("*.html"), *ROOT.glob("hi/**/*.html")]
    return "".join(p.read_text(encoding="utf-8") for p in files)


def test_each_file_is_under_80_kb() -> None:
    for name in FONTS:
        assert (ROOT / "fonts" / name).stat().st_size < 80_000, name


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
    used = {int(w) for w in re.findall(r"font-weight:\s*(\d+)\s*;", css)}
    assert used and min(used) >= 400 and max(used) <= 700, used
