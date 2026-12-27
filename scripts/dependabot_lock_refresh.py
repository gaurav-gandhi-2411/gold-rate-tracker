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

A branch cut before master last changed the requirements, the lock or an inline pin is stale, and a
refresh there would test old files. It is then REBUILT (GG, 2026-12-27; it used to ask Dependabot to
rebase, which Dependabot ignored): the PR's own raised floors are put into master's current
requirements, and master's lock is refreshed for them. The workflow commits that as a merge of master.
Anything but a plain raise of a floor master still has is left alone and listed for a rebuild by hand.

Exit 0: refreshed, rebuilt or nothing to do (the first stdout line says which). Exit 1: the new lock
still breaks a floor, or the compile failed. Exit 2: the PR is out of scope (refused). Exit 3: BY HAND.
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


def _pin_scan_files(root: Path) -> list[Path]:
    files = sorted((root / ".github" / "workflows").glob("*.yml"))
    for pattern in ("*.sh", "*.ps1", "*.py"):
        files += sorted((root / "scripts").rglob(pattern))
    return files


def _inline_pins(f: Path) -> list[tuple[str, str]]:
    """(package, version) for every `pip install pkg==X` style pin in one file."""
    out = []
    for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
        m = _INSTALL.search(line.split(" #", 1)[0])
        if not m:
            continue
        for token in m.group(1).split():
            p = _INLINE_PIN.match(token)
            if p:
                out.append((norm(p.group(1)), p.group(2)))
    return out


def inline_pin_drift(pr_dir: Path, lock_text: str) -> list[str]:
    """`file: pkg==inline (lock X)` for every inline pin of a locked package that differs from it."""
    locked = pins(lock_text)
    out = []
    for f in _pin_scan_files(pr_dir):
        for name, ver in _inline_pins(f):
            if name in locked and locked[name] != ver:
                out.append(
                    f"{f.relative_to(pr_dir).as_posix()}: {name}=={ver} (lock {locked[name]})"
                )
    return sorted(set(out))


TRUNCATED = "__TRUNCATED__"


def stale_paths(base_dir: Path, master_changed: Sequence[str]) -> list[str]:
    """Paths master changed since the PR branch was cut that this refresh depends on.

    The refresh compiles the lock on the PR branch and the workflow then runs lint there, so both
    test the branch as it is, not the merge. When master has since changed the requirements, the
    lock, or a file holding an inline pin, the branch is stale: #4475 (2026-12-18), cut before
    #4790 and #4474, had cryptography and soupsieve "upgraded" by this script and an inline pin
    flagged that master had already fixed. A truncated list (the compare API's 300-file cap)
    counts as stale: it cannot be read in full.
    """
    if TRUNCATED in master_changed:
        return [TRUNCATED]
    locked = pins((base_dir / LOCK).read_text(encoding="utf-8"))
    scan = {f.relative_to(base_dir).as_posix() for f in _pin_scan_files(base_dir)}
    out = []
    for p in master_changed:
        if p in ALLOWED_FILES or (
            p in scan and any(name in locked for name, _ in _inline_pins(base_dir / p))
        ):
            out.append(p)
    return sorted(set(out))


