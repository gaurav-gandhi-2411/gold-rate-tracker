"""scripts/gg_digest.py -- the plain-words gold-price notes GG gets: the daily summary and the Monday summary.

Owner decision 2026-11-06: ntfy carries gold-price information ONLY. The earlier version of this
module said "never a price" (it was a health digest for GG while away); the owner now explicitly
wants the prices, so both notes are about gold: today's 22K, 24K and 18K rates as the live site's hero
shows them, the change vs the previous day and vs last week, the next price range the site shows, and the
model's live accuracy in one line, and (owner, 2026-11-06) one plain line on whether any other model
tested alongside the live one has beaten it at its first look (`challengers_note`: it states the
frozen rule's outcome and never changes it). Monday adds the week's high and low. Facts that are about
the system rather than the price (freshness, scrape rate, parked items, merged PRs, dates) are NOT in
the note; they go to the job summary through `ops_lines()` ($GITHUB_STEP_SUMMARY), never to ntfy.

Reads only files the workflows already publish in the repo (data/*.json), never a raw or decrypted
series. The workflow (daily-digest.yml, monday-push.yml) sends the text to the private ntfy topic.

    python scripts/gg_digest.py daily  --out "$RUNNER_TEMP/digest.txt" [--merged merged.json] [--now ISO]
    python scripts/gg_digest.py monday --out "$RUNNER_TEMP/monday.txt" [--now ISO]

Every line degrades to "unknown (<reason>)" instead of failing: a note with a missing part is still
worth sending, and the missing part is itself the news.

Where each figure comes from (it mirrors app.js, which is the authority):
  * hero 22K: heroDisplayState() -- the latest non-derived Tanishq row in data/prices.json when it is
    at most 8 h old and within 12% of the IBJA-based estimate; else the estimate
    (data/forecast.json current_22k when price_source is ibja_calibrated / fusion_consensus); else the
    last Tanishq reading; else an IBJA-derived row.
  * 24K / 18K: the latest row's own value, else round(22K x karat / 22) (app.js karatValue).
  * changes and the week's high/low: data/ibja_derived_prices.json, one row per IST day, so every
    comparison is within one series (mixing Tanishq with IBJA gave false moves, app.js E1).
  * next range: forecast.json headline.lower/upper, falling back to lower/upper (what the page shows
    as "Shop-price equivalent of the next official rate").
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
IST_OFFSET = timedelta(hours=5, minutes=30)
STALE_H = (
    8.0  # app.js STALE_THRESHOLD_H; also the page's "not fresh" line (docs/TANISHQ_TIMED_VISITS.md)
)
# A forecast.json older than this has stopped updating: scripts/live_freshness.py LIMITS_H["forecast"]
# (derived there from 60 days of history; a test pins the two equal).
FORECAST_STALE_H = 9.0
TANISHQ_IBJA_MAX_DEVIATION = 0.12  # app.js, mirrors ml/inference.py
DERIVED_SOURCE_PREFIX = "ibja_calibrated"  # app.js: price rows with this source are not Tanishq's
ESTIMATE_SOURCES = ("ibja_calibrated", "fusion_consensus")

# Dated checks GG asked to hear about, as (date, what). A date in the past drops out by itself.
# Job summary only (not gold-price information).
NEXT_DATES = (
    ("2026-10-26", "Monday push and visitor line"),
    ("2026-11-04", "first day a challenger can reach its first look (20 forward days)"),
    ("2026-11-16", "ADR 076 hourly-model look (first qualifying Monday on or after)"),
    ("2026-12-14", "ADR 077 look (first Monday on or after, after ADR 076's look)"),
)


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _safe(fn: Callable[[], str], what: str) -> str:
    """The line, or "<what>: not available right now." in plain words.

    The exception class never reaches the push (a reader cannot act on "FileNotFoundError");
    the cause is for the job log, so it is printed to stderr.
    """
    try:
        return fn()
    except (OSError, ValueError, KeyError, TypeError, IndexError, ZeroDivisionError) as err:
        print(f"gg_digest: {what} unavailable ({type(err).__name__}: {err})", file=sys.stderr)
        return f"{what}: not available right now."


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(UTC)


def _ist(ts: datetime) -> datetime:
    return ts.astimezone(UTC) + IST_OFFSET


def _inr(v: float) -> str:
    return f"Rs.{round(v):,}"


def _signed(v: float) -> str:
    return ("+" if v > 0 else "-" if v < 0 else "") + _inr(abs(v))


def _day_label(d: date) -> str:
    return f"{d.day} {d.strftime('%b')}"


def _stamp(ts: datetime) -> str:
    """ "12 Nov, 18:40 IST", as the rate line writes its time."""
    when = _ist(ts)
    return f"{when.day} {when.strftime('%b')}, {when:%H:%M} IST"


# --- the hero figure -------------------------------------------------------------------------------


def hero_state(root: Path, now: datetime) -> dict[str, Any]:
    """What the site's hero shows: {price, kind, as_of (UTC datetime), latest (last prices row)}."""
    readings = _load(root / "data" / "prices.json")
    forecast = _load(root / "data" / "forecast.json")
    latest = readings[-1] if readings else None
    if latest is None:
        raise ValueError("no price rows")
    derived = str(latest.get("source", "")).startswith(DERIVED_SOURCE_PREFIX)
    cur = forecast.get("current_22k")
    cur = cur if isinstance(cur, (int, float)) else None
    estimate = cur if forecast.get("price_source") in ESTIMATE_SOURCES and cur is not None else None
    raw = latest if (not derived and isinstance(latest.get("22k"), (int, float))) else None
    ref = estimate if estimate is not None else cur

    def passes(v: float) -> bool:
        return ref is None or abs(v - ref) / ref <= TANISHQ_IBJA_MAX_DEVIATION

    tanishq: tuple[float, datetime] | None = None
    if raw is not None and passes(raw["22k"]):
        tanishq = (raw["22k"], _parse(raw["timestamp"]))
    elif (
        raw is not None
        and estimate is None
        and forecast.get("price_source") == "tanishq_scrape"
        and forecast.get("scraped_at")
        and cur is not None
    ):
        tanishq = (cur, _parse(forecast["scraped_at"]))
    age_h = (now - tanishq[1]).total_seconds() / 3600 if tanishq else float("inf")
    if tanishq and age_h <= STALE_H:
        out = {"price": tanishq[0], "kind": "Tanishq's listed rate", "as_of": tanishq[1]}
    elif estimate is not None:
        out = {
            "price": estimate,
            "kind": "our estimate from the IBJA benchmark",
            "as_of": _parse(forecast["predicted_at"]),
        }
    elif tanishq:
        out = {"price": tanishq[0], "kind": "Tanishq's last listed rate", "as_of": tanishq[1]}
    elif derived and isinstance(latest.get("22k"), (int, float)):
        out = {
            "price": latest["22k"],
            "kind": "our estimate from the IBJA benchmark",
            "as_of": _parse(latest["timestamp"]),
        }
    else:
        raise ValueError("hero would show no price")
    out["latest"] = latest
    return out


