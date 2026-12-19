"""scripts/shadow_data_branch.py: reading and writing encrypted files on the orphan branch shadow-data, with a fake
`gh api` (same idea as tests/test_ops_log.py). No network."""

from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import shadow_data_branch as sdb

REPO = "owner/repo"
ENC = "data/encrypted/data/adr085_shadow.json.enc"
META = "data/encrypted/data/adr085_shadow.json.sha256.json"
ENC_B = "data/encrypted/data/second_record.json.enc"
META_B = "data/encrypted/data/second_record.json.sha256.json"
OTHER = "data/encrypted/data/other.json.enc"
OMIT = object()


class FakeGh:
    """A tiny stateful stand-in for the git data API on one branch."""

    def __init__(
        self,
        files: dict[str, bytes] | None = None,
        has_branch: bool = False,
        patch_failures: int = 0,
        big: bool = False,
        truncated: object = False,  # OMIT drops the key from the tree response
        hide_contents: bool = False,
        on_patch_fail: object = None,  # called on each failed ref update (another writer acting meanwhile)
    ) -> None:
        self.on_patch_fail = on_patch_fail
        self.files = dict(files or {})
        self.head: str | None = "head0" if has_branch or files else None
        self.patch_failures = patch_failures
        self.big = big
        self.truncated = truncated
        self.hide_contents = (
            hide_contents  # contents API 404s for files that ARE in the tree (spurious 404)
        )
        self.tree_bases: list[str | None] = []
        self.calls: list[list[str]] = []
        self.blobs: dict[str, bytes] = {}
        self.commits: dict[str, dict] = {}
        self.trees: dict[str, list] = {}
        self.n = 0
        self.refs_patched: list[dict] = []

    def _id(self, prefix: str) -> str:
        self.n += 1
        return f"{prefix}{self.n}"

    def __call__(
        self, args: list[str], stdin: str | None = None, timeout: float = 60.0
    ) -> tuple[int, str, str]:
        self.calls.append(list(args))
        payload = json.loads(stdin) if stdin else None
        method = args[1] if args[0] == "-X" else "GET"
        path = args[2] if args[0] == "-X" else args[0]
        tail = path.split(f"repos/{REPO}/", 1)[1]
        miss = (1, "", "gh: Not Found (HTTP 404)")
        if method == "GET" and tail.startswith("contents/"):
            p = tail[len("contents/") :].split("?")[0]
            if self.head is None or self.hide_contents or p not in self.files:
                return miss
            data = self.files[p]
            sha = self._id("blob")
            self.blobs[sha] = data
            body = {"sha": sha, "encoding": "none" if self.big else "base64"}
            body["content"] = "" if self.big else base64.b64encode(data).decode()
            return 0, json.dumps(body), ""
        if method == "GET" and tail.startswith("git/blobs/"):
            return 0, json.dumps({"content": base64.b64encode(self.blobs[tail[10:]]).decode()}), ""
        if method == "GET" and tail == "git/ref/heads/shadow-data":
            return (0, json.dumps({"object": {"sha": self.head}}), "") if self.head else miss
        if method == "GET" and tail.startswith("git/commits/"):
            return 0, json.dumps({"tree": {"sha": "tree-of-" + tail[12:]}}), ""
        if method == "GET" and tail.startswith("git/trees/"):
            # the listing must be the tree of the CURRENT head's commit, never the branch name or a stale sha
            assert tail == f"git/trees/tree-of-{self.head}?recursive=1", tail
            items = [{"path": p, "type": "blob"} for p in sorted(self.files)]
            body: dict = {"tree": items}
            if self.truncated is not OMIT:
                body["truncated"] = self.truncated
            return 0, json.dumps(body), ""
        if method == "POST" and tail == "git/blobs":
            sha = self._id("blob")
            self.blobs[sha] = base64.b64decode(payload["content"])
            return 0, json.dumps({"sha": sha}), ""
        if method == "POST" and tail == "git/trees":
            sha = self._id("tree")
            self.trees[sha] = payload["tree"]
            self.tree_bases.append(payload.get("base_tree"))
            return 0, json.dumps({"sha": sha}), ""
        if method == "POST" and tail == "git/commits":
            sha = self._id("commit")
            self.commits[sha] = payload
            return 0, json.dumps({"sha": sha}), ""
        if (method, tail) == ("POST", "git/refs") or (
            method == "PATCH" and tail == "git/refs/heads/shadow-data"
        ):
            if method == "PATCH":
                self.refs_patched.append(payload)
                if self.patch_failures:
                    self.patch_failures -= 1
                    if callable(self.on_patch_fail):
                        self.on_patch_fail(self)
                    return 1, "", "gh: Update is not a fast forward (HTTP 422)"
            else:
                assert payload["ref"] == "refs/heads/shadow-data"
            commit = self.commits[payload["sha"]]
            tree = self.trees[commit["tree"]]
            for item in tree:
                self.files[item["path"]] = self.blobs[item["sha"]]
            self.head = payload["sha"]
            return 0, "{}", ""
        raise AssertionError(f"unexpected call {args}")


