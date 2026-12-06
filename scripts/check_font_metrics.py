"""Fail if any self-hosted display font has a glyph deeper than its Windows descent.

Windows (GDI/DirectWrite) can clip ink below usWinDescent and above usWinAscent. For every font in
fonts/*.woff2 this reads usWinAscent/usWinDescent, hhea and typo metrics, then the deepest and tallest glyph
over the font's whole weight range (variable fonts are instanced at their axis ends and at 700), and reports
any glyph that would be cut. It needs fontTools and brotli, so it is a local/analysis check (the test skips
when they are missing); the real-Edge pixel check lives in tests/test_heading_room_headless.js.

Usage: python scripts/check_font_metrics.py [fonts_dir]
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent


def measure(path: Path) -> dict[str, Any]:
    from fontTools.ttLib import TTFont
    from fontTools.varLib.instancer import instantiateVariableFont

    font = TTFont(path)
    os2, hhea = font["OS/2"], font["hhea"]
    out: dict[str, Any] = {
        "file": path.name,
        "upem": font["head"].unitsPerEm,
        "usWinAscent": os2.usWinAscent,
        "usWinDescent": os2.usWinDescent,
        "hhea": (hhea.ascent, hhea.descent),
        "typo": (os2.sTypoAscender, os2.sTypoDescender),
    }
    weights: list[float | None] = [None]
    if "fvar" in font:
        wght = next((a for a in font["fvar"].axes if a.axisTag == "wght"), None)
        if wght is not None:
            candidates = (wght.minValue, wght.defaultValue, wght.maxValue, 700.0)
            weights = sorted({w for w in candidates if wght.minValue <= w <= wght.maxValue})
    deepest, tallest = 0, 0
    for w in weights:
        inst = (
            font if w is None else instantiateVariableFont(TTFont(path), {"wght": w}, inplace=False)
        )
        glyf = inst["glyf"]
        for glyph_name in inst.getBestCmap().values():
            g = glyf[glyph_name]
            if g.numberOfContours == 0:
                continue
            deepest = min(deepest, g.yMin)
            tallest = max(tallest, g.yMax)
    out["deepest"] = deepest
    out["tallest"] = tallest
    out["clipped_below"] = max(0, -deepest - os2.usWinDescent)
    out["clipped_above"] = max(0, tallest - os2.usWinAscent)
    return out


def check(fonts_dir: Path) -> list[dict[str, Any]]:
    return [measure(p) for p in sorted(fonts_dir.glob("*.woff2"))]


def main() -> int:
    rows = check(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "fonts")
    bad = 0
    for r in rows:
        flag = "CLIPPED" if r["clipped_below"] or r["clipped_above"] else "ok"
        bad += flag != "ok"
        print(
            f"{flag:8}{r['file']:42} usWinDescent={r['usWinDescent']} deepest glyph={-r['deepest']} "
            f"usWinAscent={r['usWinAscent']} tallest glyph={r['tallest']} (upem {r['upem']})"
        )
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