def karat_value(row: dict[str, Any], k: int) -> float:
    """app.js karatValue: the row's own karat value, else the 22K value scaled."""
    own = row.get(f"{k}k")
    if isinstance(own, (int, float)):
        return own
    return round(row["22k"] * k / 22)


def rates_lines(root: Path, now: datetime) -> list[str]:
    def build() -> str:
        h = hero_state(root, now)
        when = _ist(h["as_of"])
        stamp = f"{when.day} {when.strftime('%b')}, {when:%H:%M} IST"
        return (
            f"Gold rate per gram, {h['kind']} as of {stamp}: "
            f"22K {_inr(h['price'])}, 24K {_inr(karat_value(h['latest'], 24))}, "
            f"18K {_inr(karat_value(h['latest'], 18))}."
        )

    return [_safe(build, "Gold rate per gram")]


# --- the daily series ------------------------------------------------------------------------------


def daily_series(root: Path) -> list[tuple[date, float]]:
    """(IST day, 22K) from data/ibja_derived_prices.json, oldest first, one row per day."""
    rows = _load(root / "data" / "ibja_derived_prices.json")
    by_day: dict[date, float] = {}
    for r in rows:
        by_day[_ist(_parse(r["timestamp"])).date()] = float(r["22k"])
    return sorted(by_day.items())


