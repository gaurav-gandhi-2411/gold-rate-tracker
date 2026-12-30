"""ml/silver_shop.py: one jeweller's listed silver rate, off by default. Invented rates; no request is made."""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from ml import silver_shop as s
from ml.sources.base import SourceNetworkError, SourceStructureError

NOW = datetime(2026, 12, 18, 6, 0, tzinfo=UTC)  # 11:30 IST, a Friday
TODAY = date(2026, 12, 18)


def item(day: str = "2026-12-18", at: str = "10:11:18", rate: Any = "110.00", **kw: Any) -> dict:
    return {"entry_date": day, "entry_time": at, "purity": "999", "unit": "G", "rate": rate} | kw


def payload(*items: dict) -> dict:
    return {"data": {"getMetalRate": {"items": list(items)}}}


@pytest.fixture
def files(tmp_path: Path) -> dict[str, Path]:
    ibja = tmp_path / "silver_rate.json"
    ibja.write_text(json.dumps({"date": "2026-12-17", "per_kg": 100_000}), encoding="utf-8")
    return {"store": tmp_path / "h.json", "public": tmp_path / "p.json", "ibja_file": ibja}


def answer(monkeypatch: pytest.MonkeyPatch, *items: dict) -> list[int]:
    calls: list[int] = []

    def fetch() -> dict:
        calls.append(1)
        return s.parse(payload(*items))

    monkeypatch.setattr(s, "fetch", fetch)
    return calls


def test_only_the_newest_999_rate_per_gram_is_read() -> None:
    got = s.parse(
        payload(
            item("2026-12-17", rate="105.00"),
            item(rate="110.00"),
            item(rate="90.00", purity="925"),
            item("2026-12-19", rate="99.60", purity="99.9", unit="Grms"),
            item("2026-12-19", rate="110000", unit="KG"),
        )
    )
    assert got == {"date": "2026-12-18", "time": "10:11", "per_g": 110.0}


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"data": {"getMetalRate": None}},
        payload(),
        payload(item(purity="925")),
        payload(item(unit="KG")),
        payload(item(rate="")),
        payload(item(rate="0")),
        payload(item(rate="nan")),
        payload(item(at="soon")),
        payload({"purity": "999"}),
    ],
)
def test_an_unexpected_answer_is_refused(bad: dict) -> None:
    with pytest.raises(SourceStructureError):
        s.parse(bad)


def test_a_rate_is_stored_once_and_not_asked_for_again_that_day(monkeypatch, files) -> None:
    calls = answer(monkeypatch, item())
    assert s.update(NOW, show=False, **files).startswith("a new rate stored; 1 day")
    assert "no request made" in s.update(NOW, show=False, **files)
    assert len(calls) == 1
    row = s.load(files["store"])[0]
    assert row["per_g"] == 110.0 and row["ibja_per_g"] == 100.0 and row["ibja_date"] == "2026-12-17"


def test_nothing_is_asked_before_the_rate_is_set(monkeypatch, files) -> None:
    calls = answer(monkeypatch, item())
    s.update(datetime(2026, 12, 18, 3, 0, tzinfo=UTC), show=True, **files)  # 08:30 IST
    assert not calls and not files["store"].exists()


def test_flag_off_leaves_no_public_file_and_flag_on_writes_only_the_latest(
    monkeypatch, files
) -> None:
    answer(monkeypatch, item())
    s.update(NOW, show=True, **files)
    said = json.loads(files["public"].read_text(encoding="utf-8"))
    assert said == {
        "schema": 1,
        "source": s.SOURCE,
        "purity": "999",
        "date": "2026-12-18",
        "time": "10:11",
        "per_g": 110.0,
    }
    s.update(NOW, show=False, **files)
    assert not files["public"].exists()


def test_a_wrong_or_old_rate_is_not_stored(monkeypatch, files) -> None:
    for bad, why in (
        (item(rate="55"), "too far"),
        (item(rate="160"), "too far"),
        (item("2026-12-01"), "17 days old"),
        (item("2026-12-25"), "future"),
    ):
        answer(monkeypatch, bad)
        assert why in s.update(NOW, show=True, **files)
        assert not files["store"].exists() and not files["public"].exists()


def test_a_big_step_needs_ibja_to_have_moved_too() -> None:
    before = [{"date": "2026-12-17", "per_g": 110.0, "ibja_per_g": 100.0}]
    row = {"date": "2026-12-18", "time": "10:11", "per_g": 135.0}
    assert s.problems(row, TODAY, ("2026-12-18", 100.0), before)
    assert not s.problems(row, TODAY, ("2026-12-18", 122.0), before)
    assert s.problems(row, TODAY, None, before) == ["no IBJA rate to compare with"]


