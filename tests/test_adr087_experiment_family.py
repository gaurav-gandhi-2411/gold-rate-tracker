"""ADR 087: the registration is frozen with a hash, matches its ADR, and stays clear of ADR 082's record."""

from __future__ import annotations

import copy
import re
from pathlib import Path

import pytest
from ml import experiment_family_087 as ef
from ml import promotion

ROOT = Path(__file__).resolve().parent.parent
ADR = ROOT / "docs" / "adr" / "087-p4-against-the-live-hourly-model-in-the-morning-window.md"
MODULE = ROOT / "ml" / "experiment_family_087.py"
# ADR 082's effect guard: only its allow-list may name its record, writer or rule module.
# Built from fragments so this file does not itself name them.
ADR082_NAMES = re.compile("adr082" + "_shadow|shadow" + "_082|experiment_family" + "_082")


def test_the_rule_hash_is_the_registered_one_and_is_the_adrs_last_hash() -> None:
    assert ef.rule_hash() == ef.RULE_SHA256
    text = ADR.read_text(encoding="utf-8")
    assert f"`{ef.RULE_SHA256}`" in text


def test_rule_v7_is_the_rule_it_names_and_is_unchanged() -> None:
    assert promotion.RULE["version"] == 7
    assert promotion.rule_sha256() == promotion.RULE_SHA256
    assert promotion.RULE_SHA256.startswith("e4efabec")
    assert (
        promotion.RULE["min_gain"] == 0.05
        and "0.95 x loss_champion" in ef.RULE["promotion"]["rule"]
    )
    assert promotion.RULE["alpha"] == 0.05 and promotion.RULE["family_size"] == 3
    assert "0.05 / 3" in ef.RULE["promotion"]["per_challenger_alpha"]
    assert (
        promotion.RULE["variance_inflation"] == 1.5
        and "x 1.5" in ef.RULE["promotion"]["per_challenger_alpha"]
    )
    assert (
        promotion.RULE["hac_lags"] == 4 and "4 lags" in ef.RULE["promotion"]["per_challenger_alpha"]
    )
    assert ef.RULE["promotion"]["min_days"] == promotion.RULE["min_forward_days"] == 20


def test_the_adr_quotes_the_registered_terms() -> None:
    text = ADR.read_text(encoding="utf-8")
    assert "2026-12-21" in text and ef.REGISTERED_FROM.startswith("2026-12-21")
    for slot in ("06:30", "08:30", "10:30"):
        assert slot in text and slot in ef.RULE["sample"]["entries"]
    assert "exp(0.5" in text and "exp(0.5" in ef.RULE["champion"]
    assert "after_morning_rate" in text and ef.RULE["window"].startswith("after_morning_rate")


def test_neither_the_module_nor_the_adr_names_adr_082s_record() -> None:
    for path in (MODULE, ADR):
        assert not ADR082_NAMES.search(path.read_text(encoding="utf-8")), path


@pytest.mark.parametrize(
    "path",
    [
        ("registered_from",),
        ("window",),
        ("champion",),
        ("sample", "counts_from"),
        ("sample", "entries"),
        ("promotion", "min_days"),
        ("promotion", "rule"),
    ],
)
def test_any_change_to_a_registered_term_changes_the_hash(path: tuple[str, ...]) -> None:
    rule = copy.deepcopy(ef.RULE)
    node = rule
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = f"{node[path[-1]]}x"
    assert ef.rule_hash(rule) != ef.RULE_SHA256


def test_the_adr_says_it_can_no_longer_promote() -> None:
    """GG, 2026-12-31: ADR 082's own P4 look decides this window alone; this test is for information."""
    text = " ".join(ADR.read_text(encoding="utf-8").split())
    assert "For information only since 2026-12-31" in text and "cannot promote P4" in text
    # it had no look tool on that day; one that could switch P4 on must not appear
    for path in sorted((ROOT / "scripts").glob("*.py")):
        assert "experiment_family_087" not in path.read_text(encoding="utf-8"), path.name