def _delta(now_v: float, then_v: float) -> str:
    pct = (now_v - then_v) / then_v * 100
    return f"{_signed(now_v - then_v)} ({pct:+.1f}%)"


def change_line(root: Path) -> str:
    def build() -> str:
        series = daily_series(root)
        if len(series) < 2:
            raise ValueError("fewer than two days")
        day, today = series[-1]
        prev_day, prev = series[-2]
        # no rate comes out at weekends and on holidays, so "the day before" only when it was
        before = "the day before" if day - prev_day == timedelta(days=1) else "the previous rate"
        week = [(d, v) for d, v in series if d <= day - timedelta(days=7)]
        text = (
            f"Change in the daily 22K benchmark rate ({_day_label(day)}, {_inr(today)}): "
            f"vs {before} ({_day_label(prev_day)}) {_delta(today, prev)}"
        )
        if week:
            wd, wv = week[-1]
            return text + f"; vs last week ({_day_label(wd)}) {_delta(today, wv)}."
        return text + "; vs last week unknown (series too short)."

    return _safe(build, "Change in the daily 22K benchmark rate")


def week_line(root: Path) -> str:
    def build() -> str:
        series = daily_series(root)
        last = series[-1][0]
        window = [(d, v) for d, v in series if d > last - timedelta(days=7)]
        hi = max(window, key=lambda x: x[1])
        lo = min(window, key=lambda x: x[1])
        return (
            f"This week's 22K benchmark: high {_inr(hi[1])} ({_day_label(hi[0])}), "
            f"low {_inr(lo[1])} ({_day_label(lo[0])})."
        )

    return _safe(build, "This week's 22K benchmark high and low")


# --- forecast and accuracy -------------------------------------------------------------------------


# ADR 083: the two windows where the estimate follows world gold between official rates, with the
# model_version their own sticky demotion state files are named after (ml/hourly_live.py WINDOWS).
HOURLY_WINDOW_STATES = (
    ("morning", "hourly_pass_through_am_to_pm"),
    ("afternoon", "hourly_pass_through_pm_to_am"),
)


def hourly_lines(root: Path) -> list[str]:
    """Plain lines about the hourly world-gold estimate (ADR 083), read from its two public state
    files: none until the method has run once; one line while it is on; one more line per window
    that switched itself back to the latest official rate. Never raises (a damaged file is skipped
    with a note in the job log, and then says nothing)."""
    found: list[tuple[str, dict]] = []
    for label, version in HOURLY_WINDOW_STATES:
        path = root / "data" / f"model_demotion_state__{version}.json"
        try:
            if path.exists():
                state = _load(path)
                if isinstance(state, dict) and isinstance(state.get("demoted"), bool):
                    found.append((label, state))
        except (OSError, ValueError) as err:
            print(
                f"gg_digest: hourly state unavailable ({type(err).__name__}: {err})",
                file=sys.stderr,
            )
    if not found:
        return []
    on = [label for label, s in found if not s["demoted"]]
    out: list[str] = []
    if on:
        out.append(
            f"Between official rates, the {' and '.join(on)} estimate is set to follow world gold; "
            "it goes back to the latest official rate by itself if it does worse."
        )
    for label, s in found:
        if s["demoted"]:
            try:
                when = f" on {_day_label(_ist(_parse(s['since'])).date())}"
            except (KeyError, ValueError, TypeError, AttributeError):
                when = ""
            out.append(
                f"The {label} estimate went back to the latest official rate{when}: following "
                "world gold did worse than holding the rate, or its check could not run."
            )
    return out


# ADR 082: the state files of the narrower range (the card, and the two windows it can be live in).
BAND_STATES = ("adr082_band_card", "adr082_band_after_us_close", "adr082_band_after_morning_rate")


BAND_STATE_MAX_AGE_H = 24.0  # a shown band is checked on every run, about every 3 h