def rebuilt_requirements(merge_base_req: str, pr_req: str, master_req: str) -> str:
    """master's requirements with the floors this PR itself raised. ``ValueError`` says why not.

    What the PR changed is read against the merge base, never against master: master's own newer floors
    are not the PR's. Every other line, comment included, stays exactly as master has it."""
    pkgs = changed_packages(merge_base_req, pr_req)
    if not pkgs:
        raise ValueError("the PR changes no requirement line")
    before, theirs, master = (floors(t) for t in (merge_base_req, pr_req, master_req))
    specs, now = requirement_lines(pr_req), requirement_lines(master_req)
    lines = master_req.splitlines(keepends=True)
    for p in pkgs:
        if p not in before or p not in theirs or p not in master:
            raise ValueError(f"{p}: not a plain change of a floor that master still has")
        if specs[p] != f">={theirs[p]}" or now[p] != f">={master[p]}":
            raise ValueError(f"{p}: the line is more than one floor ({specs[p]}; master {now[p]})")
        if _key(theirs[p]) <= _key(master[p]):
            raise ValueError(
                f"{p}: master already asks for >={master[p]}, this PR for >={theirs[p]}"
            )
        at = [i for i, ln in enumerate(lines) if list(requirement_lines(ln)) == [p]]
        if len(at) != 1 or lines[at[0]].count(master[p]) != 1:
            raise ValueError(f"{p}: its line in master could not be changed safely")
        lines[at[0]] = lines[at[0]].replace(master[p], theirs[p])
    return "".join(lines)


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
    pr_dir: Path,
    base_req: str,
    changed_files: Sequence[str],
    uv: str,
    run: Runner = _run,
    stale: Sequence[str] = (),
    merge_base_req: str = "",
    base_dir: Path | None = None,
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
    if stale:
        # Before changed_packages below: on a stale branch the diff against master also carries
        # master's own newer floors, so the "changed" list would be wrong.
        why = f"master changed {', '.join(stale)} since this branch was cut"
        try:
            if base_dir is None or unsafe_lines(merge_base_req):
                raise ValueError("the branch's starting point could not be read")
            req_text = rebuilt_requirements(merge_base_req, req_text, base_req)
        except ValueError as exc:
            print(f"BY HAND: {why}, and this PR cannot be rebuilt automatically: {exc}")
            return 3
        (pr_dir / REQ).write_text(req_text, encoding="utf-8", newline="\n")
        (pr_dir / LOCK).write_text(
            (base_dir / LOCK).read_text(encoding="utf-8"), encoding="utf-8", newline="\n"
        )
    # the tree the lock ends up in: master's when rebuilt, else the PR's own
    tree = base_dir if stale and base_dir is not None else pr_dir
    done = "REBUILT on master" if stale else "REFRESHED"
    lock_path = pr_dir / LOCK
    old_lock = lock_path.read_text(encoding="utf-8")
    pkgs = changed_packages(base_req, req_text)
    if not pkgs:
        print("NOTHING TO DO: no requirement line changed")
        return 0
    if not floor_violations(req_text, old_lock) and not stale:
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
    print(f"{done}: upgraded {', '.join(pkgs)}; {len(changes)} pin(s) moved")
    for c in changes:
        print(f"  {c}")
    drift = inline_pin_drift(tree, new_lock)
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
    ap.add_argument("--base-dir", required=True, type=Path, help="checkout of master")
    ap.add_argument(
        "--master-changed",
        required=True,
        type=Path,
        help=f"paths master changed since the PR's merge base, one per line; '{TRUNCATED}' if cut",
    )
    ap.add_argument(
        "--merge-base-req",
        required=True,
        type=Path,
        help="ml/requirements.txt at the commit the PR branch was cut from",
    )
    a = ap.parse_args(argv)
    files = [
        ln.strip() for ln in a.changed_files.read_text(encoding="utf-8").splitlines() if ln.strip()
    ]
    if (
        not files
    ):  # fail closed: an empty list means the diff could not be read, not "nothing changed"
        print("FAILED: empty changed-file list")
        return 1
    # An empty master list is legitimate (master changed nothing since the branch was cut); the
    # workflow's `set -e` stops before this when the compare API call itself fails.
    master_changed = [
        ln.strip() for ln in a.master_changed.read_text(encoding="utf-8").splitlines() if ln.strip()
    ]
    stale = stale_paths(a.base_dir, master_changed)
    return refresh(
        a.pr_dir,
        a.base_req.read_text(encoding="utf-8"),
        files,
        a.uv,
        stale=stale,
        merge_base_req=a.merge_base_req.read_text(encoding="utf-8"),
        base_dir=a.base_dir,
    )


if __name__ == "__main__":
    sys.exit(main())
