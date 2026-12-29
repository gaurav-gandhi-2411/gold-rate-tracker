"""GG's rule for a new torch version (2026-12-28), and the version it turned down."""

from __future__ import annotations

from pathlib import Path

import yaml
from scripts import compare_torch_fit as c

ROOT = Path(__file__).resolve().parent.parent


def test_identical_fits_are_accepted_and_a_gap_or_a_changed_paisa_is_not() -> None:
    old = [0.001 * k for k in range(1, 101)]
    assert c.accepted(c.compare(old, old))
    wide = c.compare(old, [old[0] * (1 + 2e-4), *old[1:]])
    assert wide["relative_gaps_at_limit_or_over"] == 1 and not c.accepted(wide)
    # a gap under the limit that still moves a stored value: 0.08 x 9e-5 / 2 of Rs 12,000 is 4 paise
    paisa = c.compare(old, [*old[:79], old[79] * (1 + 9e-5), *old[80:]])
    assert paisa["relative_gaps_at_limit_or_over"] == 0 and paisa["stored_to_0.01_differ"] == 1
    assert not c.accepted(paisa)


def test_dependabot_does_not_offer_the_version_that_failed() -> None:
    cfg = yaml.safe_load((ROOT / ".github/dependabot.yml").read_text(encoding="utf-8"))
    (pip,) = [u for u in cfg["updates"] if u["package-ecosystem"] == "pip"]
    assert {"dependency-name": "torch", "versions": ["2.16.*"]} in pip["ignore"]
    assert "torch==2.13.0" in (ROOT / "ml/requirements-inference.lock").read_text(encoding="utf-8")
