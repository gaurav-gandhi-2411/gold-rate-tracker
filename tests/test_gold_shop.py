"""ml/gold_shop.py: another jeweller's listed 22K rate for the page, off by default. Invented rates."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest
from ml import gold_shop as g

NOW = datetime(2026, 9, 25, 5, 10, tzinfo=UTC)


def _store(tmp_path: Path, rows: list[tuple[str, str | None, str, float]]) -> Path:
    path = tmp_path / "snap.parquet"
    pd.DataFrame(
        [
            {
                "capture_utc": at,
                "as_of_date": at[:10],
                "schema_version": 1,
                "source": source,
                "city": city,
                "rate_22k": rate,
                "observed_at": at,
                "attribution": "x",
            }
            for source, city, at, rate in rows
        ]
    ).to_parquet(path)
    return path


def test_the_newest_named_national_rate_is_used(tmp_path: Path) -> None:
    store = _store(
        tmp_path,
        [
            ("malabar", None, "2026-09-25T04:41:00+00:00", 10030.0),
            ("malabar", None, "2026-09-24T04:41:00+00:00", 9990.0),
            ("grt", None, "2026-09-25T04:59:00+00:00", 10010.0),
            # no time of its own: stamped with the moment of the read
            ("malabar", None, "2026-09-25T05:00:00.123456+00:00", 10099.0),
        ],
    )
    assert g.newest(store) == (datetime(2026, 9, 25, 4, 41, tzinfo=UTC), 10030.0)
    assert g.newest(_store(tmp_path, [("grt", None, "2026-09-25T04:59:00+00:00", 1.0)])) is None


def test_a_good_rate_is_published_with_its_own_time() -> None:
    row, said = g.public_row(NOW, (NOW - timedelta(minutes=30), 10030.0), 10050.0)
    assert said == "published"
    assert row == {
        "schema": 1,
        "source": g.SOURCE,
        "karat": "22k",
        "listed_at": "2026-09-25T04:40:00Z",
        "per_g": 10030.0,
    }


@pytest.mark.parametrize(
    ("row", "figure"),
    [
        (None, 10050.0),
        ((NOW - timedelta(hours=36, minutes=1), 10030.0), 10050.0),
        ((NOW + timedelta(minutes=1), 10030.0), 10050.0),
        ((NOW - timedelta(hours=1), 10030.0), None),
        ((NOW - timedelta(hours=1), 10050 * 1.13), 10050.0),
        ((NOW - timedelta(hours=1), float("nan")), 10050.0),
    ],
)
def test_a_doubtful_rate_is_not_published(
    row: tuple[datetime, float] | None, figure: float | None
) -> None:
    got, said = g.public_row(NOW, row, figure)
    assert got is None
    assert not any(c.isdigit() for c in said)  # the log is public


def test_off_or_taken_down_removes_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recent = (NOW - timedelta(hours=1)).isoformat()
    store = _store(tmp_path, [("malabar", None, recent, 10030.0)])
    forecast = tmp_path / "forecast.json"
    forecast.write_text(json.dumps({"current_22k": 10050}), encoding="utf-8")
    public = tmp_path / "gold_shop.json"
    for enabled, flag, there in ((True, True, True), (True, False, False), (False, True, False)):
        monkeypatch.setattr(g, "is_enabled", lambda _name, e=enabled: e)
        monkeypatch.setattr(g, "flag_on", lambda f=flag: f)
        public.write_text("old", encoding="utf-8")
        assert g.main(public, store, forecast, NOW) == 0
        assert public.exists() is there
    monkeypatch.setattr(g, "is_enabled", lambda _name: True)
    monkeypatch.setattr(g, "flag_on", lambda: True)
    g.main(public, store, forecast, NOW)
    assert json.loads(public.read_text(encoding="utf-8"))["per_g"] == 10030.0
    forecast.unlink()  # nothing to check the rate against
    g.main(public, store, forecast, NOW)
    assert not public.exists()


def test_the_flag_is_off_and_the_job_cannot_stop_the_data() -> None:
    assert g.flag_on() is False
    text = (g.ROOT / ".github/workflows/shadow-fusion.yml").read_text(encoding="utf-8")
    step = text.split("        id: gold_shop\n", 1)[1].split("\n\n", 1)[0]
    assert "continue-on-error: true" in step
    assert "run: python -m ml.gold_shop" in step
    assert text.index("run: python -m ml.shadow_fusion") < text.index("run: python -m ml.gold_shop")
    assert not (g.ROOT / "data" / "gold_shop.json").exists()


@pytest.mark.parametrize(
    ("line", "on"),
    [
        ("  gold_shop_fallback: true,\n", True),
        ("  gold_shop_fallback: false,\n", False),
        ("  // gold_shop_fallback: true,\n", False),
        ("  gold_shop_fallback: true,\n  gold_shop_fallback: true,\n", False),
        ("", False),
    ],
)
def test_the_flag_is_read_as_the_page_reads_it(tmp_path: Path, line: str, on: bool) -> None:
    (tmp_path / "flags.js").write_text(line, encoding="utf-8")
    assert g.flag_on(tmp_path / "flags.js") is on


def test_no_forecast_reads_it() -> None:
    users = [
        p.relative_to(g.ROOT).as_posix()
        for folder in ("ml", "scripts")
        for p in (g.ROOT / folder).rglob("*.py")
        if "gold_shop" in p.read_text(encoding="utf-8")
    ]
    assert users == ["ml/gold_shop.py"]
