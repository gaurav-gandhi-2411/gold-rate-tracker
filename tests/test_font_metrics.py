"""No self-hosted font has a glyph deeper than its Windows descent; headings do not use Syne (its g reads cut off)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def test_headings_do_not_use_syne() -> None:
    # Syne's "g" has a short flat-footed hook (GG saw it as a cropped g, 2026-12-06); headings use Fraunces (GG's choice).
    css = (ROOT / "style.css").read_text(encoding="utf-8")
    line = next(ln for ln in css.splitlines() if re.match(r"\s*--heading:", ln))
    assert line.split(":", 1)[1].strip().startswith('"Fraunces"'), line
    for page in ("index.html", "how-we-know.html"):
        assert "syne-variable" not in (ROOT / page).read_text(encoding="utf-8")


def test_no_font_glyph_is_deeper_than_usWinDescent_or_taller_than_usWinAscent() -> None:
    pytest.importorskip("fontTools")
    pytest.importorskip("brotli")
    from scripts.check_font_metrics import check

    rows = check(ROOT / "fonts")
    assert len(rows) >= 5
    bad = [r for r in rows if r["clipped_below"] or r["clipped_above"]]
    assert not bad, bad


def test_the_check_detects_a_clipped_font(tmp_path: Path) -> None:
    pytest.importorskip("fontTools")
    pytest.importorskip("brotli")
    from fontTools.ttLib import TTFont
    from scripts.check_font_metrics import measure

    src = TTFont(ROOT / "fonts" / "dmsans-variable-latin.woff2")
    src["OS/2"].usWinDescent = 100  # far less than the glyphs' depth
    out = tmp_path / "clipped.woff2"
    src.save(out)
    m = measure(out)
    assert m["clipped_below"] > 0
