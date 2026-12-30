"""ml/silver_movers.py: the silver page's 30-day changes. Invented rates and bars; no request is made."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
from ml import silver_movers as m

ROWS = [["2026-11-13", 90_000], ["2026-11-16", 100_000], ["2026-11-20", 7], ["2026-12-18", 97_000]]


def bars(symbol: str = "", silver_last: float = 48.0, inr_last: float = 91.0) -> pd.DataFrame:
    """Hourly bars around the two days' 11:30 UTC; the bar that ends after 11:30 must never be read."""
    idx = [
        pd.Timestamp(f"{d}T{h}:00Z")
        for d in ("2026-11-16", "2026-12-18")
        for h in ("09", "10", "11")
    ]
    return pd.DataFrame(
        {
            "silver_usd": [1, 50.0, 999, 1, silver_last, 999],
            "usd_inr": [1, 90.0, 999, 1, inr_last, 999],
        },
        index=pd.DatetimeIndex(idx),
    )


def test_changes_between_the_two_afternoon_rates() -> None:
    data, why = m.movers(ROWS, bars())
    assert why == "computed"
    assert data == {
        "schema": 1, "from": "2026-11-16", "to": "2026-12-18",
        "ibja_pct": -3.0, "silver_usd_pct": -4.0, "usd_inr_pct": 1.1,
    }  # fmt: skip


def test_the_earlier_rate_is_30_to_35_days_older_and_has_a_world_price() -> None:
    assert m.earlier(ROWS) == [ROWS[1], ROWS[0]]
    assert m.earlier([["2026-11-12", 1], ["2026-12-18", 2]]) == []  # 36 days
    assert m.earlier([["2026-11-19", 1], ["2026-12-18", 2]]) == []  # 29 days
    assert m.earlier([]) == []
    holiday = [ROWS[1], ["2026-11-17", 100_000], ROWS[3]]  # no bar near 17 November
    assert m.movers(holiday, bars())[0]["from"] == "2026-11-16"  # type: ignore[index]


def test_parts_that_do_not_add_up_are_not_published() -> None:
    assert m.movers(ROWS, bars(silver_last=56.0))[0] is None


def test_a_missing_or_old_price_is_not_published() -> None:
    b = bars()
    assert m.movers(ROWS, b.assign(usd_inr=float("nan")))[0] is None
    assert m.movers(ROWS, b[b.index < "2026-12-01"])[0] is None
    assert m.price_at(b["silver_usd"], "2026-11-17") is None  # the last bar is a day old


@pytest.fixture
def files(tmp_path: Path) -> tuple[Path, Path]:
    h = tmp_path / "h.json"
    h.write_text(json.dumps({"rows": ROWS}), encoding="utf-8")
    return h, tmp_path / "out.json"


def test_a_run_writes_the_file_and_a_failed_fetch_keeps_it(files: tuple[Path, Path]) -> None:
    m.run(*files, fetch=bars, show=True)
    before = files[1].read_text(encoding="utf-8")
    assert json.loads(before)["silver_usd_pct"] == -4.0
    m.run(*files, fetch=lambda s: None, show=True)
    assert files[1].read_text(encoding="utf-8") == before


def test_the_takedown_switch_and_a_refused_result_empty_the_file(files: tuple[Path, Path]) -> None:
    m.run(*files, fetch=bars, show=True)
    m.run(*files, fetch=lambda s: bars(silver_last=56.0), show=True)
    assert json.loads(files[1].read_text(encoding="utf-8")) == {"schema": 1}
    m.run(*files, fetch=bars, show=True)
    m.run(*files, fetch=lambda s: pytest.fail("no request while the switch is off"), show=False)
    assert json.loads(files[1].read_text(encoding="utf-8")) == {"schema": 1}


def test_the_contract_is_the_nearest_traded_month_that_is_not_about_to_expire() -> None:
    for day, want in (
        ("2026-11-20", "SIZ26.CMX"),  # 11 days before December
        ("2026-11-21", "SIZ26.CMX"),  # 10
        ("2026-11-22", "SIH27.CMX"),  # 9
        ("2026-12-29", "SIH27.CMX"),
        ("2027-02-19", "SIH27.CMX"),
        ("2027-02-20", "SIK27.CMX"),
        ("2027-08-23", "SIZ27.CMX"),
        ("2028-02-20", "SIH28.CMX"),  # a leap year has one day more
    ):
        assert m.contract(day) == want, day


def test_a_contract_change_between_the_dates_does_not_enter_the_figure(files) -> None:
    """Two contracts, each unchanged for 30 days, March 1.2% dearer. A series that steps between them would say +1.2%."""
    asked: list[str] = []
    price = {"SIZ26.CMX": 50.0, "SIH27.CMX": 50.6}

    def fetch(symbol: str) -> pd.DataFrame:
        asked.append(symbol)
        return bars().assign(silver_usd=price[symbol])

    m.run(*files, fetch=fetch, show=True)
    assert asked == ["SIH27.CMX"]  # one contract, asked for once, for both dates
    assert json.loads(files[1].read_text(encoding="utf-8"))["silver_usd_pct"] == 0.0


def test_the_stepping_series_is_never_asked_for() -> None:
    source = Path(m.__file__).read_text(encoding="utf-8")
    assert '"SI=F"' not in source and "'SI=F'" not in source
