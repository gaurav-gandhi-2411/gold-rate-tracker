"""ml/silver.py: IBJA silver 999, shown on the page and used by nothing else (brief B1).

The page snippets keep IBJA's real markup (ids, table layout, the hidden chart field) with invented
rates: real ones would be a published history."""

from __future__ import annotations

import html
import json
import re
import subprocess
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
    today: tuple[str, str] | None = ("100,100", ""),
    am: tuple = (("17/12/2026", "100400"), ("16/12/2026", "99300")),
    pm: tuple = (("17/12/2026", "100700"), ("16/12/2026", "98600")),
    chart: tuple = (("15/12/2026", 99900), ("16/12/2026", 98600), ("17/12/2026", 100700)),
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
    assert s.parse_page(page(), NOW) == {
        "2026-12-18": {s.AM: 100100.0},
        "2026-12-17": {s.AM: 100400.0, s.PM: 100700.0},
        "2026-12-16": {s.AM: 99300.0, s.PM: 98600.0},
        "2026-12-15": {s.PM: 99900.0},
    }


@pytest.mark.parametrize(
    "bad",
    ["0", "-5", "", "---", "NaN", "inf", "100.07", "1000.65", "9999999", "100_100", "1.5e5"],
)
def test_a_cell_that_is_no_rate_is_missing_and_the_rest_is_kept(bad: str) -> None:
    """Zero, NaN, text, and another unit (per gram, per 10 g)."""
    got = s.parse_page(page(today=(bad, "100200")), NOW)
    assert got["2026-12-18"] == {s.PM: 100200.0}


@pytest.mark.parametrize(
    ("today", "want"),
    [
        (("100400", "100700"), None),  # both are yesterday's
        (("100100", "100700"), {s.AM: 100100.0}),  # a new morning beside yesterday's afternoon
        (("100400", "100900"), {s.PM: 100900.0}),
        (
            ("100100", "100400"),
            {s.AM: 100100.0, s.PM: 100400.0},
        ),  # the other column's rate is no repeat
    ],
)
def test_yesterdays_cells_left_standing_are_not_dated_today(today, want) -> None:
    assert s.parse_page(page(today=today), NOW).get("2026-12-18") == want


# The page at 00:51 IST on 2026-12-29, with invented rates: the cells still hold the 17th's, the tables end on the
# 16th, and only the chart has the 17th's afternoon.
NIGHT = page(
    today=("100400", "100700"),
    am=(("16/12/2026", "99300"),),
    pm=(("16/12/2026", "98600"),),
    chart=(("16/12/2026", 98600), ("17/12/2026", 100700)),
)
AT_NIGHT = datetime(2026, 12, 17, 19, 21, tzinfo=UTC)  # 00:51 IST on the 18th
STORED = {"2026-12-17": {s.AM: 100400.0, s.PM: 100700.0}}


def test_rates_left_on_the_page_overnight_are_not_the_new_days() -> None:
    assert s.parse_page(NIGHT, AT_NIGHT) == {
        "2026-12-16": {s.AM: 99300.0, s.PM: 98600.0},
        "2026-12-17": {s.PM: 100700.0},
    }
    # after nine, the rates of earlier runs show that both cells are the day before's
    assert "2026-12-18" not in s.parse_page(NIGHT, NOW, STORED)
    # without them, the afternoon that the chart dates to the 17th shows it for the morning too
    assert "2026-12-18" not in s.parse_page(NIGHT, NOW)
    before, at = (datetime(2026, 12, 18, 3, m, tzinfo=UTC) for m in (29, 30))  # 08:59, 09:00 IST
    assert "2026-12-18" not in s.parse_page(page(), before)
    assert s.parse_page(page(), at)["2026-12-18"] == {s.AM: 100100.0}