def band_alert_lines(root: Path, now: datetime) -> list[str]:
    """One plain line when the 30-day look at the narrower range is off target, else nothing (GG 2026-12-27:
    that look only alerts; the range's own daily check is what removes it). A range that has already been
    removed is not reported, and neither is one whose check has not run for a day (it is no longer shown).
    Never raises: a damaged file is noted in the job log and skipped."""
    worst: tuple[int, dict] | None = None
    for version in BAND_STATES:
        path = root / "data" / f"model_demotion_state__{version}.json"
        try:
            if not path.exists():
                continue
            state = _load(path)
            alert = state.get("alert_30d")
            if state.get("demoted") is not False or not alert:
                continue
            if (now - _parse(state["last_checked"])).total_seconds() / 3600 > BAND_STATE_MAX_AGE_H:
                continue
            n, held = int(alert["n"]), int(alert["held"])
            gap = abs(held - round(0.8 * n))
            if worst is None or gap > worst[0]:
                worst = (gap, {"n": n, "held": held, "too_wide": alert["too_wide"] is True})
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as err:
            print(
                f"gg_digest: band state unavailable ({type(err).__name__}: {err})", file=sys.stderr
            )
    if worst is None:
        return []
    a = worst[1]
    text = (
        f"Heads-up on the narrower price range: the official rate stayed inside it on {a['held']} of the last "
        f"{a['n']} days, against about {round(0.8 * a['n'])} expected"
    )
    if a["too_wide"]:
        text += ", and it is over 25% wider than the range it replaced"
    return [f"{text}. It stays on; its own daily check decides whether to remove it."]


SILVER_NEWS_H = 30.0  # the note is daily and can be late: said once, at most twice


def silver_forecast_lines(root: Path, now: datetime) -> list[str]:
    """One plain line in the first notes after the silver forecast was taken off the page (ADR 088, point 8), and
    in every note while it should be on the page and an error keeps it off."""
    path = root / "data" / "silver_forecast_live.json"
    flags = root / "flags.js"
    on = flags.exists() and "\n  silver_forecast: true," in flags.read_text(encoding="utf-8")
    if on and not (root / "data" / "silver_forecast.json").exists():
        return [
            "The silver forecast is switched on but missing from the page: its step in the price run is failing."
        ]
    try:
        gone = _load(path)["demoted"] if path.exists() else None
        if not gone or (now - _parse(gone["on"])).total_seconds() / 3600 > SILVER_NEWS_H:
            return []
        why = {
            "range": "its range did not hold the rate as often as it should, or was too wide",
            "error": "it missed by no less than 'no change' does",
        }[gone["why"]]
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as err:
        print(
            f"gg_digest: silver forecast state unavailable ({type(err).__name__})", file=sys.stderr
        )
        return []
    return [f"The silver forecast was taken off the page: {why}. It does not come back by itself."]


def next_range_line(root: Path) -> str:
    def build() -> str:
        fc = _load(root / "data" / "forecast.json")
        hl = fc.get("headline") or {}
        lo = hl.get("lower", fc.get("lower"))
        hi = hl.get("upper", fc.get("upper"))
        if not isinstance(lo, (int, float)) or not isinstance(hi, (int, float)):
            raise ValueError("no range")
        text = (
            f"Shop-price equivalent of the next official rate: likely 22K {_inr(lo)} to {_inr(hi)}"
        )
        target = hl.get("predicted_22k", fc.get("predicted_22k"))
        if isinstance(target, (int, float)):
            text += f", central estimate {_inr(target)}"
        tt = fc.get("target_time")
        if tt:
            text += f" (for {_day_label(_ist(_parse(tt)).date())})"
        return text + "."

    return _safe(build, "Shop-price equivalent of the next official rate")


def _inactive_streak_start(root: Path) -> str | None:
    """When the forecast's current run of no-model forecasts began, read from the history of
    data/forecast.json (newest first, at most 40 commits), for a forecast.json written before
    next_fix.down_since existed. None when git cannot say (a shallow checkout sees one commit)."""

    def git(*args: str) -> str:
        done = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            timeout=20,
            check=True,
        )
        return done.stdout

    try:
        start = None
        for sha in git("log", "-n", "40", "--format=%H", "--", "data/forecast.json").split():
            fc = json.loads(git("show", f"{sha}:data/forecast.json"))
            nf = fc.get("next_fix")
            if not isinstance(nf, dict) or nf.get("active") is True:
                break
            start = fc["predicted_at"]
        return start if isinstance(start, str) else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
        return None


