"""The narrowing-range card: flag off until a look passes, headless check non-blocking, tests registered."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINT = (ROOT / ".github" / "workflows" / "lint.yml").read_text(encoding="utf-8")
FLAGS = (ROOT / "flags.js").read_text(encoding="utf-8")


def test_the_flag_is_declared_once() -> None:
    # When it may be true: tests/test_adr082_effect_guard.py (only with a committed look that passed).
    assert len(re.findall(r"^\s*narrowing_range:\s*(?:true|false),", FLAGS, re.MULTILINE)) == 1


def test_the_headless_check_is_non_blocking_until_five_clean_real_runs() -> None:
    # GG 2026-10-30: a new check starts non-blocking; flipping it is a visible, deliberate change.
    step = LINT.split("Run the narrowing-range card headless test")[1].split("      - name:")[0]
    assert "continue-on-error: true" in step
    assert "node tests/test_narrowing_range_headless.js" in step


def test_the_pure_test_runs_in_the_required_pwa_js_job() -> None:
    assert "tests/test_narrowing_range.js" in LINT.split("Run PWA pure-function tests")[1]
