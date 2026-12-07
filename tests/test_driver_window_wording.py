"""The rupee and gold lines say "over the last 30 days" because ml/drivers.py computes a rolling 30-day change."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
I18N = (ROOT / "i18n.js").read_text(encoding="utf-8")
# every string rendered from the 30-day driver_state, including the all-flat and unavailable branches
KEYS = (
    "driverRupeeWeakened",
    "driverRupeeStrengthened",
    "driverGoldUp",
    "driverGoldDown",
    "driverAllFlat",
    "driverStateUnavailable",
)


def _lines(key: str) -> list[str]:
    return [ln for ln in I18N.splitlines() if re.match(rf"\s*{key}:", ln)]


def test_the_computation_is_a_rolling_30_day_window_not_month_to_date() -> None:
    src = (ROOT / "ml" / "drivers.py").read_text(encoding="utf-8")
    assert "merged.index >= now - pd.Timedelta(days=30)" in src
    assert "month" not in src.split("Driver state: 30d raw % changes")[1][:600].lower().replace(
        "supporting display copy", ""
    )


def test_every_language_says_last_30_days_never_this_month() -> None:
    for key in KEYS:
        found = _lines(key)
        assert len(found) == 2, (key, found)  # English and Hindi
        en, hi = found
        assert "last 30 days" in en and "this month" not in en, en
        assert "पिछले 30 दिनों" in hi and "इस महीने" not in hi, hi


def test_the_gold_line_says_it_is_in_dollars() -> None:
    en, hi = _lines("driverGoldUp")
    assert "(in dollars)" in en
    assert "डॉलर" in hi