def model_pause_lines(root: Path, now: datetime) -> list[str]:
    """One plain sentence when the site is not showing the model's forecast, else nothing.

    Two cases, both gold-price information (the range above is then a plain "no change" range or
    an old one): next_fix.active is not true (paused), or forecast.json has stopped updating
    (predicted_at older than FORECAST_STALE_H: inference refuses to write a non-positive figure, so
    the file keeps ageing). Says since when. Silent when all is well and when the forecast cannot be
    read (the range line above already says so)."""
    try:
        fc = _load(root / "data" / "forecast.json")
        predicted = _parse(fc["predicted_at"])
        nf = fc.get("next_fix")
        nf = nf if isinstance(nf, dict) else {}
        if nf.get("active") is True:
            if (now - predicted).total_seconds() / 3600 <= FORECAST_STALE_H:
                return []
            return [
                f"The price forecast has not updated since {_stamp(predicted)}, "
                "so the range above may be out of date."
            ]
        try:
            since = _parse(nf["down_since"])
        except (KeyError, ValueError, TypeError, AttributeError):  # the key is absent or damaged
            try:
                since = _parse(_inactive_streak_start(root))  # type: ignore[arg-type]
            except (ValueError, TypeError, AttributeError):
                since = predicted  # the earliest no-model forecast this file shows
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as err:
        print(
            f"gg_digest: model pause check unavailable ({type(err).__name__}: {err})",
            file=sys.stderr,
        )
        return []
    return [
        f"The price forecast has been paused since {_stamp(since)}: "
        "the range above is a plain 'no change' range, not a forecast."
    ]


def accuracy_line(root: Path) -> str:
    def build() -> str:
        live = _load(root / "data" / "model_status_weekly.json")["live"]
        n = int(live["n"])
        since = datetime.strptime(live["since"], "%Y-%m-%d").date()
        held = round(live["coverage"] * live["coverage_n"])
        as_of = _day_label(datetime.strptime(live["last_day"], "%Y-%m-%d").date())
        text = (
            f"Model accuracy as of {as_of}, live since {_day_label(since)}, {n} days: off by "
            f"Rs.{live['mae_model']:.0f} on average vs Rs.{live['mae_hold']:.0f} for 'no change'; "
            f"range held {held} of {live['coverage_n']} days."
        )
        return text + (" Too few days to judge." if n < 20 else "")

    return _safe(build, "Model accuracy")


PLAIN_MODEL = {
    "ensemble": "the older blended model",
    "p3_roll60": "the model re-fitted on the last 60 days",
    "p3_monday": "the model with its own Monday setting",
}


def challengers_note(root: Path) -> str:
    """One plain line on the other models tested alongside the live one (rule v7, ADR 072): how many
    have had their first look, and whether any beats the live model by enough to switch. Computed
    from data/model_status_weekly.json only; it states the frozen rule's outcome and never changes it
    (the file's own `promotable` flag decides, a person decides whether to switch)."""

    def build() -> str:
        items = [
            (name, c)
            for name, c in _load(root / "data" / "model_status_weekly.json")["challengers"].items()
            if not c.get("retired")
        ]
        if not items:
            raise ValueError("no active challengers")
        head = "Other models tested alongside the live one:"
        first = max(int(c["first_look_day"]) for _, c in items)
        started = [(n, c) for n, c in items if c.get("looks_started")]
        if not started:
            furthest = max(int(c["n"]) for _, c in items)
            return f"{head} none has reached its first look yet ({first} days needed, the furthest has {furthest})."
        as_of = _day_label(
            datetime.strptime(max(c["last_day"] for _, c in started), "%Y-%m-%d").date()
        )
        winners = [PLAIN_MODEL.get(n, n) for n, c in started if c.get("promotable")]
        if winners:
            return (
                f"{head} first look done (as of {as_of}); {', '.join(winners)} clears the bar to "
                "replace the live model. A person decides whether to switch."
            )
        stay = "none beats the live model by enough to switch, so the live model stays."
        if len(started) == len(items):
            return f"{head} all {len(items)} have now had their first look ({first} days, as of {as_of}); {stay}"
        return (
            f"{head} {len(started)} of {len(items)} have had their first look (as of {as_of}); "
            f"{stay} The rest need more days."
        )

    return _safe(build, "Other models tested alongside the live one")