def test_an_old_stored_rate_leaves_the_page(monkeypatch, files) -> None:
    answer(monkeypatch, item())
    s.update(NOW, show=True, **files)

    def down() -> dict:
        raise SourceNetworkError("malabar: HTTP 503")

    monkeypatch.setattr(s, "fetch", down)
    rows = s.load(files["store"])
    s.publish(rows, date(2026, 12, 22), files["public"], True)
    assert files["public"].exists()
    s.publish(rows, date(2026, 12, 23), files["public"], True)
    assert not files["public"].exists()


def test_the_probe_prints_no_rate(monkeypatch, files, capsys) -> None:
    answer(monkeypatch, item(rate="117.31"))
    got = s.probe(NOW, files["ibja_file"])
    assert got["ok"] and got["listed"] == "2026-12-18 10:11 IST"
    assert "117" not in json.dumps(got)


def test_a_takedown_stops_the_read_and_clears_the_page(monkeypatch, files) -> None:
    calls = answer(monkeypatch, item())
    files["public"].write_text("{}", encoding="utf-8")
    monkeypatch.setattr(s, "is_enabled", lambda name: False)
    monkeypatch.setattr(s, "PUBLIC", files["public"])
    assert s.main([]) == 0
    assert not calls and not files["public"].exists()


def test_the_flag_is_read_from_the_file_the_page_reads(tmp_path: Path) -> None:
    f = tmp_path / "flags.js"
    for text, want in (
        ("  silver_shop_price: true,\n", True),
        ("  silver_shop_price: false,\n", False),
        ("  // silver_shop_price: true,\n", False),
        ("", False),
    ):
        f.write_text(text, encoding="utf-8")
        assert s.flag_on(f) is want
    assert s.flag_on(tmp_path / "none.js") is False


def test_the_fusion_run_reads_it_without_ever_being_stopped_by_it() -> None:
    text = (s.ROOT / ".github/workflows/shadow-fusion.yml").read_text(encoding="utf-8")
    steps = [x for x in re.split(r"\n      - name: ", text) if "silver" in x.split("\n")[0].lower()]
    assert len(steps) == 2 and all("continue-on-error: true" in x for x in steps)
    assert "run: python -m ml.silver_shop\n" in steps[0]
    assert "encrypt data/silver_shop_history.json" in steps[1]
    # read before the general re-encryption and the commit; the history is committed encrypted only
    assert (
        text.index(steps[0]) < text.index("Re-encrypt raw fusion files") < text.index("git commit")
    )
    assert "git add data/silver_shop_history.json" not in text
    assert "\n          git add data/silver_shop.json || true\n" in text


def test_no_rate_is_public_while_the_flag_is_off() -> None:
    assert s.flag_on() or not (s.ROOT / "data/silver_shop.json").exists()


def run_main(monkeypatch, files, flags_text: str) -> tuple[int, list]:
    calls = answer(monkeypatch, item(rate="117.31"))
    flags = files["store"].with_name("flags.js")
    flags.write_text(flags_text, encoding="utf-8")
    monkeypatch.setattr(s, "is_enabled", lambda name: True)
    monkeypatch.setattr(s, "STORE", files["store"])
    monkeypatch.setattr(s, "STORE_ENC", files["store"].with_name("store.enc"))
    monkeypatch.setattr(s, "PUBLIC", files["public"])
    monkeypatch.setattr(s, "IBJA_RATE", files["ibja_file"])
    monkeypatch.setattr(s, "flag_on", lambda real=s.flag_on: real(flags))

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz)

    monkeypatch.setattr(s, "datetime", Clock)
    return s.main([]), calls


@pytest.mark.parametrize("on", [False, True])
def test_the_real_run_publishes_only_while_the_flag_is_on(monkeypatch, files, caplog, on) -> None:
    caplog.set_level("DEBUG")
    code, calls = run_main(monkeypatch, files, f"  silver_shop_price: {str(on).lower()},\n")
    assert code == 0 and len(calls) == 1
    assert len(s.load(files["store"])) == 1
    assert files["public"].exists() is on
    assert "a new rate stored" in caplog.text and "117" not in caplog.text  # a public log


def test_a_store_that_was_not_decrypted_is_never_replaced(monkeypatch, files) -> None:
    files["store"].with_name("store.enc").write_bytes(b"x")
    code, calls = run_main(monkeypatch, files, "  silver_shop_price: true,\n")
    assert code == 1 and not calls
    assert not files["store"].exists() and not files["public"].exists()


def test_the_daily_line_counts_days_and_never_shows_a_rate() -> None:
    assert s.tally([], TODAY) == "0 day(s) stored"
    rows = [
        {"date": f"2026-12-{d}", "per_g": g, "ibja_per_g": 100.0}
        for d, g in ((14, 110.0), (15, 113.0))
    ]
    assert s.tally(rows, TODAY) == "2 day(s) stored of 5 since 2026-12-14"
    rows.append({"date": "2026-12-17", "per_g": 112.0, "ibja_per_g": 100.0})
    said = s.tally(rows, TODAY)
    assert said == "3 day(s) stored of 5 since 2026-12-14; median gap to IBJA's rate +12%"
