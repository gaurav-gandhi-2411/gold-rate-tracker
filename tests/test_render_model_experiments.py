"""The ADR 080 report renderer: BH decisions, gates and plain-words figures follow the report numbers."""

from __future__ import annotations

from typing import Any

from scripts import render_model_experiments as rme

H = (1, 2, 3, 5)


def _cell(cov: float, w: float, wk: float, n: int = 100) -> dict[str, Any]:
    return {
        "n": n,
        "coverage": cov,
        "wilson": [cov - 0.02, cov + 0.02],
        "mean_width_pct": w,
        "winkler": wk,
    }


def _tables(cov: float, w: float, wk: float) -> dict[str, Any]:
    t = {"pooled_all": _cell(cov, w, wk)}
    for h in H:
        for reg in ("all", "calm", "volatile"):
            t[f"h{h}_{reg}"] = _cell(cov, w, wk)
    return t


def _range(e3_p: float, e3_gates_ok: bool = True) -> dict[str, Any]:
    g = {
        "coverage_in_0.72_0.88": True,
        "wilson_contains_0.80": e3_gates_ok,
        "width_le_1.10x_current": True,
    }

    def test(p: float, gates: dict[str, bool]) -> dict[str, Any]:
        return {
            "n": 500,
            "stat": 1.0,
            "p": p,
            "mean_diff": 0.001,
            "gates": gates,
            "all_gates": all(gates.values()),
        }

    return {
        "common_origins": 500,
        "data": {
            "gvz_first_date": "2008-06-03",
            "first_date": "2003-12-01",
            "last_date": "2026-12-06",
        },
        "provenance": {"run_id": "1", "sha": "abcdef012345"},
        "tables": {
            "current": _tables(0.79, 4.4, 0.0642),
            "B1": _tables(0.80, 4.5, 0.0644),
            "E3": _tables(0.80, 4.4, 0.0629),
            "E5": _tables(0.79, 4.1, 0.0612),
        },
        "tests_vs_current": {
            "B1": test(0.87, g),
            "E3": test(e3_p, g),
            "E5": test(1e-8, {**g, "wilson_contains_0.80": e3_gates_ok}),
        },
    }


def _intra() -> dict[str, Any]:
    t = {b: _cell(0.79, 1.0, 0.01) for b in rme.BUCKETS}
    t["all"] = _cell(0.79, 1.0, 0.01)
    return {
        "origins_scored": 10,
        "origins_total": 12,
        "first_issue_utc": "2024-08-14T06:30:00+00:00",
        "last_issue_utc": "2026-12-04T10:30:00+00:00",
        "data": {
            "first_bar_utc": "2024-07-16 04:00:00+00:00",
            "last_bar_utc": "2026-12-07 01:00:00+00:00",
        },
        "provenance": {"run_id": "2", "sha": "abcdef012345"},
        "tables": {m: t for m in ("current", "B1", "E3", "E5")},
    }


def _point(p: float = 0.9) -> dict[str, Any]:
    mk = lambda n: {"n": n, "stat": -1.0, "p": p, "mean_diff": -5.0}  # noqa: E731
    return {
        "provenance": {"run_id": "3", "sha": "abcdef012345"},
        "data": {"bars_first": "2024-07-16"},
        "interpretation": {"E2": "x"},
        "daily": {
            "n": 147,
            "first_d0": "2025-07-17",
            "last_d0": "2026-09-23",
            "mae_rs_per_g": {"hold": 113.0, "P3": 104.0, "E1": 163.0, "E4": 156.0},
            "direction_accuracy": {"P3": 0.6, "E1": 0.6, "E4": 0.6},
            "e4_mean_features_kept": 1.2,
            "tests": {"P1_E1_vs_P3": mk(147), "P2_E1_vs_hold": mk(147), "P5_E4_vs_E1": mk(147)},
        },
        "hourly": {
            "n_origins": 10,
            "n_target_fixes": 5,
            "by_hours_to_fix": {
                b: {"n": 5, "mae_E2": 1.0, "mae_hold": 1.0, "direction_accuracy_E2": 0.6}
                for b in rme.BUCKETS
            },
            "tests": {"P3_E2_vs_P3": mk(113), "P4_E2_vs_hold": mk(456)},
        },
    }


def test_bh_and_gates_decide_who_enters_shadow() -> None:
    rows = {r["id"]: r for r in rme.family_rows(_range(1e-11), _point())}
    assert len(rows) == 8
    assert rows["R1"]["rejected"] and rows["R1"]["shadow"]
    assert rows["R2"]["rejected"] and rows["R2"]["shadow"]  # gates all True in this fixture
    assert not rows["R3"]["rejected"] and not rows["P1"]["rejected"]


def test_a_failed_gate_blocks_shadow_even_when_bh_rejects() -> None:
    rows = {r["id"]: r for r in rme.family_rows(_range(1e-11, e3_gates_ok=False), _point())}
    assert rows["R1"]["rejected"] and not rows["R1"]["shadow"]
    assert rows["R1"]["gates_ok"] is False


def test_a_missing_hourly_test_counts_as_p_one() -> None:
    pt = _point()
    pt["hourly"]["tests"] = {}
    rows = {r["id"]: r for r in rme.family_rows(_range(1e-11), pt)}
    assert rows["P3"]["p"] == 1.0 and not rows["P3"]["rejected"]


def test_render_contains_provenance_hash_and_figures() -> None:
    md = rme.render(_range(1e-11), _intra(), _point())
    assert rme.RULE_SHA256 in md
    for run in ("| 1 |", "| 2 |", "| 3 |"):
        assert run in md
    assert "Entering forward shadow under the registered rule: R1" in md
    assert "none of the five point tests rejects" in md
    assert "worse than holding the last fix" in md
