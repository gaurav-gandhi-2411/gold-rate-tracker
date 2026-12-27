"""ml/silver.py: IBJA silver 999, shown on the page and used by nothing else (brief B1).

The page snippets keep IBJA's real markup (ids, table layout, the hidden chart field) with invented rates."""

from __future__ import annotations

import html
import json
import re
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import pytest
from ml import ibja
from ml import silver as s

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)  # a Friday
DAY = date(2026, 12, 18)
HEAD = "<tr><th></th>" + "".join(
    f"<th>{c}</th>" for c in ("999", "995", "916", "750", "585", "Silver 999", "Platinum 999")
)


def page(
    today: tuple[str, str] | None = ("148,065", ""),
    am: tuple = (("17/12/2026", "148890"), ("16/12/2026", "146767")),
    pm: tuple = (("17/12/2026", "149272"), ("16/12/2026", "145902")),
    chart: tuple = (("15/12/2026", 148246), ("16/12/2026", 145902), ("17/12/2026", 149272)),
) -> str:
    def tab(name: str, rows: tuple) -> str:
        body = "".join(
            f"<tr><td>{d}</td>" + "<td>125494</td>" * 5 + f"<td>{v}</td><td>46137</td></tr>"
            for d, v in rows
        )
        return f'<div id="{name}"><table class="table-striped"><thead>{HEAD}</tr></thead><tbody>{body}</tbody></table></div>'

    cells = (
        ""
        if today is None
        else "".join(
            f'<td class="x"><span id="lblSilver999_{n}">{v}</span></td>'
            for n, v in zip(("AM", "PM"), today, strict=True)
        )
    )
    series = json.dumps({"labels": [d for d, _ in chart], "silverRate": [v for _, v in chart]})
    return (
        '<a href="#tab-am">AM</a><table id="TodayRatesTableDataYes"><tr><td>Silver 999</td>'
        + cells
        + "</tr></table>"
        + tab("tab-am", am)
        + tab("tab-pm", pm)
        + f'<input type="hidden" name="HdnSilver" id="HdnSilver" value="{html.escape(series)}" />'
    )


def test_every_place_the_page_carries_silver_is_read() -> None:
    assert s.parse_page(page(), DAY) == {
        "2026-12-18": {s.AM: 148065.0},
        "2026-12-17": {s.AM: 148890.0, s.PM: 149272.0},
        "2026-12-16": {s.AM: 146767.0, s.PM: 145902.0},
        "2026-12-15": {s.PM: 148246.0},
    }


@pytest.mark.parametrize(
    "bad", ["0", "-5", "", "---", "NaN", "inf", "148.07", "1480.65", "9999999"]
)
def test_a_cell_that_is_no_rate_is_missing_and_the_rest_is_kept(bad: str) -> None:
    """Zero, NaN, text, and another unit (per gram, per 10 g)."""
    got = s.parse_page(page(today=(bad, "148100")), DAY)
    assert got["2026-12-18"] == {s.PM: 148100.0}


def test_yesterdays_cells_left_standing_are_not_dated_today() -> None:
    got = s.parse_page(page(today=("148890", "149272")), DAY)
    assert "2026-12-18" not in got


def test_nothing_is_dated_on_a_weekend_or_in_the_future() -> None:
    assert "2026-12-19" not in s.parse_page(page(), date(2026, 12, 19))
    ahead = page(today=None, chart=(("17/12/2026", 149272), ("21/12/2026", 150000)))
    assert max(s.parse_page(ahead, DAY)) == "2026-12-17"


def test_a_broken_chart_field_does_not_lose_the_tables() -> None:
    broken = page().replace("silverRate", "renamed")
    assert "2026-12-15" not in s.parse_page(broken, DAY)
    assert s.parse_page(broken, DAY)["2026-12-17"][s.PM] == 149272.0


def test_a_jump_is_held_until_the_next_rate_confirms_it(tmp_path: Path) -> None:
    store, public = tmp_path / "s.parquet", tmp_path / "p.json"
    s.update(page(today=None), NOW, store, public)
    s.update(page(today=("180000", "")), NOW, store, public)
    assert (
        json.loads(public.read_text())["date"] == "2026-12-17"
    )  # the page keeps the last good rate
    s.update(page(today=("180000", "181000")), NOW, store, public)
    got = json.loads(public.read_text())
    assert (got["date"], got["fix"], got["per_kg"]) == ("2026-12-18", "pm", 181000)


