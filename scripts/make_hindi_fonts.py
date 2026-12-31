"""Make the site's two Hindi fonts from the full files Google serves: smaller, with the same letters.

Kept: the Devanagari block, the joiners, the dotted circle, every shaping rule, and the weights the site uses
(400 to 700). Dropped: Vedic signs and other characters no text here uses, and the lighter and heavier weights.
The full files are in git history: `git show 936efdc8:fonts/<name>`.

Usage: python scripts/make_hindi_fonts.py DIR_WITH_THE_FULL_FILES OUT_DIR   (needs fontTools and brotli)
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

NAMES = ("notosans-devanagari-variable.woff2", "notoserif-devanagari-variable.woff2")
KEEP = [0x20, *range(0x0900, 0x0980), 0x200C, 0x200D, 0x25CC]
WEIGHTS = (400, 700)


def make(src: Path, out: Path) -> None:
    from fontTools import subset
    from fontTools.ttLib import TTFont
    from fontTools.varLib import instancer

    font = TTFont(src)
    options = subset.Options()
    options.layout_features = ["*"]
    options.name_IDs = ["*"]  # the copyright and licence lines stay in the file
    options.notdef_outline = True
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=KEEP)
    subsetter.subset(font)
    font.flavor = None
    plain = io.BytesIO()  # the instancer needs a file without the dropped glyphs' leftovers
    font.save(plain)
    plain.seek(0)
    font = instancer.instantiateVariableFont(TTFont(plain), {"wght": WEIGHTS})
    font.flavor = "woff2"
    font.save(out)


def main() -> int:
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    for name in NAMES:
        make(src / name, out / name)
        print(name, (src / name).stat().st_size, "->", (out / name).stat().st_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
