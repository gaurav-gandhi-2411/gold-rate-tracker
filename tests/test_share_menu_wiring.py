"""The share-menu headless check is wired non-blocking (GG 2026-10-30: new checks start that way)."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINT = (ROOT / ".github" / "workflows" / "lint.yml").read_text(encoding="utf-8")


def test_the_headless_check_is_blocking() -> None:
    step = LINT.split("Run the share-menu headless test")[1].split("      - name:")[0]
    assert "continue-on-error" not in step  # since 2027-01: tests/test_blocking_browser_tests.py
    assert "node tests/test_share_menu_headless.js" in step


def test_the_headless_check_covers_both_languages_three_widths_and_the_privacy_signals() -> None:
    src = (ROOT / "tests" / "test_share_menu_headless.js").read_text(encoding="utf-8")
    assert 'for (const lang of ["en", "hi"])' in src
    assert "for (const width of [360, 390, 1280])" in src
    assert 'for (const signal of ["dnt", "gpc"])' in src
