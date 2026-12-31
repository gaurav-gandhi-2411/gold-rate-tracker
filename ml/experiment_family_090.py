"""ADR 090: the frozen registration of "Tanishq's last rate, moved by Malabar's change since then".

The candidate was found after looking at results (docs/adr/090), so only days after ``registered_from`` count. This module
carries every parameter, the test, the gates and what happens on a pass or a fail, with their SHA-256, so none of it can
move once a forward day exists. Only the shadow writer, the look and their tests may import it.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

REGISTERED_FROM = "2027-01-02T00:00:00Z"

RULE: dict[str, Any] = {
    "adr": "090",
    "amendment": 0,
    "registered_from": REGISTERED_FROM,
    "post_hoc": "the candidate was added to the analysis after its first results were seen (run 52827361032, stored days "
    "before 2026-12-21); no day before registered_from counts, and none may be used as evidence for it",
    "params": {
        "readings": {
            "sources": [
                "https://www.tanishq.co.in/gold-rate.html?lang=en_IN",
                "repository_dispatch",
            ],
            "value": "the 22K rate in Rs/g, known at the reading's own timestamp",
            "excluded": "every other source tag (backfill and estimated rows)",
        },
        "malabar": {
            "value": "the 22K rate in Rs/g of data/fusion_snapshots.parquet, source malabar, known at its capture time",
            "max_age_h": 24,
        },
        "ibja": {
            "publish_utc": {"AM": [6, 30], "PM": [11, 30]},
            "value": "the 22K rate in Rs/g (916 rate / 10), known at the publish time of its date",
        },
        "calibration": {
            "half_life": 10.0,
            "huber_epsilon": 1.35,
            "min_pairs": 30,
        },
        "ages_h": [12, 24, 48, 72],
        "real_gap_h": 12,
        "settle_h": 48,
        "wait_max_days": 5,
    },
    "target": "every Tanishq reading Y stamped t, from registered_from on; R is the moment just before t",
    "simulated_staleness": "for each age a, the readings stamped after t - a are hidden: old = the last reading at or before "
    "t - a, stamped t_old; everything else is what was known at R",
    "candidate": "C = old + (M(R) - M(t_old)); M(x) = the last Malabar rate captured before x, at most max_age_h old at x",
    "comparator": "E, the estimate the page shows today when Tanishq's rate is old: slope x I + intercept; I = the latest "
    "IBJA rate published before R; slope and intercept = ml.calibration.fit_calibration (recency-weighted Huber fit of "
    "Tanishq on IBJA's afternoon rate, one pair a day) on the readings stamped at or before t - a and the rates published "
    "before t - a",
    "complete": "a target counts only if C and E exist at all four ages; anything else is a counted skip. A day counts if "
    "it has at least one complete target",
    "loss": "absolute error in Rs/g against Y. Per age, a day's loss is the mean over the complete targets stamped on that "
    "Indian calendar day; the mean loss at an age is the mean of the day losses over the counted days",
    "primary": {
        "d": "per day, the mean over the four ages of loss(E) - loss(C)",
        "test": "one-sided Diebold-Mariano on d (C better) with the Harvey-Leybourne-Newbold correction, h = 4 (72 h of "
        "hidden readings overlap up to 4 days). d has one value per counted day in date order, n values, mean m; "
        "g(j) = (1/n) sum over i > j of (d(i) - m)(d(i-j) - m); V = g(0) + 2 (g(1) + g(2) + g(3)), equal weights; "
        "S = m / sqrt(V / n) x sqrt((n + 1 - 2h + h(h-1)/n) / n); p = 1 - F(S), F the Student t distribution with "
        "n - 1 degrees of freedom; V <= 0 or fewer than 30 days fails",
        "alpha": 0.05,
    },
    "real_staleness": "a target whose previous Tanishq reading is at least real_gap_h (12 h) older is a real stale episode: the same C "
    "and E with nothing hidden (old = the previous reading). Episodes also lie inside the simulated days, so they are a "
    "check, not a second test. An episode needs C and E with nothing hidden only; its target need not be complete at the "
    "four ages. The mean loss over the episodes gives each episode the same weight",
    "look": {
        "min_days": 120,
        "min_real_episodes": 20,
        "when": "once. The last day D is the first Indian calendar day, by the date of the targets, through which both counts "
        "are reached, counted before any error is computed; the look is taken when every target through D is written, and "
        "targets after D are left out",
        "hard_date": "2027-07-31",
        "fewer_by_hard_date": "INCONCLUSIVE if D would be later than hard_date, whatever the cause (a shop switched off or "
        "unreadable included): no look is taken, and it is handled as a fail",
        "nobody_before": "nobody reads or scores the record before the look",
    },
    "pass": {
        "all_of": [
            "primary p < alpha",
            "at each of the four ages, the mean loss of C is not above that of E",
            "over the real stale episodes, the mean loss of C is not above 1.10 x that of E",
        ],
    },
    "if_it_passes": "C becomes the labelled estimate the page shows when Tanishq's rate is at least 12 h old (GG "
    "pre-approved this on 2026-12-31), with its measured average miss and the age of the last real rate; below 12 h, or "
    "without a usable Malabar rate, today's estimate stays. A verifier checks the page change first. It obeys Malabar's "
    "switch in config/retailers.json",
    "with_adr_086": "if ADR 086 has replaced the page's estimate by then, C is shown only if its mean loss on this look's "
    "days is also below that of the estimate then shown (per target the mean over the four ages, then as in loss). That estimate "
    "is recomputed by ADR 086's frozen code for the same targets and ages with the same readings hidden, from stored "
    "inputs; if that cannot be done for every complete target, C is not shown",
    "demotion": "from the first live day the daily scoring goes on; when the mean loss of C over the last 30 counted days, "
    "averaged over the four ages, is above that of E, the page goes back to E and stays there",
    "if_it_fails": "nothing changes on the page; final until a new registration on later days",
    "descriptive": "reported at the look, never a reason to pass: per age n, mean losses, their difference with its "
    "interval and p; the same for the real episodes; the share of targets skipped",
    "record": "data/adr090_shadow.json, encrypted (ADR 060), on the shadow-data branch, never on master; logs carry counts "
    "only. An entry is written once its target is settle_h old and a later Malabar rate and a later IBJA rate are stored, "
    "so that no input before R can still arrive (after wait_max_days without one it is written anyway); it uses inputs dated before R only and never changes",
    "no_changes": "no number here changes after registered_from; later work needs a dated amendment made before the data it "
    "could be tuned on",
}


def rule_hash(rule: dict[str, Any] | None = None) -> str:
    blob = json.dumps(RULE if rule is None else rule, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


RULE_SHA256 = "6fe43fe6f22d464cf21f9b26b19263f6065c34058bc132a3eaf9fb4ddc4f56c0"
