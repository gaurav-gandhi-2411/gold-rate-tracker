"""lint.yml exempts two advisories from pip-audit because the faulty part is not used. Keep that true."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# advisory: what our code must not do while it is exempted
UNUSED = {
    "CVE-2026-92786": r"model_file\s*=|model_str\s*=|model_from_string|init_model\s*=",
    "CVE-2026-137940": r"ImageMath",
}


def test_each_exempted_advisory_is_for_something_we_do_not_use():
    flow = (ROOT / ".github/workflows/lint.yml").read_text(encoding="utf-8")
    assert set(re.findall(r"--ignore-vuln (\S+)", flow)) == set(UNUSED)
    files = [*(ROOT / "ml").rglob("*.py"), *(ROOT / "scripts").glob("*.py")]
    assert len(files) > 100
    for advisory, pattern in UNUSED.items():
        users = [f.name for f in files if re.search(pattern, f.read_text(encoding="utf-8"))]
        assert not users, f"{advisory} is exempted, but {users} use the faulty part"
