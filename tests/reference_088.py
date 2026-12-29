"""A second, independent calculation of ADR 088's entries, to check the first one with.

Written from the text of the frozen rule alone, by another author, with plain loops and no import from ``ml``. It is slow and simple on purpose. Do not make it share code with the module it checks.
"""

from __future__ import annotations

import functools
import itertools
import math
from datetime import UTC, date, datetime, timedelta
from typing import Any

SLOTS = [(1, 0), (3, 30), (5, 30), (7, 30), (9, 0), (10, 30), (13, 0), (16, 0), (19, 0), (22, 15)]
HOUR = timedelta(hours=1)
FIVE_DAYS = timedelta(days=5)


def utc(d: date, h: int, m: int) -> datetime:
    return datetime(d.year, d.month, d.day, h, m, tzinfo=UTC)


def open_hours(a: datetime, b: datetime) -> float:
    """Hours outside Friday 22:00 to Sunday 23:00 UTC, counted a quarter of an hour at a time."""
    total, t, step = 0.0, a, timedelta(minutes=15)
    while t < b:
        after = min(t + step, b)
        mid = t + (after - t) / 2
        day, hour = mid.weekday(), mid.hour + mid.minute / 60
        if not ((day == 4 and hour >= 22) or day == 5 or (day == 6 and hour < 23)):
            total += (after - t).total_seconds() / 3600
        t = after
    return total


class Reference:
    def __init__(self, rates: Any, bars: Any) -> None:
        self.fix = []  # (time, kind, day, rate)
        for r in rates.to_dict("records"):
            d = date.fromisoformat(str(r["date"])[:10])
            for kind, col, hm in (("AM", "silver999_am", (6, 30)), ("PM", "silver999_pm", (11, 30))):  # fmt: skip
                v = r.get(col)
                if v is not None and v == v and v > 0:
                    self.fix.append((utc(d, *hm), kind, d, float(v)))
        self.fix.sort()
        self.bars = []  # (end, ln G)
        for ts, row in bars.iterrows():
            usd, inr = row["silver_usd"], row["usd_inr"]
            if usd == usd and inr == inr and usd > 0 and inr > 0:
                self.bars.append((ts.to_pydatetime() + HOUR, math.log(usd * inr)))
        self.bars.sort()

    @functools.cache  # noqa: B019 - one short-lived object per test
    def usable(self, t: datetime) -> tuple[datetime, float] | None:
        best = None
        for end, g in self.bars:
            if end > t:
                break
            best = (end, g)
        return None if best is None or t - best[0] > timedelta(hours=3) else best

    @functools.cache  # noqa: B019
    def sigma(self, t: datetime) -> float | None:
        squares = [
            (g1 - g0) ** 2
            for (e0, g0), (e1, g1) in zip(self.bars, self.bars[1:], strict=False)
            if e1 <= t and e1 - e0 == HOUR
        ]
        if len(squares) < 100:
            return None
        weights = [0.5 ** ((len(squares) - 1 - k) / 72) for k in range(len(squares))]
        return math.sqrt(
            sum(w * s for w, s in zip(weights, squares, strict=True)) / sum(weights)
        )  # fmt: skip

    def beta_noise(self, t: datetime) -> tuple[float, float] | None:
        pm = [f for f in self.fix if f[1] == "PM"]
        pairs = []
        for a, b in itertools.pairwise(pm):
            if b[0] > t or b[0] - a[0] > FIVE_DAYS:
                continue
            ga, gb = self.usable(a[0]), self.usable(b[0])
            if ga and gb:
                pairs.append((gb[1] - ga[1], math.log(b[3] / a[3])))
        pairs = pairs[-120:]
        if len(pairs) < 40:
            return None
        beta = sum(x * y for x, y in pairs) / sum(x * x for x, _ in pairs)
        beta = min(max(beta, 0.0), 1.5)
        off = sorted(abs(y - beta * x) for x, y in pairs)
        n = len(off)
        return beta, 1.4826 * (off[n // 2] if n % 2 else (off[n // 2 - 1] + off[n // 2]) / 2)

    def entries(self, now: datetime) -> dict[datetime, dict[str, Any]]:
        """Issue time -> {"void": True}, {"skip": reason} or the entry's numbers."""
        out: dict[datetime, dict[str, Any]] = {}
        done: list[dict[str, Any]] = []
        d = self.fix[0][2]
        while d <= now.date():
            for hm in SLOTS if d.weekday() < 5 else ():
                s = utc(d, *hm)
                if s <= now and (e := self._entry(s, now, done)) is not None:
                    out[s] = e
                    if "z" in e:
                        done.append(e)
            d += timedelta(days=1)
        return out

    def _entry(
        self, s: datetime, now: datetime, done: list[dict[str, Any]]
    ) -> dict[str, Any] | None:
        last = max((f for f in self.fix if f[0] <= s), default=None)
        target = min((f for f in self.fix if f[0] > s), default=None)
        if target is None or target[0] - s > FIVE_DAYS:
            return {"void": True} if now - s > FIVE_DAYS else None
        if target[2] >= now.date():
            return None
        if last is None or s - last[0] > FIVE_DAYS:
            return {"skip": "no_last_rate"}
        here, there, sigma = self.usable(s), self.usable(last[0]), self.sigma(s)
        if here is None or there is None or sigma is None:
            return {"skip": "stale_bars"}
        fit = self.beta_noise(s)
        if fit is None:
            return {"skip": "no_beta"}
        beta, noise = fit
        move, y = here[1] - there[1], math.log(target[3] / last[3])
        near = math.sqrt(sigma**2 * open_hours(s, target[0]) + noise**2)
        far = math.sqrt(sigma**2 * open_hours(last[0], target[0]) + noise**2)
        centre = {"fit": beta * move, "one": move, "half": 0.5 * move, "hold": 0.0}
        scale = {"fit": near, "one": near, "half": near, "hold": far}
        times = sorted({p["target_at"] for p in done if p["target_at"] <= s})[-60:]
        learn = [p for p in done if p["target_at"] in times]
        half: dict[str, float | None] = dict.fromkeys(centre)
        if len(times) >= 20:
            rank = min(math.ceil(0.8 * (len(learn) + 1) - 1e-9), len(learn))
            half = {m: sorted(p["z"][m] for p in learn)[rank - 1] * scale[m] for m in centre}
        z = {m: abs(y - centre[m]) / scale[m] for m in centre}
        # addendum 1 (2026-12-29), written from its text
        left, whole = open_hours(s, target[0]), open_hours(last[0], target[0])
        premium = {"fit": 0.00553, "one": 0.00852, "half": 0.01253}
        second = {m: ((1.006 * sigma) ** 2 * left + p * p) ** 0.5 for m, p in premium.items()}
        second["hold"] = 1.196 * sigma * whole**0.5
        return {"target_at": target[0], "beta": beta, "centre": centre, "half": half, "z": z, "second": second}  # fmt: skip