def test_todays_cells_are_told_from_the_day_befores() -> None:
    # neither table nor chart has the 17th: only the rates of earlier runs show whose the cells are
    behind = page(
        today=("100400", "100700"),
        am=(("16/12/2026", "99300"),),
        pm=(("16/12/2026", "98600"),),
        chart=(),
    )
    assert "2026-12-18" not in s.parse_page(behind, NOW, STORED)
    # the 17th's morning is not known, and nothing repeats: the new morning is today's
    unknown = page(am=(("16/12/2026", "99300"),))
    assert s.parse_page(unknown, NOW)["2026-12-18"] == {s.AM: 100100.0}
    # the page itself dates a rate today, so a morning that did not move is today's too
    same = page(today=("100400", "100900"), chart=(("17/12/2026", 100700), ("18/12/2026", 100900)))
    assert s.parse_page(same, NOW)["2026-12-18"] == {s.AM: 100400.0, s.PM: 100900.0}


@pytest.mark.parametrize(
    ("read", "kept"),
    [
        ("2026-12-18T03:29:59+00:00", False),  # 08:59:59 IST on the day itself
        ("2026-12-18T03:30:00+00:00", True),  # 09:00 IST
        ("2026-12-18T05:00:00+00:00", True),
        ("2026-12-18T20:30:00+00:00", True),  # 02:00 IST the next night: a late read of the 18th
    ],
)
def test_only_a_day_read_before_its_own_morning_is_removed(read, kept) -> None:
    row = {"date": "2026-12-18", s.AM: 100100.0, s.PM: None, "fetched_at": read}
    assert len(s.drop_impossible(pd.DataFrame([row]))) == kept


def test_the_morning_is_read_also_when_the_chart_already_has_todays_afternoon() -> None:
    both = page(today=("100100", "100900"), chart=(("17/12/2026", 100700), ("18/12/2026", 100900)))
    assert s.parse_page(both, NOW)["2026-12-18"] == {s.AM: 100100.0, s.PM: 100900.0}


def test_a_day_stored_before_it_was_published_is_removed_and_its_real_rates_stored(
    tmp_path: Path,
) -> None:
    store, public = tmp_path / "s.parquet", tmp_path / "p.json"
    s.update(NIGHT, AT_NIGHT, store, public)
    good = pd.read_parquet(store)
    # what the old code left behind: the 17th's rates under the 18th, read at 00:51 IST
    wrong = {
        "date": "2026-12-18",
        s.AM: 100400.0,
        s.PM: 100700.0,
        "fetched_at": AT_NIGHT.isoformat(),
    }
    pd.concat([good, pd.DataFrame([wrong])], ignore_index=True).to_parquet(store, index=False)
    s.update(NIGHT, datetime(2026, 12, 18, 0, 5, tzinfo=UTC), store, public)
    assert list(pd.read_parquet(store)["date"]) == ["2026-12-16", "2026-12-17"]
    assert json.loads(public.read_text())["date"] == "2026-12-17"
    s.update(page(), NOW, store, public)
    df = pd.read_parquet(store).set_index("date")
    assert df.loc["2026-12-18", s.AM] == 100100 and pd.isna(df.loc["2026-12-18", s.PM])
    # rows read late at night about an earlier day, and a normal morning read, stay
    assert len(s.drop_impossible(df.reset_index())) == len(df)


def test_a_tab_without_a_table_does_not_get_the_next_tabs_rates() -> None:
    text = page(chart=())
    a, b = text.index("<table", text.index('id="tab-am"')), text.index('</div><div id="tab-pm"')
    assert s.parse_page(text[:a] + text[b:], NOW)["2026-12-17"] == {s.PM: 100700.0}


def test_a_future_row_in_a_dated_table_is_left_out() -> None:
    got = s.parse_page(page(pm=(("21/12/2026", "101000"), ("17/12/2026", "100700"))), NOW)
    assert max(got) == "2026-12-18" and got["2026-12-17"][s.PM] == 100700


def test_the_dated_tables_win_over_the_chart() -> None:
    got = s.parse_page(page(chart=(("17/12/2026", 101000),)), NOW)
    assert got["2026-12-17"][s.PM] == 100700.0


def test_nothing_is_dated_on_a_weekend_or_in_the_future() -> None:
    assert "2026-12-19" not in s.parse_page(page(), datetime(2026, 12, 19, 8, 0, tzinfo=UTC))
    ahead = page(today=None, chart=(("17/12/2026", 100700), ("21/12/2026", 101000)))
    assert max(s.parse_page(ahead, NOW)) == "2026-12-17"