# --- system facts: job summary only, never the note ------------------------------------------------


def last_reading(root: Path) -> datetime:
    """Timestamp of the newest successful Tanishq reading (data/tanishq_scrape_outcomes.jsonl)."""
    last = None
    for line in (
        (root / "data" / "tanishq_scrape_outcomes.jsonl").read_text(encoding="utf-8").splitlines()
    ):
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("outcome") == "success":
            t = _parse(row["timestamp"])
            last = t if last is None or t > last else last
    if last is None:
        raise ValueError("no successful reading")
    return last


def freshness_line(root: Path, now: datetime) -> str:
    def build() -> str:
        age = (now - last_reading(root)).total_seconds() / 3600
        flag = "STALE" if age > STALE_H else "fresh"
        forecast_age = (
            now - _parse(_load(root / "data" / "forecast.json")["predicted_at"])
        ).total_seconds() / 3600
        return f"Data: {flag}, last Tanishq reading {age:.1f} h ago; forecast {forecast_age:.1f} h old."

    return _safe(build, "Data freshness")


def scrape_line(root: Path) -> str:
    def build() -> str:
        d = _load(root / "data" / "tanishq_scrape_success_rate.json")
        return f"Scrapes (7 days): {d['n_success']} of {d['n']} succeeded."

    return _safe(build, "Scrapes (7 days)")


def alerts_line(root: Path) -> str:
    def build() -> str:
        dem = _load(root / "data" / "model_demotion_state.json")
        nf = _load(root / "data" / "forecast.json").get("next_fix") or {}
        champ = (nf.get("champion") or {}).get("id", "unknown")
        lm = (nf.get("demotion") or {}).get("live_monitor") or {}
        parts = [f"champion {champ}", "demoted" if dem.get("demoted") else "not demoted"]
        if lm.get("checked"):
            parts.append(
                f"live monitor {lm.get('n_live')} live days, error breach {'yes' if lm.get('error_breach') else 'no'}, "
                f"range alert {'yes' if lm.get('coverage_alert') else 'no'}"
            )
        else:
            parts.append("live monitor not checked")
        return "Models: " + "; ".join(parts) + "."

    return _safe(build, "Models")


RANGE_LINE_MIN_DAYS = (
    10  # same floor as the site's liveRangeRecord (app.js); fewer days is no record
)


def range_line(root: Path) -> str:
    """One plain line: on how many live days the real rate stayed inside the shown range (GG 2026-12-06).

    A count of live days from the monitor, never a forecast; "not enough live days yet" below the
    floor or when the monitor did not run, so the line never reads as a hit rate it cannot support.
    """

    def build() -> str:
        nf = _load(root / "data" / "forecast.json").get("next_fix") or {}
        lm = (nf.get("demotion") or {}).get("live_monitor") or {}
        n, c = lm.get("coverage_n_live"), lm.get("coverage_live")
        ok = (
            lm.get("checked") is True
            and isinstance(n, int)
            and not isinstance(n, bool)
            and n >= RANGE_LINE_MIN_DAYS
            and isinstance(c, (int, float))
            and not isinstance(c, bool)
            and 0 <= c <= 1
        )
        if not ok:
            return "Range: not enough live days yet to say how often it held."
        return f"Range: the real rate stayed inside it on {round(c * n)} of {n} live days."

    return _safe(build, "Range")


def merged_line(merged: list[dict[str, Any]] | None) -> str:
    if merged is None:
        return "Merged today: not available right now."
    human = [
        m for m in merged if not str(m.get("headRefName", "")).startswith(("bot/", "dependabot/"))
    ]
    if not human:
        return f"Merged today: no non-bot PRs ({len(merged)} bot PRs)."
    return (
        "Merged today: " + "; ".join(f"#{m['number']} {m['title'][:70]}" for m in human[:6]) + "."
    )


