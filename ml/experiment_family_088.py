"""ADR 088: the frozen registration of the silver forecast's test (GG's brief of 2026-12-28, item 4).

A forecast of IBJA's next silver 999 rate from its last one and the world silver price since. Nothing is shown
until it passes the one look below. This module carries every number the writer, the backtest and the look use, with
their SHA-256, committed before anything was scored.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

REGISTERED_FROM = "2026-12-31T00:00:00Z"

RULE: dict[str, Any] = {
    "adr": "088",
    "amendment": 0,
    "registered_from": REGISTERED_FROM,
    "target": "IBJA's next silver 999 rate, morning or afternoon, whichever is published next after the issue time",
    "params": {
        "slots_utc": [
            [1, 0],
            [3, 30],
            [5, 30],
            [7, 30],
            [9, 0],
            [10, 30],
            [13, 0],
            [16, 0],
            [19, 0],
            [22, 15],
        ],
        "slot_days": "Monday to Friday (UTC date of the slot)",
        "nominal_publish_utc": {"AM": [6, 30], "PM": [11, 30]},
        "max_days_to_target": 5,
        "tickers": {"silver_usd": "SI=F", "usd_inr": "INR=X"},
        "bars": "1-hour closes; G = silver_usd x usd_inr for a bar start present in both tickers, no fill; a bar is known at "
        "its END (start + 1 h); the usable bar at t is the last one with end <= t, and only if t - end <= max_stale_hours",
        "max_stale_hours": 3,
        "closed": "hours are counted without the weekend close, Friday 22:00 to Sunday 23:00 UTC",
        "sigma": "square root of the EWMA (sigma_half_life bars) of squared ln returns of G between bars exactly 1 h apart, "
        "bars ending at or before the issue time, at least sigma_min_returns of them",
        "sigma_half_life": 72,
        "sigma_min_returns": 100,
        "beta_pairs": "consecutive published afternoon rates at most 5 days apart, the later one published at or before the "
        "issue time: y = ln(rate ratio), x = ln(G ratio at the two publication times); the last beta_window pairs, at least beta_min",
        "beta_window": 120,
        "beta_min": 40,
        "beta_clip": [0.0, 1.5],
        "noise": "s = 1.4826 x the median absolute residual y - beta x of the same pairs, around zero",
        "forecasts": {
            "fit": "last rate x (G(issue) / G(last rate)) ** beta, beta = sum(xy) / sum(xx) over the pairs, clipped",
            "one": "the same with beta 1.0",
            "half": "the same with beta 0.5",
        },
        "hold": "no change: the last rate",
        "scale": "challengers: sqrt(sigma^2 x h + s^2), h = open hours from issue to publication; hold: the same with h = open "
        "hours from the last rate to the target's publication",
        "band": "centre x exp(+-q x scale); q = the rank quantile (ceil(0.8 (n+1))-th smallest) of |ln(target / centre)| / scale over "
        "every issue time of the last conf_targets target rates published at or before the issue time, at least conf_min of them; "
        "rebuilt walk-forward on every run from the rate record and the bars, never from the forward log",
        "nominal": 0.8,
        "conf_targets": 60,
        "conf_min": 20,
    },
    "entries": "one run each weekday logs every issue time since registered_from that is not in the record, once the target's date "
    "has passed, from inputs known at the issue time only (checked); no parameter is chosen by hand, so a late computation gives the "
    "number of the issue time, except where Yahoo revised a bar; an issue time with no usable input is logged with its reason and "
    "never filled; no rate within max_days_to_target: void",
    "record": "data/adr088_shadow.json (encrypted, ADR 060; on the shadow-data branch, never on master); logs carry counts only",
    "look": {
        "unit": "one target date: the losses of its issue times (both its rates) are averaged, so n = distinct dates",
        "sample": "logged issue times from registered_from on for which all three challengers and hold have a centre and a band",
        "when": "once, on the first 20 such dates (GG: at least 15 for a band, 20 for a point; one look decides both); counted before "
        "any rate is read",
        "min_dates": 20,
        "point": "absolute error in ln price against hold: Diebold-Mariano with the Harvey-Leybourne-Newbold correction, one-sided, "
        "Newey-West lag floor(4 (n/100)^(2/9)), Student t with n - 1 df (ADR 082 Interpretation 2, scripts/look_adr082.dm_one_sided)",
        "p_max": "0.05 / 3 for each test (Bonferroni over the three challengers)",
        "band": {
            "coverage": [0.72, 0.88],
            "wilson": "the Wilson 95% interval of coverage x n over n dates contains 0.80",
            "width": "mean ln width at most 1.10 x hold's band's",
            "winkler": "mean interval score (alpha 0.2, ln price) lower than hold's band's, by the same one-sided test at the same p_max",
        },
        "pass": "a challenger passes only if its point AND its band pass; of several, the lowest mean absolute error is taken; an undefined "
        "test fails",
        "fail": "final until a new registration on later dates; the page keeps one plain line",
    },
    "live": "on a pass the winner's forecast and range go on the silver page with the look's measured record (GG pre-approved this on "
    "2026-12-28), after a verifier; before that the page shows no number and no direction",
    "demotion": {
        "from": "the first live day, on the live record only; sticky: the forecast leaves the page and the line that one is being tested returns",
        "band": "ml.band_monitor.BAND_LIVE_RULE unchanged (from 10 live days: coverage e-value at least 150, or mean width above 1.25 x "
        "hold's band's)",
        "point": "from 20 live days, looked at each day: mean absolute error over all live days not below hold's",
    },
    "backtest": "before registered_from only; reported whatever it shows; decides nothing and changes no number here. (a) IBJA's afternoon "
    "rates since 2026-08-28; (b) the world part alone, over all hourly bars Yahoo gives (about 2 years): G at 11:30 UTC in place of the rate",
    "no_changes": "no number here changes after this commit; later work needs a new registration on later dates",
}


def rule_hash(rule: dict[str, Any] | None = None) -> str:
    blob = json.dumps(RULE if rule is None else rule, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


RULE_SHA256 = "c4ad90c9d9e5b29765caede084711dd37fc018292c078c30f2cda5777f4861fc"
