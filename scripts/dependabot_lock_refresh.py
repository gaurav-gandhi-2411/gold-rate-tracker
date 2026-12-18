"""Refresh ml/requirements-inference.lock on a Dependabot pip PR that only raised a floor (GG, 2026-12-17).

Dependabot's pip updater edits ``ml/requirements.txt`` but does not know the ``uv pip compile`` lock,
so every floor-raising PR it opened left the lock below the new floor and failed lint (#4256, #4473
and others; each needed a hand-made replacement PR). ``.github/workflows/dependabot-lock-refresh.yml``
runs this script, from the trusted master checkout, against the PR's checkout:

1. Refuse unless the PR changes only ``ml/requirements.txt`` and the lock. Scraper dependencies
   (``scraper/``) are never handled: they keep the proof-run rule
   (scripts/check_scraper_dependency_change.py).
2. Find the packages whose requirement line the PR changed.
3. If the lock already satisfies every floor, do nothing (this is also what stops a second pass).
4. Otherwise re-run the lock's own command (pinned below and checked against the lock header) with
   ``--upgrade-package`` for each changed package only, so nothing else moves unless the resolver
   needs it, then check every floor is satisfied.

Exit 0: lock refreshed or nothing to do (the first stdout line says which). Exit 1: the refreshed
lock still breaks a floor, or the compile failed. Exit 2: the PR is out of scope (refused).
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

REQ = "ml/requirements.txt"
LOCK = "ml/requirements-inference.lock"
ALLOWED_FILES = {REQ, LOCK}
# The lock's own header command (line 2 of the lock); asserted equal before it is run.
COMPILE_ARGS = [
    "pip", "compile", REQ, "--index-strategy", "unsafe-best-match", "--output-file", LOCK,
    "--python-version", "3.12", "--python-platform", "x86_64-pc-windows-msvc",
]  # fmt: skip
HEADER_CMD = "uv " + " ".join(COMPILE_ARGS)

_LINE = re.compile(r"^([A-Za-z0-9_.\-]+)\s*(\[[^\]]*\])?\s*(.*)$")


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def requirement_lines(text: str) -> dict[str, str]:
    """Package -> its specifier text, for every requirement line (comments and options skipped)."""
    out: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        m = _LINE.match(line)
        if m:
            out[norm(m.group(1))] = re.sub(r"\s+", "", m.group(3))
    return out


def changed_packages(base_req: str, pr_req: str) -> list[str]:
    """Packages added, removed or re-specified by the PR, sorted."""
    a, b = requirement_lines(base_req), requirement_lines(pr_req)
    return sorted(p for p in a.keys() | b.keys() if a.get(p) != b.get(p))


def floors(req_text: str) -> dict[str, str]:
    out = {}
    for pkg, spec in requirement_lines(req_text).items():
        m = re.search(r">=([0-9][^,;]*)", spec)
        if m:
            out[pkg] = m.group(1)
    return out


def pins(lock_text: str) -> dict[str, str]:
    out = {}
    for line in lock_text.splitlines():
        m = re.match(r"^([A-Za-z0-9_.\-]+)==(\S+)", line)
        if m:
            out[norm(m.group(1))] = m.group(2)
    return out


def _key(v: str) -> tuple[int, ...]:
    core = re.split(r"[+\-]", v, maxsplit=1)[0]
    return tuple(int(p) for p in re.findall(r"\d+", core))


def floor_violations(req_text: str, lock_text: str) -> list[str]:
    p = pins(lock_text)
    bad = []
    for pkg, floor in sorted(floors(req_text).items()):
        if pkg not in p:
            bad.append(f"{pkg}: floor >={floor}, not in the lock")
        elif _key(p[pkg]) < _key(floor):
            bad.append(f"{pkg}: floor >={floor}, lock pins {p[pkg]}")
    return bad


# A plain requirement: name, optional extras, then version specifiers only. Anything else (a URL or
# `pkg @ git+...` direct reference, `-r`/`--index-url`/`--extra-index-url` options, environment
# markers) could make `uv pip compile` fetch or build code chosen by whoever wrote the file, so a PR
# file containing one is refused (verifier D1/D2 on #4805). master's file has none.
_PLAIN = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9_.\-]*(\[[A-Za-z0-9_,.\- ]*\])?"
    r"\s*((~=|==|!=|<=|>=|<|>)\s*[0-9][0-9A-Za-z.*+!\-]*)(\s*,\s*(~=|==|!=|<=|>=|<|>)\s*[0-9][0-9A-Za-z.*+!\-]*)*$"
)


def unsafe_lines(req_text: str) -> list[str]:
    """Non-comment lines that are not plain `name[extras] <version specifiers>` requirements."""
    out = []
    for raw in req_text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if line and not _PLAIN.match(line):
            out.append(line)
    return out


def out_of_scope(changed_files: Sequence[str]) -> list[str]:
    return sorted(f for f in changed_files if f not in ALLOWED_FILES)


def moved(old_lock: str, new_lock: str) -> list[str]:
    a, b = pins(old_lock), pins(new_lock)
    return [
        f"{k} {a.get(k, '-')} -> {b.get(k, '-')}"
        for k in sorted(a.keys() | b.keys())
        if a.get(k) != b.get(k)
    ]


# Inline `pip install pkg==X` pins in workflows and scripts, read the same way as
# tests/test_workflow_pins_match_lock.py, which fails CI when one differs from the lock. This
# workflow cannot fix them (GITHUB_TOKEN may not change workflow files), so it names them instead.
_INSTALL = re.compile(r"\b(?:python3? -m pip|pip3?|uv pip)\s+install\b(.*)")
_INLINE_PIN = re.compile(
    r"""^["']?([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?==([^"'\s;]+)["']?$"""
)


def inline_pin_drift(pr_dir: Path, lock_text: str) -> list[str]:
    """`file: pkg==inline (lock X)` for every inline pin of a locked package that differs from it."""
    locked = pins(lock_text)
    files = sorted((pr_dir / ".github" / "workflows").glob("*.yml"))
    for pattern in ("*.sh", "*.ps1", "*.py"):
        files += sorted((pr_dir / "scripts").rglob(pattern))
    out = []
    for f in files:
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            m = _INSTALL.search(line.split(" #", 1)[0])
            if not m:
                continue
            for token in m.group(1).split():
                p = _INLINE_PIN.match(token)
                if p and norm(p.group(1)) in locked and locked[norm(p.group(1))] != p.group(2):
                    rel = f.relative_to(pr_dir).as_posix()
                    out.append(
                        f"{rel}: {norm(p.group(1))}=={p.group(2)} (lock {locked[norm(p.group(1))]})"
                    )
    return sorted(set(out))


Runner = Callable[[list[str], Path], None]


def _run(cmd: list[str], cwd: Path) -> None:
    # uv echoes the whole lock on stdout; captured so this script's first stdout line stays the
    # verdict the workflow reads (REFRESHED / NOTHING TO DO / ...). Shown only when the compile fails.
    done = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=900)
    if done.returncode != 0:
        print(done.stdout[-4000:])
        print(done.stderr[-4000:])
        done.check_returncode()


def refresh(
    pr_dir: Path, base_req: str, changed_files: Sequence[str], uv: str, run: Runner = _run
) -> int:
    bad_files = out_of_scope(changed_files)
    if bad_files:
        print(f"REFUSED: the PR changes files outside {sorted(ALLOWED_FILES)}: {bad_files}")
        return 2
    req_text = (pr_dir / REQ).read_text(encoding="utf-8")
    bad_lines = unsafe_lines(req_text)
    if bad_lines:
        print(f"REFUSED: {REQ} has lines that are not plain version requirements: {bad_lines}")
        return 2
    lock_path = pr_dir / LOCK
    old_lock = lock_path.read_text(encoding="utf-8")
    pkgs = changed_packages(base_req, req_text)
    if not pkgs:
        print("NOTHING TO DO: no requirement line changed")
        return 0
    if not floor_violations(req_text, old_lock):
        print(f"NOTHING TO DO: the lock already satisfies every floor (changed: {', '.join(pkgs)})")
        return 0
    header = old_lock.splitlines()[1].lstrip("#").strip() if len(old_lock.splitlines()) > 1 else ""
    if header != HEADER_CMD:
        print(f"FAILED: lock header command changed; expected {HEADER_CMD!r}, found {header!r}")
        return 1
    cmd = [uv, *COMPILE_ARGS]
    for p in pkgs:
        cmd += ["--upgrade-package", p]
    try:
        run(cmd, pr_dir)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        print(f"FAILED: uv pip compile: {exc}")
        return 1
    new_lock = lock_path.read_text(encoding="utf-8")
    still = floor_violations(req_text, new_lock)
    if still:
        print("FAILED: the refreshed lock still breaks a floor: " + "; ".join(still))
        return 1
    changes = moved(old_lock, new_lock)
    print(f"REFRESHED: upgraded {', '.join(pkgs)}; {len(changes)} pin(s) moved")
    for c in changes:
        print(f"  {c}")
    drift = inline_pin_drift(pr_dir, new_lock)
    if drift:
        # still exit 0: the lock commit is right and is pushed; the workflow then fails the run on
        # this line so the hand fix is visible (#4474, 2026-12-18: a migration workflow pinned 50.0.2)
        print("NEEDS HAND FIX: inline pins differ from the refreshed lock: " + "; ".join(drift))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--pr-dir", required=True, type=Path, help="checkout of the PR head")
    ap.add_argument("--base-req", required=True, type=Path, help="master's ml/requirements.txt")
    ap.add_argument("--changed-files", required=True, type=Path, help="one PR file path per line")
    ap.add_argument("--uv", default="uv")
    a = ap.parse_args(argv)
    files = [
        ln.strip() for ln in a.changed_files.read_text(encoding="utf-8").splitlines() if ln.strip()
    ]
    if (
        not files
    ):  # fail closed: an empty list means the diff could not be read, not "nothing changed"
        print("FAILED: empty changed-file list")
        return 1
    return refresh(a.pr_dir, a.base_req.read_text(encoding="utf-8"), files, a.uv)


if __name__ == "__main__":
    sys.exit(main())
