"""The site's text fonts stay small and still hold every character, weight and shaping rule the site uses.

tests/fixtures/site_fonts.json says what each file holds (scripts/make_site_fonts.py writes it), tied to the file's
hash, so only one test here needs a font library: the one that reads the files themselves.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest
from scripts import make_site_fonts

ROOT = Path(__file__).resolve().parent.parent
HELD = json.loads((ROOT / "tests/fixtures/site_fonts.json").read_text(encoding="utf-8"))
HINDI = ("notosans-devanagari-variable.woff2", "notoserif-devanagari-variable.woff2")
LATIN = {"fraunces-variable-latin.woff2": 50_000, "dmsans-variable-latin.woff2": 20_000}
FACES = re.compile(r"@font-face \{[^}]*devanagari-variable[^}]*\}")


def characters(name: str) -> set[int]:
    pairs = (r.split("-") for r in HELD[name]["characters"])
    return {c for a, b in pairs for c in range(int(a, 16), int(b, 16) + 1)}


def site_text() -> str:
    files = [p for g in ("*.js", "*.css", "*.html", "hi/**/*.html") for p in ROOT.glob(g)]
    text = "".join(p.read_text(encoding="utf-8") for p in files)
    escapes = re.findall(r"\\u([0-9A-Fa-f]{4})|&#x([0-9A-Fa-f]{2,5});", text)
    return text + "".join(chr(int(a or b, 16)) for a, b in escapes)


def test_each_file_is_the_one_described_and_stays_small() -> None:
    limits = {**dict.fromkeys(HINDI, 80_000), **LATIN}
    assert set(HELD) == set(limits)
    for name, most in limits.items():
        data = (ROOT / "fonts" / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == HELD[name]["sha256"], name
        assert len(data) < most, name


def test_the_description_is_what_the_files_hold() -> None:
    pytest.importorskip("fontTools")
    pytest.importorskip("brotli")
    for name, held in HELD.items():
        assert make_site_fonts.contents(ROOT / "fonts" / name) == held


def test_every_latin_character_of_the_site_that_the_full_fonts_had_is_kept() -> None:
    # never in the full Latin files, so the reader's own font draws them: arrows left and right, box lines, icons
    never = {
        0x2190,
        0x2192,
        0x21BB,
        0x2248,
        0x2264,
        0x2265,
        0x25CB,
        0x2715,
        0x2728,
        0x20B9,
        0x3A6,
        0x3A8,
    }
    other = r"[\u0900-\u097f\u200c\u200d\u2500\u2550]"
    used = {ord(c) for c in site_text() if ord(c) >= 0x20 and not re.match(other, c)}
    assert 0x203A in used  # the style sheet's own characters count too
    for name in LATIN:
        have = characters(name)
        gone = used - have - never - ({0x2191, 0x2193} if name.startswith("fraunces") else set())
        assert not gone, (name, sorted(map(hex, gone)))
        assert set(range(0x20, 0x7F)) <= have


def test_the_hindi_fonts_hold_the_whole_script_and_its_shaping_rules() -> None:
    # The whole block, not only what the files spell out: the browser itself writes the month names.
    needed = {*range(0x0900, 0x0980), 0x200C, 0x200D, 0x25CC}
    assert not re.search(r"[\u1cd0-\u1cf9\ua830-\ua839\ua8e0-\ua8ff]", site_text())
    rules = "abvm abvs akhn blwf blwm blws cjct dist half locl mark nukt pres psts rkrf rphf"
    for name in HINDI:
        missing = needed - characters(name)
        assert not missing, (name, sorted(map(hex, missing)))
        assert set(rules.split()) <= set(HELD[name]["features"]), name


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
    assert all(held["weights"] == [400, 700] for held in HELD.values())
    used = {int(w) for w in re.findall(r"font-weight:\s*(\d+)\s*;", css)}
    assert used and min(used) >= 400 and max(used) <= 700, used