def test_a_broken_chart_field_does_not_lose_the_tables() -> None:
    broken = page().replace("silverRate", "renamed")
    assert "2026-12-15" not in s.parse_page(broken, NOW)
    assert s.parse_page(broken, NOW)["2026-12-17"][s.PM] == 100700.0


def test_a_jump_is_held_until_a_later_day_confirms_it(tmp_path: Path) -> None:
    store, public = tmp_path / "s.parquet", tmp_path / "p.json"
    s.update(page(today=None), NOW, store, public)
    s.update(page(today=("180000", "")), NOW, store, public)
    assert (
        json.loads(public.read_text())["date"] == "2026-12-17"
    )  # the page keeps the last good rate
    s.update(page(today=("180000", "181000")), NOW, store, public)  # the same day proves nothing
    assert json.loads(public.read_text())["date"] == "2026-12-17"
    monday = page(
        today=("182000", ""),
        am=(("18/12/2026", "180000"), ("17/12/2026", "100400")),
        pm=(("18/12/2026", "181000"), ("17/12/2026", "100700")),
    )
    s.update(monday, datetime(2026, 12, 21, 8, 0, tzinfo=UTC), store, public)
    got = json.loads(public.read_text())
    assert (got["date"], got["fix"], got["per_kg"]) == ("2026-12-21", "am", 182000)
    assert got["change"] == {"per_kg": 2000, "since": "2026-12-18", "since_fix": "am"}
    assert pd.read_parquet(store).set_index("date").loc["2026-12-18", s.PM] == 181000


def test_a_page_that_contradicts_the_stored_rates_is_refused(tmp_path: Path) -> None:
    store, public = tmp_path / "s.parquet", tmp_path / "p.json"
    s.update(page(today=None), NOW, store, public)
    before = store.read_bytes(), public.read_bytes()
    moved = page(  # another column: every rate a third higher, and each one confirms the next
        today=("197000", "197500"),
        am=(("17/12/2026", "198000"), ("16/12/2026", "195000")),
        pm=(("17/12/2026", "199000"), ("16/12/2026", "194000")),
        chart=(("15/12/2026", 197000), ("16/12/2026", 194000), ("17/12/2026", 199000)),
    )
    with pytest.raises(ValueError, match="contradicts"):
        s.update(moved, NOW, store, public)
    only_mornings = page(am=(("17/12/2026", "101000"), ("16/12/2026", "101001")))
    with pytest.raises(ValueError, match="silver999_am"):
        s.update(only_mornings, NOW, store, public)
    assert (store.read_bytes(), public.read_bytes()) == before


def test_the_first_rate_of_all_is_checked_against_the_next() -> None:
    new = {
        "2026-12-16": {s.PM: 40000.0},
        "2026-12-17": {s.PM: 100700.0},
        "2026-12-18": {s.PM: 100300.0},
    }
    assert list(s.hold_jumps(new, {})) == ["2026-12-17", "2026-12-18"]


def test_a_stopped_write_leaves_the_old_store(tmp_path: Path, monkeypatch) -> None:
    store, public = tmp_path / "s.parquet", tmp_path / "p.json"
    s.update(page(today=None), NOW, store, public)
    before = store.read_bytes(), public.read_bytes()

    def half(_self: pd.DataFrame, path: Path, **_k: object) -> None:
        Path(path).write_bytes(b"PAR1")
        raise KeyboardInterrupt

    monkeypatch.setattr(pd.DataFrame, "to_parquet", half)
    with pytest.raises(KeyboardInterrupt):
        s.update(page(), NOW, store, public)
    assert (store.read_bytes(), public.read_bytes()) == before


def test_a_lone_spike_never_gets_in(tmp_path: Path) -> None:
    store, public = tmp_path / "s.parquet", tmp_path / "p.json"
    spike = page(today=None, pm=(("17/12/2026", "100700"), ("16/12/2026", "170000")), chart=())
    s.update(spike, NOW, store, public)
    df = pd.read_parquet(store).set_index("date")
    assert pd.isna(df.loc["2026-12-16", s.PM]) and df.loc["2026-12-17", s.PM] == 100700