def _no_sleep(_s: float) -> None:
    return None


def test_get_returns_none_when_the_branch_or_the_file_is_not_there() -> None:
    assert sdb.get_file(REPO, ENC, FakeGh()) is None
    assert sdb.get_file(REPO, ENC, FakeGh(has_branch=True)) is None


def test_get_returns_the_bytes_and_falls_back_to_the_blob_for_a_big_file() -> None:
    data = bytes(range(256))
    assert sdb.get_file(REPO, ENC, FakeGh({ENC: data})) == data
    assert sdb.get_file(REPO, ENC, FakeGh({ENC: data}, big=True)) == data


def test_get_raises_on_any_error_other_than_not_found() -> None:
    def broken(_a, _s=None, timeout=60.0):
        return 1, "", "gh: Server Error (HTTP 500)"

    with pytest.raises(sdb.BranchError):
        sdb.get_file(REPO, ENC, broken)


def test_put_creates_the_orphan_branch_with_no_parent() -> None:
    gh = FakeGh()
    sdb.put_files(REPO, {ENC: b"cipher", META: b"{}"}, "msg", gh, _no_sleep)
    assert gh.files == {ENC: b"cipher", META: b"{}"} and gh.head is not None
    commit = gh.commits[gh.head]
    assert commit["parents"] == [] and commit["message"] == "msg"
    assert any(c[:3] == ["-X", "POST", f"repos/{REPO}/git/refs"] for c in gh.calls)


def test_put_on_an_existing_branch_adds_one_commit_on_top_and_never_forces() -> None:
    gh = FakeGh({ENC: b"old", META: b"{}"})
    sdb.put_files(REPO, {ENC: b"new", META: b"{1}"}, "msg", gh, _no_sleep)
    assert gh.files[ENC] == b"new" and gh.files[META] == b"{1}"
    assert gh.commits[gh.head]["parents"] == ["head0"]
    tree_calls = [c for c in gh.calls if c[2:3] == [f"repos/{REPO}/git/trees"]]
    assert len(tree_calls) == 1
    assert gh.refs_patched == [{"sha": gh.head, "force": False}]


def test_a_rejected_update_is_retried_from_a_fresh_head_and_then_given_up() -> None:
    gh = FakeGh({ENC: b"old"}, patch_failures=1)
    sdb.put_files(REPO, {ENC: b"new"}, "msg", gh, _no_sleep)
    assert gh.files[ENC] == b"new" and len(gh.refs_patched) == 2
    stuck = FakeGh({ENC: b"old"}, patch_failures=99)
    with pytest.raises(sdb.BranchError, match="gave up"):
        sdb.put_files(REPO, {ENC: b"new"}, "msg", stuck, _no_sleep)
    assert stuck.files[ENC] == b"old" and len(stuck.refs_patched) == sdb.MAX_TRIES


@pytest.mark.parametrize(
    "path",
    ["data/adr085_shadow.json", "ml/shadow_085.py", "data/encrypted/../ibja.json", "README.md"],
)
def test_put_refuses_anything_but_ciphertext_paths(path: str) -> None:
    gh = FakeGh()
    with pytest.raises(sdb.BranchError, match="refusing"):
        sdb.put_files(REPO, {path: b"x"}, "msg", gh, _no_sleep)
    assert gh.calls == []  # nothing was sent


