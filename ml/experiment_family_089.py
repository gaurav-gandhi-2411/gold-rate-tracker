"""ADR 089: the frozen registration of the forecast-research family of 2026-12-29 (GG's overnight brief). INERT.

Only the offline analysis (scripts/analysis_research_089.py) and its tests read this module; nothing live does. It
carries the candidates with their whole search grids, the split into a design and a holdout part, the tests and the
winner rule, with their SHA-256, committed before anything was scored.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

REGISTERED_AT = "2026-12-29T17:05:00Z"

RULE: dict[str, Any] = {
    "adr": "089",
    "amendment": 0,
    "data": {
        "cutoff": "2026-12-14T00:00:00Z",
        "design_targets_before": "2026-06-27T00:00:00Z",
        "holdout_targets_from": "2026-07-01T00:00:00Z",
        "origins": "exactly ADR 081's: target fixes AM 06:30Z and PM 11:30Z, issue times AM 22:15 previous day, 01:00, 03:30, 05:30; "
        "PM 22:15 previous day, 06:30, 08:30, 10:30; bars at most 3 h stale; at most 14 h ahead",
        "sample": "origins where P4, E3c and R4 are all defined (scripts/analysis_anchored_p4_r4.score); every method is scored on it",
        "embargo": "a pair is used for fitting at issue time T only if its target fix was published at or before T, so the gap is at "
        "least the horizon; between the last design target and the first holdout target there are at least 4 days (longest horizon 14 h)",
        "design_stage": "reads no fix and no bar from design_targets_before on",
        "holdout_stage": "runs once, with the selection committed; walk-forward fits may use every pair resolved by T",
        "prior_use": "the holdout is untouched by this family, not by the project: ADR 080 and 081 scored P4, E3 and R4 on data "
        "to 2026-12-11 and R4c's constants were fitted on it, so the baselines are flattered there, not the candidates",
        "never_read": "the forward records of ADR 082, 085, 086, 087 and 088",
        "sources": "IBJA fixes (project record); Yahoo hourly GC=F, INR=X, PAXG-USD, SI=F and daily ^GVZ (the project's existing "
        "provider); ECB euro reference rates (free reuse with citation) as a check only",
        "sources_dropped": "FBIL (terms could not be read), RBI archive (site terms prohibit caching), Dukascopy (terms forbid automated "
        "collection), HistData (no licence stated)",
    },
    "baselines": {
        "P4": "ADR 081: beta by least squares through the origin over the last 120 resolved origins of the same fix, at least 40, "
        "clipped to [0, 1.5]",
        "P3": "ml.nextfix.predict_p3 (scripts/analysis_point_models.daily_arm), PM target at the 22:15 issue only",
        "hold": "the last fix",
        "E3c": "ADR 081 E3_centered_P4",
        "R4c": "ADR 082: R4 times 0.9359342026364773 (PM) or 1.0982650407204064 (AM)",
    },
    "points": {
        "fix_time": {
            "why": "IBJA polls prices 11:30-12:00 and 16:30-17:00 IST and publishes just after, so the world price in the rate is older "
            "than the publication time",
            "form": "P4 with W_pre measured from an earlier (or the mid-polling) price at the last fix; the offset belongs to the fix's kind. If the target's own kind has an offset above 0, the price at issue is read no later than that offset before the target, because later moves would not be in its rate either",
            "grid": {  # every am x pm pair
                "am": ["mid", 0, 1, 2, 3],
                "pm": ["mid", 0, 1, 2, 3],
            },
            "notes": "an integer: whole hours before the bar P4 uses (the bar that ended 30 minutes before publication); mid: a quarter "
            "of the way from that bar to the next one in ln price (the middle of polling), used only once the next bar has ended",
        },
        "premium_pull": {
            "why": "a rate that stood unusually far above or below the world price tends to come back",
            "form": "beta x W_pre + kappa x (mean premium - premium of the last fix), both fitted together through the origin; premium = "
            "ln(fix) - ln(G at the fix); mean = EWMA over resolved fixes of the last fix's kind since the latest duty change, at "
            "least 5, else the pull is 0; beta clipped to [0, 1.5], kappa to [0, 1]",
            "grid": {"half_life_fixes": [3, 5, 10, 20, 40], "window": [120, 240]},
        },
        "state_beta": {
            "why": "dealers may pass on large moves, falls, weekend moves or moves in wild markets differently",
            "form": "beta x W_pre + sum gamma_k x W_pre x (s_k - its training mean); each product column scaled to unit RMS over the "
            "training origins; ridge penalty lambda x n on the gammas only; beta clipped to [0, 1.5]; last 240 resolved origins of the "
            "same fix, at least 40",
            "states": {
                "size": "min(|W_pre| / (sigma x sqrt(hours since the last fix)), 3)",
                "sign": "sign of W_pre",
                "since": "ln(hours since the last fix)",
                "gap": "1 after a non-publishing day, else 0",
                "vol": "ln(fast / slow volatility)",
            },
            "grid": {
                "states": [
                    ["size"],
                    ["sign"],
                    ["since"],
                    ["gap"],
                    ["vol"],
                    ["size", "sign", "since", "gap", "vol"],
                ],
                "lambda": [0.03, 0.3, 3.0],
            },
        },
        "rupee": {
            "why": "Yahoo's rupee series is an offshore quote with noise; no free onshore rate has usable terms",
            "form": "P4 with the rupee leg dropped, given its own beta (both clipped to [0, 1.5]), or smoothed (median of the last 3 bars)",
            "grid": {"mode": ["gold_only", "separate", "median3"]},
        },
        "combination": {
            "why": "averages of forecasts with different errors usually beat each one",
            "form": "weights on hold, beta 0.5, P4 (and P3 where it exists) on a simplex grid of step 0.1, lowest mean absolute ln error "
            "over the last `window` resolved origins of the group (PM 22:15 with P3; all others), at least 20, else equal; then moved "
            "`shrink` of the way to equal weights",
            "grid": {"window": [60, 120], "shrink": [0.0, 0.5]},
        },
        "gap_days": {
            "why": "after a weekend or holiday the last rate is old and the world move has two parts: before the close and after",
            "form": "for targets whose last fix is dated 2 or more days earlier: P4's centre + theta x W_pre (one) or theta1 x (move until "
            "22:00Z of the last fix's day) + theta2 x (the rest) (two); ridge toward 0 with n0 pseudo-origins; last 120 resolved such "
            "origins of both fixes, at least 12, else P4. Tested on those targets only",
            "grid": {"parts": ["one", "two"], "n0": [10, 30, 100]},
        },
        "robust_beta": {
            "why": "least squares follows a few outliers (futures rolls, duty days); absolute error is what is scored; beta may differ by "
            "issue time",
            "form": "P4 with the slope fitted by least squares or least absolute deviations, by window, on the same fix or the same fix and "
            "issue time (at least 40, or 20 by issue time; until then P4)",
            "grid": {
                "loss": ["ols", "lad"],
                "window": [60, 120, 240],
                "group": ["fix", "fix_slot"],
            },
        },
        "gold_input": {
            "why": "GC=F jumps when Yahoo rolls to the next contract; PAXG (a token backed by gold) never rolls",
            "form": "P4 with W_pre from PAXG-USD, or from the mean of the two gold moves; an origin without a fresh PAXG bar keeps GC=F",
            "grid": {"mode": ["paxg", "mean"]},
        },
        "together": {
            "why": "the useful pieces may add up",
            "form": "fix_time's chosen anchors, premium_pull's chosen pull and robust_beta's chosen slope, each on or off, at least two on; "
            "with the pull, kappa is fitted after beta on what beta leaves, by the same loss and window",
            "grid": {
                "parts": [
                    ["fix_time", "premium_pull"],
                    ["fix_time", "robust_beta"],
                    ["premium_pull", "robust_beta"],
                    ["fix_time", "premium_pull", "robust_beta"],
                ]
            },
        },
    },
    "ranges": {
        "adaptive_conformal": {
            "why": "the live range under-covered in wild weeks; this one corrects its own level as it misses",
            "form": "centre P4; half-width q x scale, scale = E3c's or R4's; q the rank quantile at level 1 - a of the last `window` "
            "resolved scores of the hours-to-fix bucket (at least 20); a starts at 0.2 and after each resolved origin of the bucket "
            "moves by gamma x (0.2 - miss), kept in [0.02, 0.5]",
            "grid": {"scale": ["E3c", "R4"], "window": [60, 120], "gamma": [0.005, 0.02, 0.05]},
        },
        "quantile_regression": {
            "why": "lets hours and volatility set the width directly",
            "form": "centre P4; the 0.8 quantile of |e| / (slow volatility x sqrt(hours)) by linear quantile regression on ln hours, "
            "ln(fast/slow), ln(GVZ/slow) and ln(1 + premium scatter / (slow x sqrt(hours))) over the last `window` resolved origins, at "
            "least 150 (until then R4's width); `recentre`: times the 80% rank quantile of |e| / predicted width over the last 60 resolved origins of the bucket",
            "grid": {"window": [250, 500], "recentre": [False, True]},
        },
    },
    "selection": {
        "points": "for each candidate the grid entry with the lowest design MAE in Rs/g (per target fix, then over fixes); ties: the first",
        "ranges": "the lowest design mean Winkler score among entries with design coverage in [0.72, 0.88]",
        "drop": "a candidate whose chosen entry does not beat P4 (points) or both E3c and R4c (ranges) on the design part is dropped: it "
        "is not scored on the holdout and its tests enter the family with p = 1",
    },
    "metrics": {
        "points": "mean absolute error in Rs/g of 22K, averaged over the issue times of a target fix, then over fixes",
        "ranges": "Winkler score (alpha 0.2) of ln price, averaged the same way; coverage, Wilson 95% interval with n = target fixes, mean width",
        "test": "one-sided Diebold-Mariano on the per-fix loss difference, Newey-West (Bartlett) lag floor(4 (n/100)^(2/9)), "
        "Harvey-Leybourne-Newbold correction, Student t with n - 1 df (the formula of ADR 080-082); fewer than 20 fixes: p = 1",
        "interval": "95% moving-block bootstrap over fixes, block 5, 10,000 resamples, seed 42",
    },
    "family": {
        "primary": "each point candidate vs P4 (9); each range candidate vs E3c and vs R4c (4)",
        "secondary": "each point candidate vs P3 and vs hold (18)",
        "q": 0.05,
        "control": "Benjamini-Hochberg over all 31 tests AND over the 13 primary tests alone. Both must reject: beating hold is easy, and "
        "18 easy rejections would loosen the threshold for the rest",
        "winner_point": "its test vs P4 rejects under both, and its holdout MAE is below P3's and hold's on their common fixes",
        "winner_range": "its tests vs E3c and vs R4c reject under both; holdout coverage in [0.72, 0.88]; the Wilson interval contains "
        "0.80; mean width at most 1.10 x R4c's",
        "exploratory": "every split by window, hours to the fix, kind and month; the 5-minute scan of the effective fix time (Yahoo "
        "keeps 60 days, all inside the holdout, so it runs only with the holdout and selects nothing); the same scan on hourly bars; the ECB check; silver",
    },
    "silver": "exploratory only: IBJA's afternoon rates since 2026-08-28 are too few for a design and a holdout part. fix_time, premium_pull "
    "and state_beta run walk-forward (at least 20 resolved pairs) against the fitted beta, on data before the cutoff",
    "after": "a winner gets a forward shadow with its own registration, counting only from that registration's merge; nothing is promoted "
    "here. No winner: the report says so",
    "seed": 42,
    "no_changes": "no number here changes once the design stage has run; the only thing added is the committed selection",
}


def rule_hash(rule: dict[str, Any] | None = None) -> str:
    blob = json.dumps(RULE if rule is None else rule, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


RULE_SHA256 = "adcddad4728764c789d7a72347af0ab998769bff53594a0a2101a49a3b2a4460"
