"""ADR 081 stage 1: the family is frozen with a hash, it has exactly 4 confirmatory tests, ADR 080 is untouched."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
from ml import experiment_family as ef80
from ml import experiment_family_081 as ef

ROOT = Path(__file__).resolve().parent.parent
ADR = ROOT / "docs" / "adr" / "081-premium-decomposition-and-anchored-forecast-preregistration.md"


def test_the_rule_hash_is_the_registered_one_and_appears_in_the_adr() -> None:
    assert ef.rule_hash() == ef.RULE_SHA256
    assert ef.RULE_SHA256 in ADR.read_text(encoding="utf-8")


def test_adr_080_stays_frozen() -> None:
    assert (
        ef80.rule_hash()
        == ef80.RULE_SHA256
        == ("6c0f70fa212194b82706fd5bb188d6b27f8963b0b476bb422c67d81de93ffed0")
    )


def test_the_family_has_exactly_four_tests_and_the_adr_names_them() -> None:
    fam = ef.RULE["family"]
    assert fam["m"] == len(fam["tests"]) == 4
    text = ADR.read_text(encoding="utf-8")
    assert "exactly these 4 confirmatory tests" in text
    for t in fam["tests"]:
        assert t.split(":")[0] in text


def test_the_decomposition_is_exploratory_and_outside_the_family() -> None:
    assert ef.RULE["exploratory_premium_decomposition"]["status"].startswith("exploratory")
    assert ef.RULE["family"]["m"] == 4


@pytest.mark.parametrize(
    "path, value",
    [
        (("family", "m"), 3),
        (("methods", "P4"), "beta 1"),
        (("methods", "R4"), "world only"),
        (("metrics", "gates"), "none"),
        (("test", "alternative"), "different"),
        (("data", "hours_to_fix_buckets"), ["[1,14]"]),
    ],
)
def test_changing_any_registered_value_changes_the_hash(
    path: tuple[str, ...], value: object
) -> None:
    changed = copy.deepcopy(ef.RULE)
    node = changed
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    assert ef.rule_hash(changed) != ef.RULE_SHA256