def test_every_call_names_only_the_data_branch_never_master_or_a_pull_request() -> None:
    gh = FakeGh({ENC: b"old"})
    sdb.put_files(REPO, {ENC: b"new"}, "msg", gh, _no_sleep)
    sdb.get_file(REPO, ENC, gh)
    text = json.dumps(gh.calls)
    assert "master" not in text and "main" not in text and "pulls" not in text
    assert sdb.BRANCH == "shadow-data"


def _argv(cmd: str, root: Path, status: Path, *rest: str) -> list[str]:
    return [cmd, "--repo", REPO, "--root", str(root), "--status-file", str(status), *rest]


def test_cli_get_writes_files_only_when_all_exist_and_records_what_it_saw(tmp_path: Path) -> None:
    st = tmp_path / "status"
    both = FakeGh({ENC: b"cipher", META: b"{}"})
    assert sdb.main(_argv("get", tmp_path, st, ENC, META), both) == 0
    assert (tmp_path / ENC).read_bytes() == b"cipher" and (tmp_path / META).read_bytes() == b"{}"
    assert st.read_text(encoding="utf-8").strip() == sdb.PRESENT
    empty = tmp_path / "empty"
    assert sdb.main(_argv("get", empty, st, ENC, META), FakeGh()) == 0
    assert not empty.exists()  # a first run starts empty
    assert st.read_text(encoding="utf-8").strip() == sdb.ABSENT_NO_BRANCH
    assert sdb.main(_argv("get", empty, st, ENC, META), FakeGh(has_branch=True)) == 0
    assert st.read_text(encoding="utf-8").strip() == sdb.ABSENT_NEW_RECORD
    partial = tmp_path / "partial"
    assert sdb.main(_argv("get", partial, st, ENC, META), FakeGh({ENC: b"x"})) == 1
    assert not partial.exists()


@pytest.mark.parametrize(
    "path",
    ["data/adr085_shadow.json", "data/encrypted/../../evil", "/etc/passwd", "../data/encrypted/x"],
)
def test_get_refuses_an_output_path_outside_data_encrypted(tmp_path: Path, path: str) -> None:
    gh = FakeGh({ENC: b"cipher"})
    assert sdb.main(_argv("get", tmp_path, tmp_path / "st", path), gh) == 1
    assert gh.calls == [] and not (tmp_path / "st").exists()


def _prepared(
    tmp_path: Path,
    files: tuple[tuple[str, bytes], ...] = ((ENC, b"SECRET-CIPHERTEXT"), (META, b"{}")),
) -> None:
    for p, b in files:
        (tmp_path / p).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / p).write_bytes(b)


