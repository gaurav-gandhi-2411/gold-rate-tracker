"""Make the site's Hindi and Latin text fonts from the full files Google serves: smaller, with the same letters.

Kept: the characters below, every shaping rule, and the weights the site uses (400 to 700). Dropped: Vedic signs,
accented Latin letters and other characters no text here uses, and the lighter and heavier weights.
The full files are in git history: `git show 936efdc8:fonts/<name>`.

Usage: python scripts/make_site_fonts.py DIR_WITH_THE_FULL_FILES OUT_DIR   (needs fontTools and brotli)
It also writes tests/fixtures/site_fonts.json.
"""

from __future__ import annotations

import hashlib
import io
import json
import sys
from pathlib import Path

HINDI = [0x20, *range(0x0900, 0x0980), 0x200C, 0x200D, 0x25CC]
# ASCII; no-break space, section, copyright, degree, plus-minus, middle dot, half, times; dashes, quotes, bullet,
# ellipsis, single angle quote; up and down arrows and minus. tests/test_site_fonts.py fails if the site uses another one the font had.
LATIN = [
    *range(0x20, 0x7F),
    *(0xA0, 0xA7, 0xA9, 0xB0, 0xB1, 0xB7, 0xBD, 0xD7),
    *(
        0x2013,
        0x2014,
        0x2018,
        0x2019,
        0x201C,
        0x201D,
        0x2022,
        0x2026,
        0x203A,
        0x2191,
        0x2193,
        0x2212,
    ),
]
KEEP = {
    "notosans-devanagari-variable.woff2": HINDI,
    "notoserif-devanagari-variable.woff2": HINDI,
    "fraunces-variable-latin.woff2": LATIN,
    "dmsans-variable-latin.woff2": LATIN,
}
WEIGHTS = (400, 700)
# What each file holds, tied to its hash: tests/test_site_fonts.py reads this, so it needs no font library.
CONTENTS = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "site_fonts.json"


def contents(path: Path) -> dict:
    from fontTools.ttLib import TTFont

    font = TTFont(path)
    ranges: list[list[int]] = []
    for code in sorted(font.getBestCmap()):
        if ranges and code == ranges[-1][1] + 1:
            ranges[-1][1] = code
        else:
            ranges.append([code, code])
    weight = next(a for a in font["fvar"].axes if a.axisTag == "wght")
    tables = (font[tag].table for tag in ("GSUB", "GPOS") if tag in font)
    return {
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "characters": [f"{a:04X}-{b:04X}" for a, b in ranges],
        "weights": [weight.minValue, weight.maxValue],
        "features": sorted({f.FeatureTag for t in tables for f in t.FeatureList.FeatureRecord}),
    }


def make(src: Path, out: Path, keep: list[int]) -> None:
    from fontTools import subset
    from fontTools.ttLib import TTFont
    from fontTools.varLib import instancer

    font = TTFont(src, recalcTimestamp=False)  # the same input gives the same bytes
    options = subset.Options()
    options.layout_features = ["*"]
    options.name_IDs = ["*"]  # the copyright and licence lines stay in the file
    options.notdef_outline = True
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=keep)
    subsetter.subset(font)
    font.flavor = None
    plain = io.BytesIO()  # the instancer needs a file without the dropped glyphs' leftovers
    font.save(plain)
    plain.seek(0)
    font = instancer.instantiateVariableFont(
        TTFont(plain, recalcTimestamp=False), {"wght": WEIGHTS}
    )
    font.flavor = "woff2"
    font.save(out)


def main() -> int:
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    for name, keep in KEEP.items():
        make(src / name, out / name, keep)
        print(name, (src / name).stat().st_size, "->", (out / name).stat().st_size)
    held = {name: contents(out / name) for name in KEEP}
    CONTENTS.write_text(json.dumps(held, indent=1) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
