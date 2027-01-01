"""ADR 080 stage 1: the experiment family is frozen with a hash, BH is correct, the module is inert."""

from __future__ import annotations

import copy
import subprocess
from pathlib import Path

import pytest
from ml import experiment_family as ef

ROOT = Path(__file__).resolve().parent.parent
ADR = ROOT / "docs" / "adr" / "080-model-experiment-family-preregistration.md"


def test_the_rule_hash_is_the_registered_one_and_appears_in_the_adr() -> None:
    assert ef.rule_hash() == ef.RULE_SHA256
    assert ef.RULE_SHA256 in ADR.read_text(encoding="utf-8")


def test_superseded_hashes_are_logged_in_the_adr_and_differ_from_the_current_one() -> None:
    text = ADR.read_text(encoding="utf-8")
    assert len(ef.SUPERSEDED_SHA256) == 3
    for h in ef.SUPERSEDED_SHA256:
        assert h in text
        assert h != ef.RULE_SHA256
    assert ef.RULE["amendment"] == 3


def test_the_intraday_arm_is_registered_exploratory_and_leaves_the_family_at_eight() -> None:
    arm = ef.RULE["intraday_arm"]
    assert arm["hours_to_fix_buckets"] == ["[1,3]", "(3,6]", "(6,10]", "(10,14]"]
    assert arm["status"].startswith("exploratory")
    assert ef.RULE["family"]["m"] == 8


@pytest.mark.parametrize(
    "path, value",
    [
        (("intraday_arm", "hours_to_fix_buckets"), ["[1,14]"]),
        (("family", "m"), 7),
        (("family", "control"), "none"),
        (("range_metrics", "primary"), "coverage"),
        (("regimes", "horizons_range_backtest_business_days"), [1]),
        (("test", "alternative"), "different"),
        (("methods", "E6"), "scraped"),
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


def test_the_family_has_exactly_the_eight_listed_tests_and_the_adr_names_them() -> None:
    fam = ef.RULE["family"]
    assert fam["m"] == len(fam["tests"]) == 8
    text = ADR.read_text(encoding="utf-8")
    assert "exactly these 8 confirmatory tests" in text
    for t in fam["tests"]:
        assert t.split(":")[0] in text  # R1..R3, P1..P5 are named in the ADR
    assert "E6" in ef.RULE["methods"] and "NOT registered" in ef.RULE["methods"]["E6"]


def test_benjamini_hochberg_known_cases() -> None:
    # classic example: m = 5, q = 0.05 thresholds 0.01, 0.02, 0.03, 0.04, 0.05
    assert ef.benjamini_hochberg([0.001, 0.2, 0.012, 0.9, 0.03]) == [True, False, True, False, True]
    assert ef.benjamini_hochberg([0.04, 0.03, 0.2]) == [False, False, False]  # 0.03 > 0.05*2/3
    assert ef.benjamini_hochberg([0.5, 0.6]) == [False, False]
    assert ef.benjamini_hochberg([]) == []
    # step-up: a larger p below its own threshold rescues smaller ones above theirs
    assert ef.benjamini_hochberg([0.011, 0.012, 0.0125, 0.9], q=0.05) == [True, True, True, False]


def test_a_p_value_order_does_not_change_the_decision() -> None:
    p = [0.03, 0.001, 0.2, 0.012, 0.9, 0.04, 0.011, 0.6]
    base = ef.benjamini_hochberg(p)
    assert [ef.benjamini_hochberg(list(reversed(p)))[len(p) - 1 - i] for i in range(len(p))] == base


def test_the_module_is_inert_nothing_imports_it() -> None:
    out = subprocess.run(
        # an import or a `-m` run; a docstring that names the module (the backtest scripts cite the
        # frozen rule they implement, without importing it) is not a use
        [
            "git",
            "grep",
            "-l",
            "-E",
            r"^\s*(from|import)\s+.*experiment_family|-m\s+ml\.experiment_family|require\(.*experiment_family",
            "--",
            "*.py",
            "*.js",
            "*.yml",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.split()
    # the report renderer reads the frozen hash and the BH procedure; it is an offline docs tool, not
    # the live path (nothing under app/ml serving code imports it)
    allowed = {
        "ml/experiment_family.py",
        "tests/test_adr080_experiment_family.py",
        "scripts/render_model_experiments.py",
        "tests/test_adr081_experiment_family.py",  # ADR 081 pins ADR 080's hash and imports ADR 080's module
        # the next ADR's forward writer imports its OWN frozen module, which the loose pattern above
        # also matches; that writer is the only non-test importer and has its own effect guard
        "ml/shadow_082.py",
        "tests/test_adr082_experiment_family.py",
        # ADR 085's writer likewise imports its own frozen module (effect guard: tests/test_adr085_effect_guard.py)
        "ml/shadow_085.py",
        # ADR 088's writer, its addendum, their scorers and their test (effect guard: tests/test_adr088_effect_guard.py)
        "ml/shadow_088.py",
        "scripts/analysis_silver_088.py",
        "ml/experiment_family_088b.py",
        "scripts/analysis_silver_088b.py",
        "tests/test_shadow_088.py",
        "tests/test_adr085_experiment_family.py",
        # ADR 086's writer likewise imports its own frozen module (effect guard: tests/test_adr086_effect_guard.py)
        "ml/shadow_086.py",
        "tests/test_adr086_experiment_family.py",
        # ADR 087 has no writer; only its own frozen-rule test imports its module
        "tests/test_adr087_experiment_family.py",
        # ADR 089's offline research script and its test; nothing live imports either
        "scripts/analysis_research_089.py",
        "tests/test_research_089.py",
        # ADR 090's writer and its tests (effect guard: tests/test_adr090_effect_guard.py)
        "ml/shadow_090.py",
        "tests/test_shadow_090.py",
        "tests/test_adr090_experiment_family.py",
    }
    assert set(out) <= allowed, out
