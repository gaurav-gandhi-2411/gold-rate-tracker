"""scripts/preview_narrowing_card.py: the scratch copy gets a fresh block; the repo is never touched."""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import preview_narrowing_card as pv  # path set just above

NOW = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)


def _age(block: dict, now: datetime) -> timedelta:
    return now - pv._parse(block["issued_at"])


def test_data_block_is_five_minutes_old_and_keeps_the_fixture_shape() -> None:
    block = pv.build_block(NOW, "data")
    assert _age(block, NOW) == timedelta(minutes=5)
    assert block["slots"][-1]["issue_at"] == block["issued_at"], "the last slot is the current one"
    hours = [s["hours_to_fix"] for s in block["slots"]]
    fix = pv._parse(block["target_fix_at"])
    for slot in block["slots"]:
        assert (
            abs((fix - pv._parse(slot["issue_at"])).total_seconds() / 3600 - slot["hours_to_fix"])
            < 1e-9
        )
    assert hours == sorted(hours, reverse=True)


def test_stale_block_is_older_than_three_hours_and_empty_has_a_next_time() -> None:
    assert _age(pv.build_block(NOW, "stale"), NOW) > timedelta(hours=3)
    empty = pv.build_block(NOW, "empty")
    assert empty["slots"] == []
    assert pv._parse(empty["next_issue_at"]) > NOW


def test_unknown_state_is_refused() -> None:
    with pytest.raises(ValueError):
        pv.build_block(NOW, "loading")


def test_preview_copy_gets_the_block_and_the_source_forecast_is_unchanged(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "data").mkdir(parents=True)
    (repo / "tests" / "fixtures").mkdir(parents=True)
    (repo / "index.html").write_text("<html></html>", encoding="utf-8")
    (repo / "data" / "forecast.json").write_text('{"headline": {}}', encoding="utf-8")
    (repo / "tests" / "fixtures" / "forecast_narrowing.json").write_text(
        pv.FIXTURE.read_text(encoding="utf-8"), encoding="utf-8"
    )
    out = pv.make_preview(tmp_path / "site", "data", repo=repo, now=NOW)
    copied = json.loads((out / "data" / "forecast.json").read_text(encoding="utf-8"))
    assert copied["headline"] == {} and len(copied["narrowing"]["slots"]) == 3
    assert (out / "index.html").is_file()
    assert json.loads((repo / "data" / "forecast.json").read_text(encoding="utf-8")) == {
        "headline": {}
    }


def test_out_inside_the_repo_or_non_empty_is_refused(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "data").mkdir(parents=True)
    with pytest.raises(ValueError):
        pv.make_preview(repo / "site", repo=repo, now=NOW)
    busy = tmp_path / "busy"
    busy.mkdir()
    (busy / "x").write_text("x", encoding="utf-8")
    with pytest.raises(ValueError):
        pv.make_preview(busy, repo=repo, now=NOW)
