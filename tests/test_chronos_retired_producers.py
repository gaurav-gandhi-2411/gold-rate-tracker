"""ADR 084 (2026-12-18), step 2a: the live producers no longer touch the Chronos model.

forecast.json carries no ``chronos_companion`` and does not depend on ``chronos_probe.json``;
backtest.json carries no Chronos field but every field a reader still uses; and ml.inference,
ml.backtest and ml.notifications import neither chronos nor torch (checked statically from each
file's imports, and by importing them with the packages made unimportable).
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import ml.inference as inf
import pytest

from tests.test_inference_main import _disable_fusion, _make_backtest, _make_prices, _make_probe

pytestmark = pytest.mark.usefixtures("own_side_files")

ROOT = Path(__file__).resolve().parent.parent
LIVE_MODULES = ("ml/inference.py", "ml/backtest.py", "ml/notifications.py")
FORBIDDEN = ("chronos", "torch", "transformers")
_NOW = datetime(2026, 12, 18, 12, 0, 0, tzinfo=UTC)


def _run_inference(data_dir: Path, monkeypatch, *, probe: dict | None) -> dict:
    monkeypatch.setattr(inf, "DATA_DIR", data_dir)
    monkeypatch.setattr("ml.notifications.STATE_PATH", data_dir / "notification_state.json")
    _disable_fusion(monkeypatch)
    # ml.drivers stamps the real wall clock into driver_context; this file is about the probe, so pin
    # that part out instead of allowlisting an unpinned clock read.
    monkeypatch.setattr(inf, "compute_driver_attribution", lambda **_kw: None)
    (data_dir / "prices.json").write_text(json.dumps(_make_prices(40)))
    (data_dir / "backtest.json").write_text(json.dumps(_make_backtest(35)))
    (data_dir / "calibration.json").write_text(json.dumps({"valid": False}))
    if probe is not None:
        (data_dir / "chronos_probe.json").write_text(json.dumps(probe))
    inf.main(now=_NOW)
    return json.loads((data_dir / "forecast.json").read_text())


def test_forecast_json_has_no_chronos_companion(tmp_path, monkeypatch):
    fc = _run_inference(tmp_path, monkeypatch, probe=_make_probe("success"))
    assert "chronos_companion" not in fc
    assert "chronos" not in json.dumps(fc).lower()
    assert fc["model_fallback"] is False  # key kept, ADR 084


def test_forecast_json_is_the_same_with_the_probe_file_present_failed_or_absent(
    tmp_path, monkeypatch
):
    """Nothing reads chronos_probe.json: three runs on identical inputs differ only in the probe."""
    docs = []
    for name, probe in (
        ("success", _make_probe("success")),
        ("failed", _make_probe("failed")),
        ("absent", None),
    ):
        d = tmp_path / name
        d.mkdir()
        docs.append(_run_inference(d, monkeypatch, probe=probe))
    assert docs[0] == docs[1] == docs[2]


def _imports(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            names.add(node.module or "")
            names.update(f"{node.module}.{a.name}" for a in node.names if node.module)
    return names


@pytest.mark.parametrize("rel", LIVE_MODULES)
def test_live_modules_do_not_import_chronos_or_torch(rel):
    """Static: no import statement anywhere in the file (function-level ones included)."""
    bad = {
        n
        for n in _imports(ROOT / rel)
        if any(part in FORBIDDEN or part.startswith("chronos_") for part in n.split("."))
    }
    assert not bad, f"{rel} imports {sorted(bad)}"


def test_live_modules_import_with_chronos_and_torch_blocked(tmp_path):
    """Dynamic: import all three with chronos/torch/transformers unimportable; none ends up loaded.

    Runs in a subprocess (isolated mode) so this process's own sys.modules is not disturbed.
    """
    script = tmp_path / "probe_imports.py"
    script.write_text(
        "import importlib.abc, sys\n"
        f"sys.path.insert(0, {str(ROOT)!r})\n"
        f"BLOCK = {FORBIDDEN!r}\n"
        "class Blocker(importlib.abc.MetaPathFinder):\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        top = name.split('.')[0]\n"
        "        if top in BLOCK or name.startswith('ml.chronos_'):\n"
        "            raise ImportError('blocked: ' + name)\n"
        "        return None\n"
        "sys.meta_path.insert(0, Blocker())\n"
        "import ml.inference, ml.backtest, ml.notifications\n"
        "loaded = sorted(m for m in sys.modules if m.split('.')[0] in BLOCK\n"
        "                or m.startswith('ml.chronos_'))\n"
        "assert not loaded, loaded\n"
        "print('OK')\n",
        encoding="utf-8",
    )
    done = subprocess.run(
        [sys.executable, "-I", str(script)],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        timeout=300,
        check=False,
    )
    assert done.returncode == 0 and done.stdout.strip() == "OK", done.stderr[-2000:]
