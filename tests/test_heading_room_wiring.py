"""The heading-room headless check is wired non-blocking, and its CSS fixes stay in place."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINT = (ROOT / ".github" / "workflows" / "lint.yml").read_text(encoding="utf-8")
CSS = (ROOT / "style.css").read_text(encoding="utf-8")


def test_the_headless_check_is_non_blocking_until_five_clean_real_runs() -> None:
    # GG 2026-10-30: a new check starts non-blocking; flipping it is a visible, deliberate change.
    step = LINT.split("Run the heading-room headless test")[1].split("      - name:")[0]
    assert "continue-on-error: true" in step
    assert "node tests/test_heading_room_headless.js" in step


def test_the_headless_check_covers_windows_display_scaling_and_pixel_cropping() -> None:
    # GG 2026-12-06: Edge at 100/125/150%; the pixel check opens every clip and compares screenshots
    src = (ROOT / "tests" / "test_heading_room_headless.js").read_text(encoding="utf-8")
    assert "for (const dpr of [1, 1.25, 1.5])" in src
    assert "clip-path:none" in src and "background-clip:border-box" in src
    assert "fits on one line at 390 px" in src


def test_the_pure_verdict_test_runs_in_the_required_pwa_js_job() -> None:
    assert "tests/test_verdict_day_move.js" in LINT.split("Run PWA pure-function tests")[1]


def _rule(selector: str) -> str:
    m = re.search(rf"^{re.escape(selector)} \{{(.*?)^\}}", CSS, re.S | re.M)
    assert m, selector
    return m.group(1)


def test_boxes_that_clip_or_sit_tight_have_room_for_their_glyphs() -> None:
    hero = _rule(".hero-price")
    assert "background-clip: text" in hero and "padding: 0.16em 0" in hero
    assert "margin: -0.16em 0 calc(var(--space-4) - 0.16em)" in hero  # padding must not move layout
    assert "line-height: 1.25" in _rule(".app-title")
    assert "line-height: 1.3" in _rule(".verdict-headline")
