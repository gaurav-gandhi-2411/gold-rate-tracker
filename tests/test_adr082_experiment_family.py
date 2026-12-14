"""ADR 082: the registration is frozen with a hash, quotes its constants, and leaves ADR 080 and 081 untouched."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
from ml import experiment_family as ef80
from ml import experiment_family_081 as ef81
from ml import experiment_family_082 as ef

ROOT = Path(__file__).resolve().parent.parent
ADR = ROOT / "docs" / "adr" / "082-forward-shadow-of-p4-and-premium-aware-bands.md"


def test_the_rule_hash_is_the_registered_one_and_appears_in_the_adr() -> None:
    assert ef.rule_hash() == ef.RULE_SHA256
    assert ef.RULE_SHA256 in ADR.read_text(encoding="utf-8")


def test_earlier_registrations_stay_frozen() -> None:
    assert ef80.rule_hash() == ef80.RULE_SHA256
    assert ef80.RULE_SHA256.startswith("6c0f70fa")
    assert ef81.rule_hash() == ef81.RULE_SHA256
    assert ef81.RULE_SHA256.startswith("6222db29")


def test_the_adr_quotes_the_registered_constants() -> None:
    text = ADR.read_text(encoding="utf-8")
    for kind, k in ef.RULE["params"]["k_r4c"].items():
        assert str(k) in text, kind
    assert (
        ef.REGISTERED_FROM.replace("Z", "") in text.replace("Z", "") or "2026-12-14T18:00" in text
    )
    assert str(ef.RULE["params"]["slot_lateness_minutes"]) in text


def test_the_constants_come_from_a_named_calibration_run() -> None:
    prov = ef.RULE["k_r4c_provenance"]
    assert "49213971194" in prov and "scripts/analysis_r4c_scale.py" in prov
    assert set(ef.RULE["params"]["k_r4c"]) == {"AM", "PM"}


def test_promotion_rules_are_the_registered_ones() -> None:
    bands = ef.RULE["promotion"]["bands"]
    assert "[0.72, 0.88]" in bands and "0.80" in bands and "1.10x" in bands
    assert "at least 15 paired forward days" in bands
    assert "20 real days" in ef.RULE["promotion"]["P4"]


@pytest.mark.parametrize(
    "path, value",
    [
        (("params", "k_r4c", "PM"), 1.0),
        (("params", "beta_window"), 60),
        (("params", "slot_lateness_minutes"), 120),
        (("registered_from",), "2026-12-01T00:00:00Z"),
        (("promotion", "bands"), "none"),
    ],
)
def test_any_change_to_a_frozen_number_changes_the_hash(
    path: tuple[str, ...], value: object
) -> None:
    rule = copy.deepcopy(ef.RULE)
    node = rule
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    assert ef.rule_hash(rule) != ef.RULE_SHA256
