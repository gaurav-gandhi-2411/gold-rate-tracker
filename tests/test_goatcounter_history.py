"""scripts/goatcounter_history.py and visitors-history.yml: weekly counts and hosts only, nothing
printed, and only ciphertext leaves the runner (brief B0, GG 2026-12-20)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import urllib.error
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import goatcounter_history as gh

NOW = datetime(2026, 12, 20, 9, 41, 12, tzinfo=UTC)  # a Sunday
WF = ROOT / ".github" / "workflows" / "visitors-history.yml"


def test_weeks_are_monday_aligned_utc_and_the_last_is_partial() -> None:
    w = gh.weeks(date(2026, 10, 9), NOW)  # a Friday
    assert w[0][0] == datetime(2026, 10, 5, tzinfo=UTC)  # the Monday before
    assert all(s.weekday() == 0 for s, _, _ in w)
    assert w[-1] == (
        datetime(2026, 12, 14, tzinfo=UTC),
        datetime(2026, 12, 20, 9, tzinfo=UTC),
        True,
    )
    assert [p for _, _, p in w].count(True) == 1 and len(w) == 11


def test_a_whole_last_week_is_not_partial() -> None:
    w = gh.weeks(date(2026, 12, 7), datetime(2026, 12, 21, 0, 0, tzinfo=UTC))
    assert [(s.date().isoformat(), p) for s, _, p in w] == [
        ("2026-12-07", False),
        ("2026-12-14", False),
    ]


def test_week_count_is_capped() -> None:
    assert len(gh.weeks(date(2020, 1, 1), NOW)) == gh.MAX_WEEKS


def test_hosts_only_small_counts_dropped() -> None:
    refs = {
        "stats": [
            {"name": "https://www.google.com/search?q=private", "count": 4},
            {"name": "https://one-off.example/p", "count": 2},
            {"name": "", "count": 40},
        ]
    }
    assert gh.top_hosts(refs) == [["google.com", 4]]


def _fetch(seen: list[str]):
    def fetch(url: str, headers: dict[str, str]) -> dict[str, Any]:
        seen.append(url)
        if "/toprefs" in url:
            return {"stats": [{"name": "https://t.co/x", "count": 3}]}
        return {"total": len(seen)}

    return fetch


def test_writes_one_row_per_week_and_prints_only_a_status(tmp_path: Path) -> None:
    out, seen = tmp_path / "h.json", []
    status = gh.run("tok", date(2026, 12, 7), out, NOW, fetch=_fetch(seen), pause=lambda s: None)
    assert status == "written 2 weeks (Bearer)"
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert [r["week_start"] for r in doc["weeks"]] == ["2026-12-07", "2026-12-14"]
    assert [r["partial"] for r in doc["weeks"]] == [False, True]
    assert doc["weeks"][0]["top_sources"] == [["t.co", 3]]
    assert all("/stats/total?" in u or "/stats/toprefs?" in u for u in seen)
    assert not any(ch.isdigit() for ch in status.replace("2 weeks", ""))  # no visitor number in it


def test_without_a_token_or_on_refusal_it_is_quiet_and_writes_nothing(tmp_path: Path) -> None:
    out = tmp_path / "h.json"
    assert gh.run(None, date(2026, 12, 7), out, NOW).startswith("skipped")

    def refuse(url: str, headers: dict[str, str]) -> dict[str, Any]:
        raise urllib.error.HTTPError(url, 403, "Forbidden", {}, None)  # type: ignore[arg-type]

    status = gh.run("SECRET-TOKEN", date(2026, 12, 7), out, NOW, fetch=refuse, pause=lambda s: None)
    assert status == "skipped: GoatCounter answered HTTP 403 on total (Basic)"
    assert "SECRET-TOKEN" not in status and not out.exists()


def test_main_prints_only_a_status_word(tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.delenv("GOATCOUNTER_TOKEN", raising=False)
    assert gh.main(["--out", str(tmp_path / "h.json")]) == 0
    assert capsys.readouterr().out.strip() == "skipped: GOATCOUNTER_TOKEN is not set"


def test_workflow_uploads_only_ciphertext_and_never_prints_the_numbers() -> None:
    wf = WF.read_text(encoding="utf-8")
    assert re.search(r"^on:\n  workflow_dispatch:", wf, re.M) and "schedule:" not in wf
    assert "contents: read" in wf and "write" not in wf.split("jobs:")[0]
    assert "git push" not in wf and "git commit" not in wf and "curl" not in wf
    assert "cat " not in wf and "NTFY" not in wf
    # the plaintext is deleted before the upload step, and only *.enc files are uploaded, for 1 day
    up = wf.split("upload-artifact", 1)[1]
    assert "path: ${{ runner.temp }}/out/*.enc" in up and "retention-days: 1" in up
    assert 'rm -f "${RUNNER_TEMP}/history.json" "${RUNNER_TEMP}/key.txt"' in wf
    assert wf.index("rm -f") < wf.index("upload-artifact")
    assert "rsa_padding_mode:oaep" in wf and "-pbkdf2" in wf
    # inputs reach shell only through env, never interpolated into a run script
    for block in re.findall(r"run: \|\n((?:          .*\n?)+)", wf):
        assert "${{" not in block


@pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl not installed")
def test_the_documented_encrypt_and_decrypt_round_trip(tmp_path: Path) -> None:
    """The exact openssl commands from the workflow, then the decrypt lines from its header."""

    def sh(*args: str) -> None:
        subprocess.run(args, check=True, cwd=tmp_path, capture_output=True)

    sh(
        "openssl",
        "genpkey",
        "-algorithm",
        "RSA",
        "-pkeyopt",
        "rsa_keygen_bits:3072",
        "-out",
        "priv.pem",
    )
    sh("openssl", "pkey", "-in", "priv.pem", "-pubout", "-out", "pub.pem")
    (tmp_path / "history.json").write_text('{"weeks": [1, 2]}\n', encoding="utf-8")
    sh("openssl", "rand", "-hex", "-out", "key.txt", "32")
    sh(
        "openssl",
        "enc",
        "-aes-256-cbc",
        "-pbkdf2",
        "-salt",
        "-in",
        "history.json",
        "-out",
        "history.json.enc",
        "-pass",
        "file:key.txt",
    )
    sh(
        "openssl",
        "pkeyutl",
        "-encrypt",
        "-pubin",
        "-inkey",
        "pub.pem",
        "-pkeyopt",
        "rsa_padding_mode:oaep",
        "-pkeyopt",
        "rsa_oaep_md:sha256",
        "-in",
        "key.txt",
        "-out",
        "key.txt.enc",
    )
    sh(
        "openssl",
        "pkeyutl",
        "-decrypt",
        "-inkey",
        "priv.pem",
        "-pkeyopt",
        "rsa_padding_mode:oaep",
        "-pkeyopt",
        "rsa_oaep_md:sha256",
        "-in",
        "key.txt.enc",
        "-out",
        "key2.txt",
    )
    sh(
        "openssl",
        "enc",
        "-d",
        "-aes-256-cbc",
        "-pbkdf2",
        "-in",
        "history.json.enc",
        "-out",
        "back.json",
        "-pass",
        "file:key2.txt",
    )
    assert (tmp_path / "back.json").read_text(encoding="utf-8") == '{"weeks": [1, 2]}\n'
