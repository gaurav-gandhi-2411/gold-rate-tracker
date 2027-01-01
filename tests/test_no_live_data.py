"""No JS test reads the bots' live data/ files (GG, 2026-12-30).

data/ is rewritten every few hours, so a test that reads it goes red with no code change
(test_silver_headless.js did). Three layers, all checked here:

1. static: every tests/*.js with a web server, or a read that names data/, uses tests/helpers/site_data.js;
2. at run time: tests/helpers/no_live_data.cjs fails a process that reads data/ (shown for every way to
   read a file), and lint.yml loads it into the pwa-js and pwa-headless test steps, record-only at first;
3. the invented fixtures are what the generator writes, and the helper moves them to the real now.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
GUARD = TESTS / "helpers" / "no_live_data.cjs"
HELPER = "helpers/site_data.js"
LINT = yaml.safe_load((ROOT / ".github" / "workflows" / "lint.yml").read_text(encoding="utf-8"))
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")

# A test that may read the committed data/ files, and why. Empty: test_silver.js's two reads were about the
# files' shape, which tests/test_silver.py::test_the_committed_silver_files checks on the real files.
ALLOWED: dict[str, str] = {}
READ = re.compile(r"readFileSync|readFile\(|createReadStream|copyFile|cpSync")
NAMES_DATA = re.compile(r"""["'/]data["'/]""")
USES_HELPER = re.compile(r"readServed|readSiteJson|siteData")


def _code(path: Path) -> list[str]:
    """The file's lines without whole-line comments."""
    return [
        line
        for line in path.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("//")
    ]


def _tests() -> list[Path]:
    return sorted(p for p in TESTS.glob("*.js") if p.name not in ALLOWED)


def test_every_test_with_a_web_server_uses_the_helper() -> None:
    servers = [p for p in _tests() if any("createServer" in line for line in _code(p))]
    assert len(servers) >= 19, "the scan found too few web servers"
    for p in servers:
        assert any(HELPER in line for line in _code(p)), f"{p.name}: serves data/ without {HELPER}"


def test_a_read_that_names_data_goes_through_the_helper() -> None:
    for p in _tests():
        for line in _code(p):
            if READ.search(line) and NAMES_DATA.search(line):
                assert USES_HELPER.search(line), f"{p.name}: reads data/ directly: {line.strip()}"


def test_the_exceptions_list_is_empty_or_explained() -> None:
    assert all(len(why) > 20 for why in ALLOWED.values())


# ---- the guard, for every way a file can be read --------------------------------------------------
NEVER = (
    ROOT / "data" / "never_exists.json"
).as_posix()  # not a file: nothing live is read, the open is seen
SHAPES = {
    "named readFileSync": f'import {{ readFileSync }} from "node:fs";\ntry {{ readFileSync("{NEVER}"); }} catch {{}}',
    "default-import fs": f'import fs from "node:fs";\ntry {{ fs.readFileSync("{NEVER}"); }} catch {{}}',
    "callback readFile": f'import fs from "node:fs";\nfs.readFile("{NEVER}", () => {{}});',
    "promise readFile": f'import {{ readFile }} from "node:fs/promises";\nawait readFile("{NEVER}").catch(() => {{}});',
    "default fs/promises": f'import fsp from "node:fs/promises";\nawait fsp.readFile("{NEVER}").catch(() => {{}});',
    "fs.promises": f'import fs from "node:fs";\nawait fs.promises.readFile("{NEVER}").catch(() => {{}});',
    "createReadStream": f'import {{ createReadStream }} from "node:fs";\ncreateReadStream("{NEVER}").on("error", () => {{}});',
    "a URL": f'import fs from "node:fs";\ntry {{ fs.readFileSync(new URL("file:///{NEVER}")); }} catch {{}}',
    "copyFileSync": f'import fs from "node:fs";\ntry {{ fs.copyFileSync("{NEVER}", "x"); }} catch {{}}',
    "a relative path": 'import fs from "node:fs";\nprocess.chdir(' + json.dumps(str(ROOT))
    + ');\ntry { fs.readFileSync("data/never_exists.json"); } catch {}',
    "require": f'const fs = require("fs");\ntry {{ fs.readFileSync("{NEVER}"); }} catch {{}}',
}  # fmt: skip
FINE = {
    "a fixture": 'import fs from "node:fs";\nfs.readFileSync("' + (ROOT / "tests/fixtures/site_data/prices.json").as_posix() + '");',
    "a fixed file": 'import fs from "node:fs";\nfs.readFileSync("' + (ROOT / "data/README.md").as_posix() + '");',
    "a listing": 'import fs from "node:fs";\nfs.readdirSync("' + (ROOT / "data").as_posix() + '");',
    "the shell": 'import fs from "node:fs";\nfs.readFileSync("' + (ROOT / "app.js").as_posix() + '");',
}  # fmt: skip


def _run(script: Path, record: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("NO_LIVE_DATA")}
    env["NODE_OPTIONS"] = f"--require {GUARD.as_posix()}"
    if record is not None:
        env.update(NO_LIVE_DATA="record", NO_LIVE_DATA_OUT=str(record))
    return subprocess.run(
        [NODE, str(script)], env=env, capture_output=True, text=True, timeout=60, check=False
    )


def _script(tmp_path: Path, name: str, body: str) -> Path:
    path = tmp_path / (re.sub(r"\W", "_", name) + (".cjs" if "require(" in body else ".mjs"))
    path.write_text(body, encoding="utf-8")
    return path


@needs_node
@pytest.mark.parametrize("shape", SHAPES)
def test_every_way_to_read_live_data_is_caught_and_named(shape: str, tmp_path: Path) -> None:
    got = _run(_script(tmp_path, shape, SHAPES[shape]))
    assert got.returncode == 1, got.stderr
    assert "LIVE DATA READ" in got.stderr and "data/never_exists.json" in got.stderr


@needs_node
@pytest.mark.parametrize("shape", FINE)
def test_a_fixture_a_fixed_file_a_listing_and_the_shell_are_not_flagged(
    shape: str, tmp_path: Path
) -> None:
    got = _run(_script(tmp_path, shape, FINE[shape]))
    assert got.returncode == 0 and got.stderr == "", got.stderr


@needs_node
def test_record_mode_writes_the_names_and_does_not_fail(tmp_path: Path) -> None:
    record = tmp_path / "reads.jsonl"
    got = _run(_script(tmp_path, "r", SHAPES["default-import fs"]), record)
    assert got.returncode == 0, got.stderr
    rows = [json.loads(line) for line in record.read_text(encoding="utf-8").splitlines()]
    assert rows and rows[0]["files"] == ["never_exists.json"]


@needs_node
def test_no_reads_means_no_record_file(tmp_path: Path) -> None:
    record = tmp_path / "reads.jsonl"
    assert _run(_script(tmp_path, "q", FINE["the shell"]), record).returncode == 0
    assert not record.exists()  # the workflow's check is `test -s`, so an absent file is clean


# ---- the helper and the fixtures ------------------------------------------------------------------
PROBE = """
import fs from "node:fs";
import { readServed, readSiteJson, siteDataPath } from "@HELPER@";
const out = { days: [] };
const IST = 330 * 60000;
for (let d = 0; d < 21; d++) {
  const now = Date.parse("2027-01-01T00:30:00Z") + d * 86400000 + (d % 3) * 7 * 3600000;
  const rows = readSiteJson("silver_history.json", now).rows;
  const rate = readSiteJson("silver_rate.json", now);
  const fc = readSiteJson("forecast.json", now);
  out.days.push({
    today: new Date(now + IST).toISOString().slice(0, 10), last: rows.at(-1)[0], rate: rate.date,
    weekdays: rows.every((r) => ![0, 6].includes(new Date(r[0]).getUTCDay())),
    sorted: rows.every((r, i) => i === 0 || rows[i - 1][0] < r[0]),
    scrapedAgeMin: (now - Date.parse(fc.scraped_at)) / 60000, baseDate: fc.next_fix.base_date,
  });
}
out.mapped = siteDataPath("@FORECAST@").replaceAll("\\\\", "/").endsWith("tests/fixtures/site_data/forecast.json");
out.other = siteDataPath("@APP@");
out.served = JSON.parse(readServed("@FORECAST@")).headline.lower > 0;
try { readServed("@MARKUP@"); out.missing = "served"; } catch (e) { out.missing = e.code; }
out.shell = readServed("@APP@").equals(fs.readFileSync("@APP@"));
console.log(JSON.stringify(out));
"""


@needs_node
def test_the_helper_serves_fresh_weekday_data_in_every_day_of_the_week(tmp_path: Path) -> None:
    source = PROBE
    source = source.replace(
        "@HELPER@", (TESTS / HELPER).as_uri()
    )  # a Windows path is no import specifier
    for token, path in {
        "@FORECAST@": ROOT / "data" / "forecast.json",
        "@APP@": ROOT / "app.js",
        "@MARKUP@": ROOT / "data" / "markup_today.json",  # served by no fixture: a 404
    }.items():
        source = source.replace(token, path.as_posix())
    script = tmp_path / "probe.mjs"
    script.write_text(source, encoding="utf-8")
    got = subprocess.run(
        [NODE, str(script)], capture_output=True, text=True, timeout=60, check=False
    )
    assert got.returncode == 0, got.stderr
    out = json.loads(got.stdout)
    for d in out["days"]:
        assert d["weekdays"] and d["sorted"], d
        assert 0 < d["scrapedAgeMin"] < 5, d  # the page sees a reading made minutes ago
        assert d["rate"] == d["last"] <= d["today"], d  # never dated after today
        today, last = date.fromisoformat(d["today"]), date.fromisoformat(d["last"])
        assert (today - last).days == {5: 1, 6: 2}.get(today.weekday(), 0), d  # the latest weekday
    assert out["mapped"] and out["other"].endswith("app.js") and out["served"]
    assert out["missing"] == "ENOENT" and out["shell"] is True


ONE_NOW = """
const started = Date.now();
let clock = started;
Date.now = () => clock;
const { readServed, readSiteJson } = await import("@HELPER@");
const first = [String(readServed("@FORECAST@")), JSON.stringify(readSiteJson("prices.json"))];
clock += 61000;
const second = [String(readServed("@FORECAST@")), JSON.stringify(readSiteJson("prices.json"))];
const later = String(readServed("@FORECAST@", clock));
console.log(JSON.stringify({ same: first.join() === second.join(), moves: later !== first[0] }));
"""


@needs_node
def test_two_loads_a_minute_apart_get_the_same_data(tmp_path: Path) -> None:
    script = tmp_path / "one_now.mjs"
    script.write_text(
        ONE_NOW.replace("@HELPER@", (TESTS / HELPER).as_uri()).replace(
            "@FORECAST@", (ROOT / "data" / "forecast.json").as_posix()
        ),
        encoding="utf-8",
    )
    got = subprocess.run(
        [NODE, str(script)], capture_output=True, text=True, timeout=60, check=False
    )
    assert got.returncode == 0, got.stderr
    assert json.loads(got.stdout) == {"same": True, "moves": True}


def _generator():
    spec = importlib.util.spec_from_file_location(
        "make_site_data", TESTS / "fixtures" / "make_site_data.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules["make_site_data"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_the_committed_fixtures_are_what_the_generator_writes(tmp_path: Path) -> None:
    gen = _generator()
    gen.OUT = tmp_path
    gen.main()
    committed = TESTS / "fixtures" / "site_data"
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(p.name for p in committed.iterdir())
    for p in tmp_path.iterdir():
        assert p.read_bytes() == (committed / p.name).read_bytes(), (
            f"{p.name}: run make_site_data.py"
        )


def test_the_fixtures_hold_invented_rates() -> None:
    prices = json.loads((TESTS / "fixtures/site_data/prices.json").read_text(encoding="utf-8"))
    assert (
        100 <= len(prices) <= 400
    )  # small, but long enough for the longest chart range a test uses
    assert all(9000 <= r["22k"] <= 11000 for r in prices)  # a made-up level around 10000
    silver = json.loads((TESTS / "fixtures/site_data/silver_rate.json").read_text(encoding="utf-8"))
    assert 90000 <= silver["per_kg"] <= 110000


# ---- the workflow ---------------------------------------------------------------------------------
def _steps(job: str) -> list[dict]:
    return LINT["jobs"][job]["steps"]


def _step(job: str, sid: str) -> dict:
    return next(s for s in _steps(job) if s.get("id") == sid)


def test_pwa_js_records_reads_in_its_test_step_and_checks_the_record_without_blocking() -> None:
    run = next(s for s in _steps("pwa-js") if s.get("name") == "Run PWA pure-function tests")
    assert "tests/helpers/no_live_data.cjs" in run["env"]["NODE_OPTIONS"]
    assert run["env"]["NO_LIVE_DATA"] == "record"
    assert (
        run["env"]["NO_LIVE_DATA_OUT"] == _step("pwa-js", "no_live_data")["env"]["NO_LIVE_DATA_OUT"]
    )
    check = _step("pwa-js", "no_live_data")
    assert check["continue-on-error"] is True and check["if"] == "always()"
    assert "test -s" in check["run"] or "-s " in check["run"]
    assert _steps("pwa-js")[-1]["id"] == "nonblocking_report"  # tests/test_nonblocking_visible.py


def test_pwa_headless_records_only_after_the_installs_and_checks_without_blocking() -> None:
    steps = _steps("pwa-headless")
    names = [s.get("name", "") for s in steps]  # a `uses:` step may have none
    on = next(i for i, s in enumerate(steps) if "no_live_data.cjs" in s.get("run", ""))
    installs = [i for i, n in enumerate(names) if n.startswith("Install")]
    first_test = next(i for i, n in enumerate(names) if n.startswith("Run "))
    assert max(installs) < on < first_test, (
        "NODE_OPTIONS must not reach npm ci or playwright install"
    )
    assert "GITHUB_ENV" in steps[on]["run"] and "NO_LIVE_DATA=record" in steps[on]["run"]
    assert "env" not in LINT["jobs"]["pwa-headless"] and "env" not in LINT["jobs"]["pwa-js"]
    check = _step("pwa-headless", "no_live_data")
    assert check["continue-on-error"] is True and check["if"] == "always()"
    assert steps[-1]["id"] == "nonblocking_report" and steps.index(check) == len(steps) - 2
