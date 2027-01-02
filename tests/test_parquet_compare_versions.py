"""The pyarrow comparison on a pull request (GG, 2027-01-02): it sees every stored parquet file, it notices any
difference, and it never prints or uploads data. Synthetic tables only."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
import yaml
from scripts import parquet_compare_versions as pc
from scripts.data_crypt import REGISTRY

ROOT = Path(__file__).resolve().parent.parent
WF = ROOT / ".github/workflows/parquet-version-compare.yml"
SECRET = 98765.4321


def _world(root: Path, change=None) -> None:
    for f in pc.FILES:
        df = pd.DataFrame(
            {
                "date": ["2026-01-01", "2026-01-02", None],
                "rate": [SECRET, 2.5, None],
                "n": [1, 2, 3],
            }
        )
        if change and f == pc.FILES[0]:
            df = change(df)
        (root / f).parent.mkdir(parents=True, exist_ok=True)
        df.to_parquet(root / f)


def _digest(root: Path, out: Path, *extra: str) -> Path:
    assert pc.main(["digest", str(out), "--root", str(root), *extra]) == 0
    return out


def test_every_registered_parquet_file_is_read() -> None:
    assert set(pc.FILES) >= {p for p in REGISTRY if p.endswith(".parquet")}
    assert {"data/ibja_rates.parquet", "data/ibja_silver.parquet"} <= set(pc.FILES)
    committed = {
        str(p.relative_to(ROOT).as_posix()) for p in (ROOT / "data").glob("history_seed*.parquet")
    }
    assert committed <= set(pc.FILES)


def test_the_same_files_match_also_after_a_rewrite_and_no_value_is_printed(
    tmp_path, capsys
) -> None:
    _world(tmp_path / "a")
    ref = _digest(tmp_path / "a", tmp_path / "ref.json", "--rewrite", str(tmp_path / "b"))
    again = _digest(tmp_path / "b", tmp_path / "again.json")
    assert pc.main(["compare", str(ref), str(again), "x", "--content-only"]) == 0
    assert pc.main(["compare", str(ref), str(ref), "x"]) == 0
    out = capsys.readouterr().out
    assert "3 / 3 rows; rows match, schema match, content match" in out
    assert "98765" not in out and "2026-01-01" not in out
    for entry in json.loads(ref.read_text()).values():  # the hashes stay in the file
        assert entry["content"] not in out and entry["schema"] not in out


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.assign(rate=[SECRET + 1e-9, 2.5, None]),  # one value, in the last digits
        lambda d: d.iloc[:2],  # a row less
        lambda d: d.assign(n=d["n"].astype("int32")),  # a type
        lambda d: d.rename(columns={"n": "m"}),
        lambda d: d.iloc[::-1],  # the order
    ],
)
def test_any_difference_fails_the_run(tmp_path, change) -> None:
    _world(tmp_path / "a")
    _world(tmp_path / "b", change)
    a, b = (_digest(tmp_path / s, tmp_path / f"{s}.json") for s in ("a", "b"))
    assert pc.main(["compare", str(a), str(b), "x"]) == 1
    assert pc.main(["compare", str(a), str(b), "x", "--content-only"]) == 1


def test_a_missing_or_broken_file_is_a_mismatch_even_when_both_sides_miss_it(
    tmp_path, capsys
) -> None:
    _world(tmp_path)
    (tmp_path / pc.FILES[0]).unlink()
    (tmp_path / pc.FILES[1]).write_bytes(b"98765.4321 not a parquet file")
    ref = _digest(tmp_path, tmp_path / "ref.json")
    assert pc.main(["compare", str(ref), str(ref), "x"]) == 1
    out = capsys.readouterr().out
    assert out.count("unreadable") == 2 and "98765" not in out


def test_the_workflow_uploads_nothing_and_runs_only_for_this_repositorys_branches() -> None:
    text = WF.read_text(encoding="utf-8")
    wf = yaml.safe_load(text)
    assert set(wf[True]) == {"pull_request"} and wf["permissions"] == {"contents": "read"}
    assert "head.repo.full_name == github.repository" in wf["jobs"]["compare"]["if"]
    steps = wf["jobs"]["compare"]["steps"]
    uses = [s["uses"].split("@")[0] for s in steps if "uses" in s]
    assert uses == ["actions/checkout", "actions/setup-python", "./.github/actions/decrypt-data"]
    runs = "\n".join(s.get("run", "") for s in steps)
    assert "cat " not in runs and "GITHUB_STEP_SUMMARY" not in runs
    names = [s.get("uses", s.get("name")) for s in steps]
    assert names.index("./.github/actions/decrypt-data") > names.index(
        "Install both sets of versions"
    )