def test_cli_put_reads_the_files_and_prints_no_content(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _prepared(tmp_path)
    st = tmp_path / "status"
    st.write_text("present\n", encoding="utf-8")
    gh = FakeGh({ENC: b"old", META: b"{}"})
    rc = sdb.main(_argv("put", tmp_path, st, "--message", "m", ENC, META), gh)
    assert rc == 0 and gh.files[ENC] == b"SECRET-CIPHERTEXT"
    out = capsys.readouterr()
    assert "SECRET" not in out.out + out.err
    assert sdb.main(_argv("put", tmp_path, st, "--message", "m", "data/x"), gh) == 1


def test_put_on_a_first_run_creates_the_branch(tmp_path: Path) -> None:
    _prepared(tmp_path)
    st = tmp_path / "status"
    st.write_text(sdb.ABSENT_NO_BRANCH + "\n", encoding="utf-8")
    gh = FakeGh()
    assert sdb.main(_argv("put", tmp_path, st, "--message", "m", ENC, META), gh) == 0
    assert gh.files[ENC] == b"SECRET-CIPHERTEXT"


def test_a_spurious_404_at_get_time_fails_get_and_writes_no_status(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The branch holds the record but the contents API said 404: get must fail, leave no status, send no write."""
    st = tmp_path / "status"
    spurious = FakeGh({ENC: b"STORED", META: b"{stored}"}, hide_contents=True)
    assert sdb.main(_argv("get", tmp_path / "w", st, ENC, META), spurious) == 1
    assert not st.exists() and not (tmp_path / "w").exists()
    assert not any(c[:2] == ["-X", "POST"] or c[:2] == ["-X", "PATCH"] for c in spurious.calls)
    assert "holds" in capsys.readouterr().err


def test_get_fails_on_a_truncated_tree_or_a_tree_read_error(tmp_path: Path) -> None:
    st = tmp_path / "status"
    cut = FakeGh({OTHER: b"x"}, truncated=True)
    assert sdb.main(_argv("get", tmp_path, st, ENC, META), cut) == 1
    assert not st.exists()

    class Broken(FakeGh):
        def __call__(self, args, stdin=None, timeout=60.0):
            if "git/trees/" in args[0]:
                return 1, "", "gh: Server Error (HTTP 500)"
            return super().__call__(args, stdin, timeout)

    assert sdb.main(_argv("get", tmp_path, st, ENC, META), Broken({OTHER: b"x"})) == 1
    assert not st.exists()


def test_get_fails_on_a_pair_where_only_one_path_is_present(tmp_path: Path) -> None:
    st = tmp_path / "status"
    assert sdb.main(_argv("get", tmp_path, st, ENC, META), FakeGh({ENC: b"x"})) == 1
    assert not st.exists()


def test_a_genuine_new_record_is_stored_and_the_other_records_files_are_kept(
    tmp_path: Path,
) -> None:
    """Record A (ADR 085) is on the branch; record B (second record) is new: get says absent-new-record, put keeps A."""
    _prepared(tmp_path, ((ENC_B, b"B-CIPHER"), (META_B, b"{b}")))
    st = tmp_path / "status"
    gh = FakeGh({ENC: b"A-CIPHER", META: b"{a}"})
    assert sdb.main(_argv("get", tmp_path / "w", st, ENC_B, META_B), gh) == 0
    assert st.read_text(encoding="utf-8").strip() == sdb.ABSENT_NEW_RECORD
    assert sdb.main(_argv("put", tmp_path, st, "--message", "m", ENC_B, META_B), gh) == 0
    assert gh.files == {ENC: b"A-CIPHER", META: b"{a}", ENC_B: b"B-CIPHER", META_B: b"{b}"}
    assert gh.tree_bases == ["tree-of-head0"]  # the new tree is layered on the head's tree
    assert gh.commits[gh.head]["parents"] == ["head0"]
    assert gh.refs_patched == [{"sha": gh.head, "force": False}]
    assert [i["path"] for i in gh.trees[gh.commits[gh.head]["tree"]]] == [ENC_B, META_B]


def test_put_refuses_a_new_record_whose_path_appeared_since_get(tmp_path: Path) -> None:
    _prepared(tmp_path, ((ENC_B, b"B-CIPHER"), (META_B, b"{b}")))
    st = tmp_path / "status"
    st.write_text(sdb.ABSENT_NEW_RECORD + "\n", encoding="utf-8")
    appeared = FakeGh({ENC: b"A", META: b"{a}", ENC_B: b"RACED", META_B: b"{raced}"})
    assert sdb.main(_argv("put", tmp_path, st, "--message", "m", ENC_B, META_B), appeared) == 1
    assert appeared.files[ENC_B] == b"RACED"
    assert not any(c[:2] == ["-X", "POST"] or c[:2] == ["-X", "PATCH"] for c in appeared.calls)
    # one of two paths appearing is enough, and a truncated or vanished tree refuses too
    one = FakeGh({ENC: b"A", META_B: b"{raced}"})
    assert sdb.main(_argv("put", tmp_path, st, "--message", "m", ENC_B, META_B), one) == 1
    cut = FakeGh({ENC: b"A"}, truncated=True)
    assert sdb.main(_argv("put", tmp_path, st, "--message", "m", ENC_B, META_B), cut) == 1
    assert sdb.main(_argv("put", tmp_path, st, "--message", "m", ENC_B, META_B), FakeGh()) == 1


@pytest.mark.parametrize("flag", [OMIT, None, "false", 0])
def test_a_tree_without_an_explicit_false_truncated_flag_proves_nothing(
    tmp_path: Path, flag: object
) -> None:
    """Only ``truncated: false`` exactly makes a listing complete; missing, null or a look-alike is refused."""
    st = tmp_path / "status"
    assert (
        sdb.main(_argv("get", tmp_path, st, ENC_B, META_B), FakeGh({ENC: b"A"}, truncated=flag))
        == 1
    )
    assert not st.exists()
    _prepared(tmp_path, ((ENC_B, b"B"), (META_B, b"{b}")))
    st.write_text(sdb.ABSENT_NEW_RECORD + "\n", encoding="utf-8")
    gh = FakeGh({ENC: b"A"}, truncated=flag)
    assert sdb.main(_argv("put", tmp_path, st, "--message", "m", ENC_B, META_B), gh) == 1
    assert ENC_B not in gh.files


def test_a_new_record_stored_by_another_writer_during_a_retry_is_never_overwritten(
    tmp_path: Path,
) -> None:
    """The status check passes, the first ref update is rejected because another writer stored the same record
    meanwhile; the retry builds on the new head and must refuse instead of overwriting it."""
    _prepared(tmp_path, ((ENC_B, b"MINE"), (META_B, b"{mine}")))
    st = tmp_path / "status"
    st.write_text(sdb.ABSENT_NEW_RECORD + "\n", encoding="utf-8")

    def other_writer(fake: FakeGh) -> None:
        fake.files.update({ENC_B: b"THEIRS", META_B: b"{theirs}"})
        fake.head = "head-other"

    gh = FakeGh({ENC: b"A"}, patch_failures=1, on_patch_fail=other_writer)
    assert sdb.main(_argv("put", tmp_path, st, "--message", "m", ENC_B, META_B), gh) == 1
    assert gh.files[ENC_B] == b"THEIRS" and gh.files[META_B] == b"{theirs}"
    assert len(gh.refs_patched) == 1  # no second ref update


def test_a_present_record_is_still_updated_after_a_rejected_ref_update(tmp_path: Path) -> None:
    """An update of a record get read keeps the retry (no absence check): the existing behaviour."""
    _prepared(tmp_path)
    st = tmp_path / "status"
    st.write_text(sdb.PRESENT + "\n", encoding="utf-8")
    gh = FakeGh({ENC: b"OLD", META: b"{old}"}, patch_failures=1)
    assert sdb.main(_argv("put", tmp_path, st, "--message", "m", ENC, META), gh) == 0
    assert gh.files[ENC] == b"SECRET-CIPHERTEXT" and len(gh.refs_patched) == 2


def test_put_still_refuses_an_old_absent_branch_exists_status(tmp_path: Path) -> None:
    _prepared(tmp_path)
    st = tmp_path / "status"
    st.write_text(sdb.ABSENT_BRANCH_EXISTS + "\n", encoding="utf-8")
    gh = FakeGh(has_branch=True)
    assert sdb.main(_argv("put", tmp_path, st, "--message", "m", ENC, META), gh) == 1
    assert not any(c[:2] == ["-X", "POST"] for c in gh.calls)


def test_put_refuses_when_the_branch_appeared_after_get_saw_none(tmp_path: Path) -> None:
    _prepared(tmp_path)
    st = tmp_path / "status"
    st.write_text(sdb.ABSENT_NO_BRANCH + "\n", encoding="utf-8")
    gh = FakeGh({ENC: b"STORED", META: b"{}"})
    assert sdb.main(_argv("put", tmp_path, st, "--message", "m", ENC, META), gh) == 1
    assert gh.files[ENC] == b"STORED"


@pytest.mark.parametrize("content", [None, "garbage\n", "\n"])
def test_put_refuses_a_missing_or_unknown_status(tmp_path: Path, content: str | None) -> None:
    _prepared(tmp_path)
    st = tmp_path / "status"
    if content is not None:
        st.write_text(content, encoding="utf-8")
    gh = FakeGh()
    assert sdb.main(_argv("put", tmp_path, st, "--message", "m", ENC, META), gh) == 1
    assert gh.calls == [] or all(c[0] != "-X" for c in gh.calls)