def test_a_second_run_changes_no_byte_and_a_stored_rate_is_never_replaced(tmp_path: Path) -> None:
    store, public = tmp_path / "s.parquet", tmp_path / "p.json"
    assert s.update(page(), NOW, store, public) == 6
    before = store.read_bytes(), public.read_bytes()
    assert s.update(page(), datetime(2026, 12, 18, 15, 0, tzinfo=UTC), store, public) == 0
    assert (store.read_bytes(), public.read_bytes()) == before
    other = page(pm=(("17/12/2026", "101000"), ("16/12/2026", "98600")), chart=())
    s.update(other, NOW, store, public)
    assert pd.read_parquet(store).set_index("date").loc["2026-12-17", s.PM] == 100700


def test_the_pages_file_holds_the_latest_rate_and_nothing_older(tmp_path: Path) -> None:
    store, public = tmp_path / "s.parquet", tmp_path / "p.json"
    s.update(page(), NOW, store, public)
    assert len(pd.read_parquet(store)) == 4  # the encrypted store keeps every day
    assert json.loads(public.read_text()) == {
        "schema": 1,
        "source": "IBJA, ibjarates.com, silver 999, without GST",
        "date": "2026-12-18",
        "fix": "am",
        "per_kg": 100100,
        "change": {"per_kg": 100100 - 100400, "since": "2026-12-17", "since_fix": "am"},
    }
    s.update(
        page(today=("100100", "100900")), NOW, store, public
    )  # the afternoon replaces the morning
    got = json.loads(public.read_text())
    assert (got["fix"], got["per_kg"]) == ("pm", 100900)
    assert got["change"] == {"per_kg": 100900 - 100700, "since": "2026-12-17", "since_fix": "pm"}


@pytest.mark.parametrize(
    ("rates", "want"),
    [
        # Monday against Friday, morning with morning, afternoon with afternoon
        (
            {"2026-12-18": {s.AM: 100400.0, s.PM: 99000.0}, "2026-12-21": {s.AM: 100100.0}},
            {"per_kg": -300, "since": "2026-12-18", "since_fix": "am"},
        ),
        (
            {
                "2026-12-18": {s.AM: 100400.0, s.PM: 99000.0},
                "2026-12-21": {s.AM: 100100.0, s.PM: 99500.0},
            },
            {"per_kg": 500, "since": "2026-12-18", "since_fix": "pm"},
        ),
        # the day before has no such rate: the last day that has one, by its date
        (
            {
                "2026-12-16": {s.AM: 98600.0},
                "2026-12-17": {s.PM: 100400.0},
                "2026-12-18": {s.AM: 100100.0},
            },
            {"per_kg": 1500, "since": "2026-12-16", "since_fix": "am"},
        ),
        # never the same day's other rate
        ({"2026-12-18": {s.AM: 100400.0, s.PM: 99000.0}}, None),
        ({"2026-12-17": {s.PM: 100400.0}, "2026-12-18": {s.AM: 100100.0}}, None),
    ],
)
def test_the_change_is_since_the_previous_days_same_rate(rates, want) -> None:
    view = s.public_view(rates)
    assert view is not None and view["change"] == want


def test_the_history_is_the_afternoon_rate_of_every_day_and_only_while_the_flag_is_on(
    tmp_path: Path,
) -> None:
    store, public, hist = (tmp_path / n for n in ("s.parquet", "p.json", "h.json"))
    s.update(page(), NOW, store, public, hist, publish=True)
    first = hist.read_bytes()
    assert json.loads(first) == {
        "schema": 1,
        "source": s.SOURCE,
        "fix": "pm",
        "unit": "INR per kg",
        "rows": [["2026-12-15", 99900], ["2026-12-16", 98600], ["2026-12-17", 100700]],
    }
    s.update(page(), NOW, store, public, hist, publish=True)
    assert hist.read_bytes() == first
    s.update(page(), NOW, store, public, hist, publish=False)  # takedown: the next run empties it
    assert json.loads(hist.read_text())["rows"] == []


