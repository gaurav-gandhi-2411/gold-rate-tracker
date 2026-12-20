"""Build a scratch copy of the site whose forecast.json carries a fresh `narrowing` block, so the
narrowing-range card (flag narrowing_range, OFF) can be looked at on localhost and screenshotted.

    python scripts/preview_narrowing_card.py --out C:/Users/<you>/AppData/Local/Temp/claude/gold-rate-tracker/<date>/site
    cd <out> && python -m http.server 8765 --bind 127.0.0.1
    open http://127.0.0.1:8765/?ff=narrowing_range        (the ?ff= override works on localhost only)

The repo's own data/ is never touched: the block is written into the COPY's data/forecast.json, and
--out must be outside the repository. The block is the committed fixture
(tests/fixtures/forecast_narrowing.json) with every time shifted so issued_at is a few minutes old;
the card hides itself when issued_at is more than 3 h old, so re-run this to refresh it.

--state picks what the card shows: data (default), empty (valid block, no slot yet), or
stale (issued 4 h ago: the card must draw nothing). For the error state delete or rename the copy's
data/forecast.json and reload; for loading, throttle the network in devtools.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FIXTURE = REPO / "tests" / "fixtures" / "forecast_narrowing.json"
SERVED_FILES = (
    "index.html", "app.js", "i18n.js", "flags.js", "style.css", "service-worker.js",
    "manifest.webmanifest", "favicon.svg", "analytics.js", "how-we-know.html", "how-we-know.js",
    "how-we-know-strings.js",
)  # fmt: skip
SERVED_DIRS = ("data", "fonts", "icons")
STATES = ("data", "empty", "stale")


def _parse(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def _fmt(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_block(now: datetime, state: str = "data", fixture: Path = FIXTURE) -> dict:
    """The fixture's block with all times shifted so issued_at is 5 min old (4 h for `stale`)."""
    if state not in STATES:
        raise ValueError(f"state must be one of {STATES}, got {state!r}")
    block = json.loads(fixture.read_text(encoding="utf-8"))["narrowing"]
    age = timedelta(hours=4) if state == "stale" else timedelta(minutes=5)
    delta = (now - age) - _parse(block["issued_at"])
    for key in ("issued_at", "target_fix_at"):
        block[key] = _fmt(_parse(block[key]) + delta)
    for slot in block["slots"]:
        slot["issue_at"] = _fmt(_parse(slot["issue_at"]) + delta)
    if state == "empty":
        block["slots"] = []
        block["next_issue_at"] = _fmt(now + timedelta(minutes=90))
    return block


def make_preview(
    out: Path, state: str = "data", repo: Path = REPO, now: datetime | None = None
) -> Path:
    """Copy the served files to `out` and add the block to the copy's forecast.json."""
    out = out.resolve()
    if out == repo.resolve() or repo.resolve() in out.parents:
        raise ValueError(
            "--out must be outside the repository (the repo's data/ must stay untouched)"
        )
    if out.exists() and any(out.iterdir()):
        raise ValueError(f"{out} already exists and is not empty; pick a new directory")
    out.mkdir(parents=True, exist_ok=True)
    for name in SERVED_FILES:
        if (repo / name).is_file():
            shutil.copy2(repo / name, out / name)
    for name in SERVED_DIRS:
        if (repo / name).is_dir():
            shutil.copytree(repo / name, out / name)
    forecast_path = out / "data" / "forecast.json"
    forecast = json.loads(forecast_path.read_text(encoding="utf-8"))
    forecast["narrowing"] = build_block(
        now or datetime.now(UTC), state, repo / "tests" / "fixtures" / "forecast_narrowing.json"
    )
    forecast_path.write_text(json.dumps(forecast, indent=2) + "\n", encoding="utf-8")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--out", type=Path, required=True, help="new, empty directory outside the repo")
    ap.add_argument("--state", choices=STATES, default="data")
    args = ap.parse_args()
    try:
        out = make_preview(args.out, args.state)
    except ValueError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print(f"preview site written to {out}")
    print(f"next: cd {out} && python -m http.server 8765 --bind 127.0.0.1")
    print("then open http://127.0.0.1:8765/?ff=narrowing_range")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
