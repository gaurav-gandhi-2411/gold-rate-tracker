"""Every browser test refuses outside hosts, so a slow CDN cannot fail it.

On 2026-12-30 tests/test_page_v2_headless.js timed out on a data pull request (run 52686752879): it waited for the
network to go quiet while the page's Chart.js or Sentry CDN had not answered. Stalling either host reproduces it.
"""

from __future__ import annotations

import re
from pathlib import Path

TESTS = Path(__file__).resolve().parent
LIVE = {"smoke_render_live.js"}  # opens the live site on purpose


def test_every_browser_test_refuses_outside_hosts() -> None:
    launching = {
        p.name: p.read_text(encoding="utf-8")
        for p in TESTS.glob("*.js")
        if "chromium.launch(" in p.read_text(encoding="utf-8") and p.name not in LIVE
    }
    assert "test_page_v2_headless.js" in launching and len(launching) >= 18
    for name, text in launching.items():
        for call in re.findall(r"chromium\.launch\(([^)]*)\)", text):
            args = re.search(r"args: (\w+)", call)
            assert args, f"{name}: chromium.launch({call}) lets outside hosts through"
            value = args[1]
            blocked = value == "LOCAL_ONLY_ARGS" or re.search(
                rf"const {value} = \[[^\]]*(MAP \* ~NOTFOUND|LOCAL_ONLY_ARGS)", text
            )
            assert blocked, f"{name}: {value} does not refuse outside hosts"