@pytest.mark.parametrize(
    ("rows", "said"),
    [
        ([["2026-12-17", 100700]], "only 1 day"),
        ([["2026-12-17", 100700], ["2026-12-16", 98600]], "comes after"),
        ([["2026-12-17", 100700], ["2026-12-17", 98600]], "comes after"),
        ([["2026-12-18", 100700], ["2026-12-19", 98600]], "weekend"),
        ([["2026-12-17", 100700], ["2026-12-18", 1007]], "outside the limits"),
        (
            [["2026-12-16", 100700], ["2026-12-17", 130000], ["2026-12-18", 100000]],
            "unconfirmed step",
        ),
        ([["2026-12-17", 100700], ["2026-12-18", 130000]], "unconfirmed step"),
    ],
)
def test_a_wrong_series_is_a_problem(rows, said) -> None:
    assert any(said in x for x in s.history_problems(rows))


def test_a_real_big_move_and_a_long_break_are_no_problem() -> None:
    rows = [["2026-12-01", 100700], ["2026-12-16", 130000], ["2026-12-17", 131000]]
    assert s.history_problems(rows) == []


def test_a_history_with_a_problem_leaves_the_last_good_file(tmp_path: Path, monkeypatch) -> None:
    store, public, hist = (tmp_path / n for n in ("s.parquet", "p.json", "h.json"))
    s.update(page(), NOW, store, public, hist, publish=True)
    before = hist.read_bytes()
    monkeypatch.setattr(s, "history_problems", lambda _rows: ["something"])
    with pytest.raises(ValueError, match="not published"):
        s.update(page(today=("100100", "100900")), NOW, store, public, hist, publish=True)
    assert hist.read_bytes() == before
    assert json.loads(public.read_text())["per_kg"] == 100900  # the rate itself still goes out


@pytest.mark.parametrize(
    ("text", "on"),
    [
        ("const F = {\n  silver_history: true,\n};", True),
        ("const F = {\n  silver_history: false,\n};", False),
        ("const F = {\n  // silver_history: true,\n};", False),
        ("const F = {\n  silver_history: true,\n  silver_history: false,\n};", False),
        ("const F = {};", False),
    ],
)
def test_the_takedown_switch_is_the_pages_own_flag_and_unclear_means_off(
    tmp_path, text, on
) -> None:
    flags = tmp_path / "flags.js"
    assert s.history_on(flags) is False  # no file
    flags.write_text(text, encoding="utf-8")
    assert s.history_on(flags) is on


