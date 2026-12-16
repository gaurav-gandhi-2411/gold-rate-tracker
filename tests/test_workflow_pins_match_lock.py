"""A package pinned inline in a workflow install is pinned to the version the lock pins (GG, 2026-12-17).

#4678 raised pyyaml to 6.0.4 in the floor and lock, while `.github/workflows/bot-pr-sweep.yml` kept
`pip install -q pyyaml==6.0.3`; its comment promised the lock's version, and nothing checked it
(fixed by hand in #4689). This test is that check.

Scope (stated, rule 85b): every `name==version` token on a `pip install` / `pip3 install` /
`python -m pip install` / `uv pip install` line in `.github/workflows/*.yml` and in `scripts/` shell,
PowerShell and Python files, quoted or not, extras stripped, names compared PEP 503-normalised. Checked:
(1) one package, one version across all those places; (2) a package that the inference lock also pins
has the lock's version. A package the lock does not have (uv, pre-commit, pip-audit) is only held to (1).
Not covered: `.pre-commit-config.yaml` (its hook pins are checked by test_required_ci_installs_pinned).
"""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCK = ROOT / "ml" / "requirements-inference.lock"
_INSTALL = re.compile(r"\b(?:python3? -m pip|pip3?|uv pip)\s+install\b(.*)")
_PIN = re.compile(r"""^["']?([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?==([^"'\s;]+)["']?$""")


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def pins_in(text: str) -> list[tuple[str, str]]:
    out = []
    for line in text.splitlines():
        m = _INSTALL.search(line.split(" #", 1)[0])
        if not m:
            continue
        for token in m.group(1).split():
            p = _PIN.match(token)
            if p:
                out.append((_norm(p.group(1)), p.group(2)))
    return out


def _sources() -> list[Path]:
    files = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
    for pattern in ("*.sh", "*.ps1", "*.py"):
        files += sorted((ROOT / "scripts").rglob(pattern))
    return files


def _all_pins() -> dict[str, dict[str, list[str]]]:
    found: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for f in _sources():
        for name, ver in pins_in(f.read_text(encoding="utf-8", errors="replace")):
            found[name][ver].append(str(f.relative_to(ROOT)).replace("\\", "/"))
    return found


def _lock() -> dict[str, str]:
    out = {}
    for line in LOCK.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?==(\S+)", line)
        if m:
            out[_norm(m.group(1))] = m.group(2)
    return out


def test_the_scan_finds_the_inline_pins_it_exists_for() -> None:
    # guards the guard: a scan that silently found nothing would pass everything below
    found = _all_pins()
    assert {"pyyaml", "cryptography", "uv", "pre-commit", "pip-audit"} <= set(found)
    assert "pyyaml" in _lock() and "cryptography" in _lock()


def test_one_package_has_one_version_everywhere_it_is_installed_inline() -> None:
    split = {n: dict(v) for n, v in _all_pins().items() if len(v) > 1}
    assert not split, f"one package pinned to different versions: {split}"


def test_an_inline_pin_of_a_locked_package_matches_the_lock() -> None:
    lock = _lock()
    drift = {
        name: {"lock": lock[name], "inline": dict(vers)}
        for name, vers in _all_pins().items()
        if name in lock and set(vers) != {lock[name]}
    }
    assert not drift, f"inline pins differ from ml/requirements-inference.lock: {drift}"


def test_the_parser_reads_the_shapes_in_use_and_ignores_the_rest() -> None:
    text = "\n".join(
        [
            "      - run: pip install -q pyyaml==6.0.3",  # the #4689 drift
            '        run: pip install -q "cryptography==50.0.2"',
            "          python -m pip install 'PyYAML[extra]==1.0' requests>=2",
            "          uv pip install --system Foo_Bar==2.0",
            "          echo pip install nothing==9  # not",  # still an install line: counted
            "          pip download skip==1.0",
            "          python -c 'x==1'",
        ]
    )
    assert pins_in(text) == [
        ("pyyaml", "6.0.3"),
        ("cryptography", "50.0.2"),
        ("pyyaml", "1.0"),
        ("foo-bar", "2.0"),
        ("nothing", "9"),
    ]
