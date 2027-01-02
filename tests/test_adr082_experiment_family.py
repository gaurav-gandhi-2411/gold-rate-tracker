"""ADR 082: the registration is frozen with a hash, quotes its constants, and leaves ADR 080 and 081 untouched."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
from ml import experiment_family as ef80
from ml import experiment_family_081 as ef81
from ml import experiment_family_082 as ef
from scripts import look_adr082 as lk

ROOT = Path(__file__).resolve().parent.parent
ADR = ROOT / "docs" / "adr" / "082-forward-shadow-of-p4-and-premium-aware-bands.md"


def test_the_rule_hash_is_the_registered_one_and_appears_in_the_adr() -> None:
    assert ef.rule_hash() == ef.RULE_SHA256
    assert ef.RULE_SHA256 in ADR.read_text(encoding="utf-8")


def test_the_look_script_carries_the_registered_hashes() -> None:
    # scripts/look_adr082.py may not import the registry (effect guard), so its copies are pinned here.
    assert lk.RULE_SHA256 == ef.RULE_SHA256
    assert lk.INTERPRETATION_1_SHA256 == ef.INTERPRETATION_1_SHA256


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


# --- Interpretation 1 (GG, 2026-12-20) -----------------------------------------------------------------


def test_interpretation_1_is_frozen_by_its_own_hash_and_appears_in_the_adr() -> None:
    assert ef.interpretation_hash() == ef.INTERPRETATION_1_SHA256
    text = ADR.read_text(encoding="utf-8")
    assert ef.INTERPRETATION_1_SHA256 in text
    assert "## Interpretation 1 (2026-12-20" in text


def test_the_interpretation_leaves_the_rule_and_its_record_hash_unchanged() -> None:
    # The shadow record stores RULE_SHA256 and refuses any other on load: the interpretation must not move it.
    assert ef.RULE_SHA256.startswith("ebe26ed3")
    assert ef.rule_hash() == ef.RULE_SHA256
    assert "INTERPRETATION" not in str(ef.RULE)


def test_interpretation_1_says_what_gg_decided() -> None:
    i = ef.INTERPRETATION_1
    assert (
        i["decided"] == "2026-12-20"
        and i["decided_by"] == "GG"
        and i["made_before_any_look"] is True
    )
    assert "mean, over all paired entries" in i["coverage"]
    assert "logged non-void entries" in i["paired_entries"]
    assert "n = the number of distinct target fixes" in i["coverage"]
    assert "ALL paired entries at the same issue slots" in i["width"]
    assert "<= 1.10" in i["width"] and "ln-price units as ADR 081" in i["width"]
    assert "AM-target entries have no live band" in i["paired_entries"]
    assert "informational only" in i["width_after_close_only"]


# --- Interpretation 2 (GG "A2b", 2026-12-20) ------------------------------------------------------------


def test_interpretation_2_is_frozen_by_its_own_hash_and_appears_in_the_adr() -> None:
    assert ef.interpretation_hash(ef.INTERPRETATION_2) == ef.INTERPRETATION_2_SHA256
    text = ADR.read_text(encoding="utf-8")
    assert ef.INTERPRETATION_2_SHA256 in text
    assert "## Interpretation 2 (2026-12-20" in text
    assert lk.INTERPRETATION_2_SHA256 == ef.INTERPRETATION_2_SHA256


def test_interpretation_2_quotes_gg_and_leaves_earlier_hashes_unchanged() -> None:
    i = ef.INTERPRETATION_2
    assert i["decided_by"] == "GG" and i["made_before_any_look"] is True
    assert "Harvey-Leybourne-Newbold" in i["gg_band_significance"]
    assert "n = distinct target fixes" in i["gg_band_significance"]
    assert "Benjamini-Hochberg across the windows" in i["gg_p4"]
    assert "minimum 20 forward days per window" in i["gg_p4"]
    # the words GG wrote are in the ADR verbatim
    text = ADR.read_text(encoding="utf-8")
    assert i["gg_band_significance"] in text and i["gg_p4"] in text
    assert ef.rule_hash() == ef.RULE_SHA256
    assert ef.interpretation_hash() == ef.INTERPRETATION_1_SHA256


def test_the_look_tool_applies_interpretation_2_numbers() -> None:
    assert lk.DM_P_MAX == 0.025  # its 20 days and its second window: Interpretation 6


@pytest.mark.parametrize("key", ["gg_p4", "dm", "p4_windows", "p4_not_testable"])
def test_any_change_to_interpretation_2_changes_its_hash(key: str) -> None:
    interp = copy.deepcopy(ef.INTERPRETATION_2)
    interp[key] = "changed"
    assert ef.interpretation_hash(interp) != ef.INTERPRETATION_2_SHA256


@pytest.mark.parametrize("key", ["coverage", "width", "width_after_close_only", "decided"])
def test_any_change_to_the_interpretation_changes_its_hash(key: str) -> None:
    interp = copy.deepcopy(ef.INTERPRETATION_1)
    interp[key] = "changed"
    assert ef.interpretation_hash(interp) != ef.INTERPRETATION_1_SHA256


# --- Interpretation 5 (GG "1a 2b", 2026-12-31) ----------------------------------------------------------


def test_interpretation_5_is_frozen_by_its_own_hash_and_quotes_gg() -> None:
    i = ef.INTERPRETATION_5
    assert ef.interpretation_hash(i) == ef.INTERPRETATION_5_SHA256
    text = ADR.read_text(encoding="utf-8")
    assert ef.INTERPRETATION_5_SHA256 in text and "## Interpretation 5 (2026-12-31" in text
    assert i["decided_by"] == "GG" and i["made_before_any_look"] is True
    assert i["gg"] in text  # GG's words, verbatim
    assert "decides alone" in i["after_morning_rate"] and "is final" in i["after_morning_rate"]
    assert "never a reason to promote" in i["adr_087"]
    assert "cannot be promoted" in i["after_afternoon_rate"]


def test_interpretation_5_leaves_every_earlier_hash_unchanged() -> None:
    assert ef.rule_hash() == ef.RULE_SHA256
    assert ef.interpretation_hash() == ef.INTERPRETATION_1_SHA256
    assert ef.interpretation_hash(ef.INTERPRETATION_2) == ef.INTERPRETATION_2_SHA256


@pytest.mark.parametrize("key", ["gg", "after_morning_rate", "adr_087", "after_afternoon_rate"])
def test_any_change_to_interpretation_5_changes_its_hash(key: str) -> None:
    interp = copy.deepcopy(ef.INTERPRETATION_5)
    interp[key] = "changed"
    assert ef.interpretation_hash(interp) != ef.INTERPRETATION_5_SHA256


# --- Interpretation 6 (GG, 2027-01-01 and 2027-01-02) -----------------------------------------------------


def test_interpretation_6_is_frozen_by_its_own_hash_and_quotes_gg() -> None:
    i = ef.INTERPRETATION_6
    assert ef.interpretation_hash(i) == ef.INTERPRETATION_6_SHA256 == lk.INTERPRETATION_6_SHA256
    text = ADR.read_text(encoding="utf-8")
    assert ef.INTERPRETATION_6_SHA256 in text and "## Interpretation 6 (2027-01-02" in text
    assert i["decided_by"] == "GG" and i["made_before_any_look"] is True
    assert i["gg_2027_01_01"] in text and i["gg_2027_01_02"] in text  # GG's words
    for earlier in (2, 5):
        interp = getattr(ef, f"INTERPRETATION_{earlier}")
        assert ef.interpretation_hash(interp) == getattr(ef, f"INTERPRETATION_{earlier}_SHA256")


def test_the_looks_and_boundaries_are_interpretation_6s_everywhere() -> None:
    from ml import shadow_082
    from scripts import adr082_look_run as run

    i = ef.INTERPRETATION_6
    assert tuple(i["looks"]) == lk.P4_LOOKS == shadow_082.P4_LOOKS == run.P4_LOOKS
    assert {int(n): p for n, p in i["boundaries"].items()} == lk.P4_BOUNDS
    assert lk.P4_WINDOWS == ("after_us_close",) == tuple(run.WINDOW_WORDS)
    assert lk.BAND_DAYS_NEEDED == shadow_082.BAND_DAYS_NEEDED == 15


@pytest.mark.parametrize("key", list(ef.INTERPRETATION_6))
def test_any_change_to_interpretation_6_changes_its_hash(key: str) -> None:
    interp = {**ef.INTERPRETATION_6, key: "changed"}
    assert ef.interpretation_hash(interp) != ef.INTERPRETATION_6_SHA256


def test_the_committed_simulation_allowed_this_rule_and_the_adr_gives_its_numbers() -> None:
    import json

    path = ROOT / "reports/adr082_p4_power/run_53260812759.json"
    one = json.loads(path.read_text(encoding="utf-8"))["single_window"]
    assert {int(n): p for n, p in one["boundaries"].items()} == lk.P4_BOUNDS
    false = one["false_passes_by_look"]
    assert one["adopt"] is True and len(false) == 8
    assert all(f["150"] <= 0.05 for f in false.values())  # no tolerance
    text = ADR.read_text(encoding="utf-8")
    for f in false.values():
        assert f"| {100 * f['60']:.2f}% | {100 * f['100']:.2f}% | {100 * f['150']:.2f}% |" in text
    full, half = one["power_by_look"], one["power_by_look_half_the_effect"]
    for n in map(str, lk.P4_LOOKS):
        power = f"| {100 * full['blocks of 4'][n]:.1f}% | {100 * half['blocks of 4'][n]:.1f}% |"
        assert power in text, n