def test_the_takedown_command_empties_the_file_only_after_the_flag_is_off(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(s, "HISTORY", tmp_path / "h.json")
    monkeypatch.setattr(ibja, "_get_with_retry", lambda *_a: pytest.fail("fetched"))
    monkeypatch.setattr(s, "history_on", lambda: True)
    assert s.main(["--clear-history"]) == 1 and not s.HISTORY.exists()
    monkeypatch.setattr(s, "history_on", lambda: False)
    assert s.main(["--clear-history"]) == 0
    assert json.loads(s.HISTORY.read_text())["rows"] == []


def test_the_committed_silver_files() -> None:
    """The latest rate, and the afternoon history while GG's switch is on (ADR 059, 2026-12-28)."""
    d = json.loads((ROOT / "data/silver_rate.json").read_text(encoding="utf-8"))
    assert set(d) == {"schema", "source", "date", "fix", "per_kg", "change"}
    assert d["schema"] == 1 and d["fix"] in ("am", "pm")
    assert isinstance(d["per_kg"], int) and s.MIN_PER_KG <= d["per_kg"] <= s.MAX_PER_KG
    assert d["change"] is None or set(d["change"]) == {"per_kg", "since", "since_fix"}
    h = json.loads((ROOT / "data/silver_history.json").read_text(encoding="utf-8"))
    assert set(h) == {"schema", "source", "fix", "unit", "rows"}
    # off: a takedown must also empty the file, in the same change
    assert (s.history_problems(h["rows"]) == []) if s.history_on() else (h["rows"] == [])
    tracked = subprocess.run(
        ["git", "ls-files", "data", "reports", "archive"],
        cwd=ROOT, capture_output=True, text=True, check=True, timeout=60,
    ).stdout.splitlines()  # fmt: skip
    assert {p for p in tracked if p.startswith("data/") and "silver" in p.lower()} <= {
        "data/encrypted/data/ibja_silver.parquet.enc",
        "data/encrypted/data/ibja_silver.parquet.sha256.json",
        "data/silver_history.json",
        "data/silver_rate.json",
        "data/silver_movers.json",
        "data/encrypted/data/silver_shop_history.json.enc",  # ml/silver_shop.py
        "data/encrypted/data/silver_shop_history.json.sha256.json",
        "data/silver_shop.json",  # only while its flag is on (tests/test_silver_shop.py)
    }
    m = json.loads((ROOT / "data/silver_movers.json").read_text(encoding="utf-8"))
    # percentages and dates only, never a price; {"schema": 1} alone when there is nothing to show
    assert set(m) in (
        {"schema"},
        {"schema", "from", "to", "ibja_pct", "silver_usd_pct", "usd_inr_pct"},
    )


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
    monkeypatch.setattr(s, "HISTORY", tmp_path / "h.json")
    monkeypatch.setattr(ibja, "_get_with_retry", lambda *_a: pytest.fail("fetched"))
    assert s.main([]) == 1
    assert not s.STORE.exists() and not s.PUBLIC.exists()


def test_the_request_gives_the_sites_address_and_no_email() -> None:
    assert "@" not in s.USER_AGENT
    assert "https://gaurav-gandhi-2411.github.io/gold-rate-tracker/" in s.USER_AGENT


def test_the_one_request_sends_the_user_agent_and_no_other_header(tmp_path, monkeypatch) -> None:
    sent = []
    monkeypatch.setattr(s, "STORE_ENC", tmp_path / "none.enc")
    monkeypatch.setattr(s, "STORE", tmp_path / "s.parquet")
    monkeypatch.setattr(s, "PUBLIC", tmp_path / "p.json")
    monkeypatch.setattr(s, "HISTORY", tmp_path / "h.json")
    monkeypatch.setattr(ibja, "_get_with_retry", lambda *a: sent.append(a))
    assert s.main([]) == 1
    assert sent == [({"User-Agent": s.USER_AGENT},)]


def test_no_model_reads_silver() -> None:
    """Display only: outside these files nothing names the store, the page's file or the module."""
    allowed = {"ml/silver.py", "scripts/data_crypt.py"}
    allowed.add("ml/shadow_088.py")  # the forecast under test (ADR 088)
    allowed.add("ml/silver_movers.py")  # the page's 30-day changes; display only
    # checks a shop's listed rate against the published one; display only
    allowed.add("ml/silver_shop.py")
    allowed.add("scripts/analysis_silver_088.py")  # its backtest, on the published history
    allowed.add("scripts/analysis_research_089.py")  # exploratory backtest, same file (ADR 089)
    # compares the published history with world silver, report-only
    allowed.add("scripts/check_price_history_integrity.py")
    hits = {
        p.relative_to(ROOT).as_posix()
        for folder in ("ml", "scripts")
        for p in (ROOT / folder).rglob("*.py")
        if re.search(
            r"ibja_silver|silver_rate|silver_history|ml\.silver|import silver", p.read_text("utf-8")
        )
    }
    assert hits == allowed


def test_the_price_run_cannot_be_stopped_by_silver() -> None:
    text = (ROOT / ".github/workflows/check-price.yml").read_text(encoding="utf-8")
    steps = [x for x in re.split(r"\n      - name: ", text) if "silver" in x.split("\n")[0].lower()]
    assert len(steps) == 3 and all("continue-on-error: true" in x for x in steps)
    limits = [re.findall(r"timeout-minutes: (\d+)\n", x) for x in steps]
    assert limits == [["3"], ["3"], ["2"]]
    # the exact history is committed encrypted only
    assert "git add data/ibja_silver.parquet" not in text
    # a missing file must not make the commit step fail
    assert "\n          git add data/silver_rate.json || true\n" in text
    assert "\n          git add data/silver_history.json || true\n" in text
    # and no step that gold needs handles the silver store
    code = [x for x in text.splitlines() if "ibja_silver" in x and not x.lstrip().startswith("#")]
    assert [x.strip() for x in code] == [
        "python scripts/parquet_roundtrip_check.py data/ibja_silver.parquet",
        "run: python scripts/data_crypt.py encrypt data/ibja_silver.parquet",
    ]
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "/data/ibja_silver.parquet*" in ignored