def parked_line(root: Path) -> str:
    def build() -> str:
        text = (root / "docs" / "FOR_GG.md").read_text(encoding="utf-8")
        section = text.split("## 2.", 1)[1] if "## 2." in text else ""
        rows = [ln for ln in section.splitlines() if ln.startswith("| ") and ln[2:3].isdigit()]
        return f"Parked for GG: {len(rows)} item(s) in docs/FOR_GG.md section 2."

    return _safe(build, "Parked for GG")


def next_dates_line(now: datetime) -> str:
    today = now.strftime("%Y-%m-%d")
    upcoming = [f"{d}: {w}" for d, w in NEXT_DATES if d >= today]
    return "Next: " + ("; ".join(upcoming[:3]) if upcoming else "none listed") + "."


def challengers_line(root: Path) -> str:
    def build() -> str:
        ch = _load(root / "data" / "model_status_weekly.json")["challengers"]
        bits = []
        for name, c in ch.items():
            if c.get("retired"):
                bits.append(f"{name} retired")
            elif c.get("promotable"):
                bits.append(f"{name} PROMOTABLE")
            else:
                bits.append(f"{name} {c.get('n')} days (first look at {c.get('first_look_day')})")
        return "Challengers: " + "; ".join(bits) + "."

    return _safe(build, "Challengers")


def ops_lines(root: Path, now: datetime, merged: list[dict[str, Any]] | None) -> list[str]:
    """System facts for the job summary (public repo: no visitor numbers, nothing private)."""
    return [
        freshness_line(root, now),
        scrape_line(root),
        alerts_line(root),
        range_line(root),
        challengers_line(root),
        merged_line(merged),
        parked_line(root),
        next_dates_line(now),
    ]


# --- the two notes ---------------------------------------------------------------------------------


def daily(root: Path, now: datetime, looks: list[str] | None = None) -> str:
    """``looks``: plain lines for dated model looks taken since the last note (scripts/look_outcomes.py)."""
    return "\n".join(
        [
            *rates_lines(root, now),
            change_line(root),
            next_range_line(root),
            *model_pause_lines(root, now),
            *hourly_lines(root),
            *band_alert_lines(root, now),
            *silver_forecast_lines(root, now),
            accuracy_line(root),
            challengers_note(root),
            *(looks or []),
        ]
    )


def read_looks(path: Path | None) -> list[str]:
    """Lines of the look file; missing or unreadable means none (a note is never held back)."""
    if path is None:
        return []
    try:
        return [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    except OSError:
        return []


def monday(root: Path, now: datetime) -> str:
    return "\n".join(
        [
            *rates_lines(root, now),
            change_line(root),
            week_line(root),
            next_range_line(root),
            *model_pause_lines(root, now),
            accuracy_line(root),
            challengers_note(root),
        ]
    )


def _write_summary(lines: list[str], title: str) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY", "")
    if not path:
        return
    try:
        with Path(path).open("a", encoding="utf-8") as fh:
            fh.write(f"### {title}\n\n" + "\n".join(f"- {ln}" for ln in lines) + "\n\n")
    except OSError:
        pass  # a summary is a convenience; it must never fail the note


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="GG's daily / Monday gold-price note")
    ap.add_argument("mode", choices=("daily", "monday"))
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--merged", type=Path, help="JSON list of PRs merged today (gh pr list --json)")
    ap.add_argument("--looks", type=Path, help="daily only: file of look-outcome lines to append")
    ap.add_argument("--now", help="ISO time instead of the clock (tests)")
    ap.add_argument("--root", type=Path, default=ROOT)
    args = ap.parse_args(argv)
    now = _parse(args.now) if args.now else datetime.now(UTC)
    merged = None
    if args.merged is not None:
        try:
            merged = _load(args.merged)
        except (OSError, ValueError):
            merged = None
    text = (
        daily(args.root, now, read_looks(args.looks))
        if args.mode == "daily"
        else monday(args.root, now)
    )
    args.out.write_text(text + "\n", encoding="utf-8", newline="\n")
    print(text)  # gold prices, public on the site
    _write_summary(ops_lines(args.root, now, merged), f"{args.mode} note: system facts (not sent)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
