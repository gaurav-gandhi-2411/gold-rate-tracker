"""Read and write encrypted shadow-record files on the orphan branch ``shadow-data`` (ADR 085).

The ADR 085 record is kept off master on purpose: it is written once a day by its own workflow, and a bot PR per run
would be noise on the data-sync path. The workflow gets the files with ``get`` before the writer runs and stores them
with ``put`` afterwards:

    python scripts/shadow_data_branch.py get --repo OWNER/REPO --root . data/encrypted/data/adr085_shadow.json.enc ...
    python scripts/shadow_data_branch.py put --repo OWNER/REPO --root . --message "..." data/encrypted/...

Only paths under ``data/encrypted/`` (ciphertext and manifest entries, ADR 060) are ever written; a plaintext path is
refused. ``put`` makes ONE commit holding every file (blobs, tree, commit, then a fast-forward ref update, never a
force), so a reader can never see a ciphertext without its manifest entry. If the branch does not exist yet it is
created as an orphan (no parents). It never touches master and opens no pull request. Nothing printed contains file
content.

Stdlib only: runs on the runner's own python3 with the job token in GH_TOKEN.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

BRANCH = "shadow-data"
ALLOWED_PREFIX = "data/encrypted/"
MAX_TRIES = 3
GH_CALL_TIMEOUT_S = 60.0

GhFn = Callable[..., tuple[int, str, str]]


class BranchError(RuntimeError):
    """A read or write of the data branch failed; the caller must not guess."""


def run_gh(
    args: list[str], stdin: str | None = None, timeout: float = GH_CALL_TIMEOUT_S
) -> tuple[int, str, str]:
    """Run `gh api ...` and return (returncode, stdout, stderr); a missing gh is rc 127."""
    try:
        proc = subprocess.run(
            ["gh", "api", *args],
            env=dict(os.environ),
            input=stdin,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, "", f"could not run gh ({type(exc).__name__})"
    return proc.returncode, proc.stdout, proc.stderr


def _is_missing(stderr: str) -> bool:
    return "HTTP 404" in stderr


def _json(out: str, what: str) -> dict:
    try:
        data = json.loads(out)
    except ValueError as exc:
        raise BranchError(f"{what} returned unreadable JSON") from exc
    if not isinstance(data, dict):
        raise BranchError(f"{what} returned an unexpected shape")
    return data


def get_file(repo: str, path: str, gh: GhFn = run_gh) -> bytes | None:
    """The bytes of ``path`` on the data branch, or None if the branch or the file is not there yet."""
    rc, out, err = gh([f"repos/{repo}/contents/{path}?ref={BRANCH}"], None)
    if rc != 0:
        if _is_missing(err):
            return None
        raise BranchError(f"read failed: {err.strip()[:200]}")
    meta = _json(out, "read")
    try:
        if meta.get("encoding") == "base64" and meta.get("content"):
            return base64.b64decode(meta["content"])
        sha = str(meta["sha"])  # over 1 MB the contents API sends no content: ask for the blob
    except (KeyError, ValueError) as exc:
        raise BranchError("read returned an unreadable response") from exc
    rc, out, err = gh([f"repos/{repo}/git/blobs/{sha}"], None)
    if rc != 0:
        raise BranchError(f"blob read failed: {err.strip()[:200]}")
    blob = _json(out, "blob read")
    try:
        return base64.b64decode(blob["content"])
    except (KeyError, ValueError) as exc:
        raise BranchError("blob read returned an unreadable response") from exc


def _post(repo: str, kind: str, payload: dict, gh: GhFn) -> dict:
    rc, out, err = gh(
        ["-X", "POST", f"repos/{repo}/git/{kind}", "--input", "-"], json.dumps(payload)
    )
    if rc != 0:
        raise BranchError(f"{kind} failed: {err.strip()[:200]}")
    return _json(out, kind)


def _head(repo: str, gh: GhFn) -> str | None:
    rc, out, err = gh([f"repos/{repo}/git/ref/heads/{BRANCH}"], None)
    if rc != 0:
        if _is_missing(err):
            return None
        raise BranchError(f"branch check failed: {err.strip()[:200]}")
    try:
        return str(_json(out, "ref")["object"]["sha"])
    except (KeyError, TypeError) as exc:
        raise BranchError("ref returned an unreadable response") from exc


def put_files(
    repo: str,
    files: dict[str, bytes],
    message: str,
    gh: GhFn = run_gh,
    sleep: Callable[[float], None] = time.sleep,
    require_absent: bool = False,
) -> None:
    """Commit ``files`` (repo path -> bytes) to the data branch as one commit; raises on failure.

    Only ciphertext paths are accepted. A rejected (non-fast-forward) ref update is retried from a fresh head.
    ``require_absent`` (a record get never read): every attempt re-reads the full tree of the head it builds
    on and refuses if any of the paths is there, so a record stored by another writer between the status
    check and an attempt (or between retries) is never overwritten."""
    bad = [p for p in files if not p.startswith(ALLOWED_PREFIX) or ".." in p.split("/")]
    if bad or not files:
        raise BranchError(f"refusing to write: only paths under {ALLOWED_PREFIX} are allowed")
    last = "no attempt made"
    for attempt in range(1, MAX_TRIES + 1):
        head = _head(repo, gh)
        base_tree = None
        if head is not None and require_absent:
            found = sorted(set(files) & tree_paths(repo, head, gh))
            if found:
                raise BranchError(f"refusing to write: {found} appeared on the branch since get")
        if head is not None:
            rc, out, err = gh([f"repos/{repo}/git/commits/{head}"], None)
            if rc != 0:
                raise BranchError(f"commit read failed: {err.strip()[:200]}")
            base_tree = str(_json(out, "commit read")["tree"]["sha"])
        tree_items = []
        for path, data in sorted(files.items()):
            blob = _post(
                repo,
                "blobs",
                {"content": base64.b64encode(data).decode("ascii"), "encoding": "base64"},
                gh,
            )
            tree_items.append({"path": path, "mode": "100644", "type": "blob", "sha": blob["sha"]})
        tree_payload: dict = {"tree": tree_items}
        if base_tree is not None:
            tree_payload["base_tree"] = base_tree
        tree = _post(repo, "trees", tree_payload, gh)
        commit = _post(
            repo,
            "commits",
            {
                "message": message,
                "tree": tree["sha"],
                "parents": [head] if head is not None else [],
            },
            gh,
        )
        if head is None:
            args = ["-X", "POST", f"repos/{repo}/git/refs", "--input", "-"]
            ref = {"ref": f"refs/heads/{BRANCH}", "sha": commit["sha"]}
        else:
            args = ["-X", "PATCH", f"repos/{repo}/git/refs/heads/{BRANCH}", "--input", "-"]
            ref = {"sha": commit["sha"], "force": False}  # never a force update
        rc, _, err = gh(args, json.dumps(ref))
        if rc == 0:
            return
        last = err.strip()[:200]
        if attempt < MAX_TRIES:
            sleep(float(attempt))
    raise BranchError(f"gave up after {MAX_TRIES} tries: {last}")


def tree_paths(repo: str, head: str, gh: GhFn) -> set[str]:
    """Every file path in the full tree of commit ``head``; raises if the listing is truncated or unreadable.

    A truncated listing cannot prove a path is absent, so it is an error, never a partial answer."""
    rc, out, err = gh([f"repos/{repo}/git/commits/{head}"], None)
    if rc != 0:
        raise BranchError(f"commit read failed: {err.strip()[:200]}")
    try:
        tree_sha = str(_json(out, "commit read")["tree"]["sha"])
    except (KeyError, TypeError) as exc:
        raise BranchError("commit read returned an unreadable response") from exc
    rc, out, err = gh([f"repos/{repo}/git/trees/{tree_sha}?recursive=1"], None)
    if rc != 0:
        raise BranchError(f"tree read failed: {err.strip()[:200]}")
    tree = _json(out, "tree read")
    if tree.get("truncated") is not False:
        raise BranchError("tree listing is truncated or unreadable: cannot prove a path is absent")
    items = tree.get("tree")
    if not isinstance(items, list):
        raise BranchError("tree read returned an unreadable response")
    try:
        return {str(item["path"]) for item in items}
    except (KeyError, TypeError) as exc:
        raise BranchError("tree read returned an unreadable response") from exc


PRESENT = "present"
ABSENT_NO_BRANCH = "absent-no-branch"
ABSENT_BRANCH_EXISTS = "absent-branch-exists"  # old status files only: put always refuses it
ABSENT_NEW_RECORD = "absent-new-record"


def check_path(path: str) -> None:
    """Only ciphertext paths, never a traversal, for both get (where it is written) and put."""
    if not path.startswith(ALLOWED_PREFIX) or ".." in path.replace("\\", "/").split("/"):
        raise BranchError(f"refusing path {path!r}: only paths under {ALLOWED_PREFIX} are allowed")


def check_status(status_file: Path, repo: str, gh: GhFn, paths: list[str] | None = None) -> str:
    """Refuse a put that could overwrite a stored record the earlier get never saw.

    ``present``: the record was read, writing the update is expected. ``absent-no-branch``: the branch did not
    exist at get time; allowed only if it still does not. ``absent-new-record``: the branch existed and its full
    tree held none of the paths at get time; allowed only if a fresh full tree of the CURRENT head still holds
    none of ``paths``. ``absent-branch-exists`` (old status files: a 404 that was never cross-checked, which is
    also what a spurious 404 looks like) is always refused. A missing or unknown status is refused."""
    try:
        status = status_file.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise BranchError("refusing to write: no status file from get") from exc
    if status == PRESENT:
        return status
    if status == ABSENT_NO_BRANCH:
        if _head(repo, gh) is not None:
            raise BranchError("refusing to write: the branch appeared since get saw none")
        return status
    if status == ABSENT_NEW_RECORD and paths:
        head = _head(repo, gh)
        if head is None:
            raise BranchError("refusing to write: the branch vanished since get saw it")
        found = sorted(set(paths) & tree_paths(repo, head, gh))
        if found:
            raise BranchError(f"refusing to write: {found} appeared on the branch since get")
        return status
    raise BranchError(
        f"refusing to write: get saw status {status!r} (the branch exists but the record was not read)"
    )


def main(argv: list[str] | None = None, gh: GhFn = run_gh) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("get")
    p = sub.add_parser("put")
    for s in (g, p):
        s.add_argument("--repo", required=True)
        s.add_argument("--root", type=Path, default=Path("."))
        s.add_argument(
            "--status-file",
            type=Path,
            required=True,
            help="written by get, required by put: what get saw (see check_status)",
        )
        s.add_argument("paths", nargs="+")
    p.add_argument("--message", required=True)
    args = ap.parse_args(argv)
    try:
        for path in args.paths:
            check_path(path)
        if args.cmd == "get":
            got = {path: get_file(args.repo, path, gh) for path in args.paths}
            present = [path for path, data in got.items() if data is not None]
            if not present:
                head = _head(args.repo, gh)
                status = ABSENT_NO_BRANCH
                if head is not None:
                    # Every 404 must be cross-checked against the full tree: a spurious 404 for a stored record
                    # would otherwise let put overwrite it.
                    found = sorted(set(args.paths) & tree_paths(args.repo, head, gh))
                    if found:
                        print(
                            f"shadow-data: ERROR: read said not found but the branch tree holds {found}",
                            file=sys.stderr,
                        )
                        return 1
                    status = ABSENT_NEW_RECORD
                args.status_file.parent.mkdir(parents=True, exist_ok=True)
                args.status_file.write_text(status + "\n", encoding="utf-8")
                print(f"shadow-data: nothing stored yet ({status}); starting empty")
                return 0
            if len(present) != len(got):  # some read, some 404: inconsistent pair, never guess
                print(
                    "shadow-data: ERROR: only some of the files exist on the branch",
                    file=sys.stderr,
                )
                return 1
            for path, data in got.items():
                dest = args.root / path
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)  # type: ignore[arg-type]  # present: no None here
            args.status_file.parent.mkdir(parents=True, exist_ok=True)
            args.status_file.write_text(PRESENT + "\n", encoding="utf-8")
            print(f"shadow-data: fetched {len(got)} file(s)")
            return 0
        status = check_status(args.status_file, args.repo, gh, args.paths)
        files = {path: (args.root / path).read_bytes() for path in args.paths}
        # Only an update of a record get actually read may replace it; any other write must find it absent
        # on every attempt (a branch created by another writer since an absent-no-branch get included).
        put_files(args.repo, files, args.message, gh, require_absent=status != PRESENT)
        print(f"shadow-data: stored {len(files)} file(s)")
        return 0
    except (BranchError, OSError) as exc:
        print(f"shadow-data: ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