def test_a_lone_spike_never_gets_in(tmp_path: Path) -> None:
    store, public = tmp_path / "s.parquet", tmp_path / "p.json"
    spike = page(today=None, pm=(("17/12/2026", "149272"), ("16/12/2026", "245902")), chart=())
    s.update(spike, NOW, store, public)
    df = pd.read_parquet(store).set_index("date")
    assert pd.isna(df.loc["2026-12-16", s.PM]) and df.loc["2026-12-17", s.PM] == 149272


def test_a_second_run_changes_no_byte_and_a_stored_rate_is_never_replaced(tmp_path: Path) -> None:
    store, public = tmp_path / "s.parquet", tmp_path / "p.json"
    assert s.update(page(), NOW, store, public) == 6
    before = store.read_bytes(), public.read_bytes()
    assert s.update(page(), datetime(2026, 12, 18, 15, 0, tzinfo=UTC), store, public) == 0
    assert (store.read_bytes(), public.read_bytes()) == before
    other = page(pm=(("17/12/2026", "150000"), ("16/12/2026", "145902")), chart=())
    s.update(other, NOW, store, public)
    assert pd.read_parquet(store).set_index("date").loc["2026-12-17", s.PM] == 149272


def test_the_pages_file_says_what_the_rate_is_and_rounds_the_history(tmp_path: Path) -> None:
    store, public = tmp_path / "s.parquet", tmp_path / "p.json"
    s.update(page(), NOW, store, public)
    assert json.loads(public.read_text()) == {
        "schema": 1,
        "source": "IBJA, ibjarates.com, silver 999, without GST",
        "date": "2026-12-18",
        "fix": "am",
        "per_kg": 148065,
        "change": {"per_kg": 148065 - 149272, "since": "2026-12-17"},
        "chart_step": 500,
        "chart": [["2026-12-15", 148000], ["2026-12-16", 146000], ["2026-12-17", 149500]],
    }


def test_the_committed_page_file_has_the_same_shape() -> None:
    d = json.loads((ROOT / "data/silver_rate.json").read_text(encoding="utf-8"))
    assert d["schema"] == 1 and d["fix"] in ("am", "pm")
    assert s.MIN_PER_KG <= d["per_kg"] <= s.MAX_PER_KG
    assert all(v % s.CHART_STEP == 0 for _d, v in d["chart"])


def test_a_page_without_silver_is_an_error_not_an_empty_file(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        s.update("<html></html>", NOW, tmp_path / "s.parquet", tmp_path / "p.json")
    assert list(tmp_path.iterdir()) == []


def test_without_a_decrypted_store_nothing_is_fetched_or_written(tmp_path, monkeypatch) -> None:
    enc = tmp_path / "x.enc"
    enc.write_bytes(b"x")
    monkeypatch.setattr(s, "STORE_ENC", enc)
    monkeypatch.setattr(s, "STORE", tmp_path / "s.parquet")
    monkeypatch.setattr(s, "PUBLIC", tmp_path / "p.json")
    monkeypatch.setattr(ibja, "_get_with_retry", lambda *_a: pytest.fail("fetched"))
    assert s.main([]) == 1
    assert not s.STORE.exists() and not s.PUBLIC.exists()


def test_the_request_names_nobody() -> None:
    assert "@" not in s.USER_AGENT and "gaurav" not in s.USER_AGENT.lower()


def test_no_model_reads_silver() -> None:
    """Display only: outside these files nothing names the store, the page's file or the module."""
    allowed = {"ml/silver.py", "scripts/data_crypt.py"}
    hits = {
        p.relative_to(ROOT).as_posix()
        for folder in ("ml", "scripts")
        for p in (ROOT / folder).rglob("*.py")
        if re.search(r"ibja_silver|silver_rate|ml\.silver|import silver", p.read_text("utf-8"))
    }
    assert hits == allowed


def test_the_price_run_cannot_be_stopped_by_silver() -> None:
    text = (ROOT / ".github/workflows/check-price.yml").read_text(encoding="utf-8")
    steps = [x for x in re.split(r"\n      - name: ", text) if "silver" in x.split("\n")[0].lower()]
    assert len(steps) == 2 and all("continue-on-error: true" in x for x in steps)
    assert (
        "git add data/ibja_silver.parquet" not in text
    )  # the exact history is committed encrypted only
