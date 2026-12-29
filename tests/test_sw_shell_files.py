"""Tests for scripts/sw_shell_files.py -- the set lint.yml's sw-version-guard protects."""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "sw_shell_files.py"
_spec = importlib.util.spec_from_file_location("sw_shell_files", _SCRIPT)
assert _spec is not None and _spec.loader is not None
mod = importlib.util.module_from_spec(_spec)
sys.modules["sw_shell_files"] = mod
_spec.loader.exec_module(mod)

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_real_shell_files_include_i18n_js() -> None:
    # The drift this replaces: the old hand-typed guard regex omitted i18n.js, so a PR
    # changing only i18n.js (a Hindi/English copy fix) never demanded a VERSION bump and
    # installed clients stayed on the old copy.
    files = mod.shell_files(REPO_ROOT)
    assert "i18n.js" in files
    assert {"index.html", "app.js", "style.css", "manifest.webmanifest"} <= set(files)


def test_bare_root_entry_is_not_emitted() -> None:
    # An empty line in the output would make the guard's `grep -f` match every path.
    assert "" not in mod.shell_files(REPO_ROOT)


def test_a_directory_entry_means_its_index_html_listed_once(tmp_path: Path) -> None:
    sw = 'const SHELL_FILES = [\n  "./",\n  "./hi/",\n  "./hi/index.html",\n  "./app.js",\n];\n'
    repo = _repo(tmp_path, sw, ["hi/index.html", "app.js"])
    assert mod.shell_files(repo) == ["hi/index.html", "app.js"]


def test_a_directory_entry_without_an_index_html_fails(tmp_path: Path) -> None:
    repo = _repo(tmp_path, 'const SHELL_FILES = [\n  "./hi/",\n  "./app.js",\n];\n', ["app.js"])
    with pytest.raises(mod.ShellFilesError, match=r"hi/index\.html"):
        mod.shell_files(repo)


def _repo(tmp_path: Path, sw_body: str, files: list[str]) -> Path:
    (tmp_path / "service-worker.js").write_text(sw_body, encoding="utf-8")
    for f in files:
        p = tmp_path / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x", encoding="utf-8")
    return tmp_path


def test_comments_inside_the_array_are_ignored(tmp_path: Path) -> None:
    sw = 'const SHELL_FILES = [\n  "./",\n  "./a.js",\n  // "./not-a-file.js"\n];\n'
    assert mod.shell_files(_repo(tmp_path, sw, ["a.js"])) == ["a.js"]


def test_missing_array_fails_closed(tmp_path: Path) -> None:
    with pytest.raises(mod.ShellFilesError, match="no `const SHELL_FILES"):
        mod.shell_files(_repo(tmp_path, "const other = [];\n", []))


def test_empty_array_fails_closed(tmp_path: Path) -> None:
    with pytest.raises(mod.ShellFilesError, match="zero files"):
        mod.shell_files(_repo(tmp_path, 'const SHELL_FILES = [\n  "./",\n];\n', []))


def test_listed_but_missing_file_fails_closed(tmp_path: Path) -> None:
    sw = 'const SHELL_FILES = [\n  "./gone.js",\n];\n'
    with pytest.raises(mod.ShellFilesError, match="do not exist"):
        mod.shell_files(_repo(tmp_path, sw, []))


def test_cli_output_is_lf_only_on_every_os() -> None:
    # Windows text-mode stdout would emit \r\n, and the guard's `grep -x` never matches
    # a line ending in \r -- found by running the guard's real shell lines locally.
    import subprocess

    out = subprocess.run(
        [sys.executable, str(_SCRIPT)], capture_output=True, check=True, cwd=REPO_ROOT
    ).stdout
    assert b"\r" not in out
    assert b"i18n.js\n" in out


def test_every_file_an_offline_page_loads_is_stored_offline_too() -> None:
    """A script left out of the list fails only offline: planted for theme.js, it passed every other test."""
    files = mod.shell_files(REPO_ROOT)
    pages = [f for f in files if f.endswith(".html")]
    assert {"index.html", "hi/index.html", "how-we-know.html", "tools/index.html"} <= set(pages)
    for page in pages:
        html = (REPO_ROOT / page).read_text(encoding="utf-8")
        loaded = re.findall(r'(?:src|href)="([^":]+\.(?:js|css))(?:\?[^"]*)?"', html)
        base = "" if '<base href="../' in html or "/" not in page else page.rsplit("/", 1)[0] + "/"
        found = {
            ((REPO_ROOT / (base + f)).resolve().relative_to(REPO_ROOT)).as_posix() for f in loaded
        }
        assert {"style.css", "theme.js"} <= found, (page, found)
        assert found <= set(files), (page, sorted(found - set(files)))


def test_every_page_in_the_sitemap_opens_offline() -> None:
    site = "https://gaurav-gandhi-2411.github.io/gold-rate-tracker/"
    urls = re.findall(
        r"<loc>([^<]+)</loc>", (REPO_ROOT / "sitemap.xml").read_text(encoding="utf-8")
    )
    assert len(urls) >= 5 and all(u.startswith(site) for u in urls), urls
    pages = {u[len(site) :] + ("index.html" if u.endswith("/") else "") for u in urls}
    assert pages <= set(mod.shell_files(REPO_ROOT)), pages
