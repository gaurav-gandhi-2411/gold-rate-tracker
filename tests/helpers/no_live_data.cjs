// tests/helpers/no_live_data.cjs -- finds a JS test that reads the repo's live data.
//
// Files in data/ change every few hours. A test that reads one passes today and fails tomorrow without any code
// change (test_silver_headless.js did, 2026-12-30). Loaded into every test process:
//
//   NODE_OPTIONS="--require ./tests/helpers/no_live_data.cjs" node tests/test_x.js
//
// It watches the reads this process makes (a browser test's own web server included) and, if any was live data,
// names the files and makes the process fail. A test must serve or build its own data instead.
// NO_LIVE_DATA=record only writes the names (one JSON line per process) to NO_LIVE_DATA_OUT.
"use strict";
const fs = require("node:fs");
const path = require("node:path");

const ROOT = path.resolve(__dirname, "..", "..");
const DATA = path.join(ROOT, "data") + path.sep;
// Fixed files: no workflow writes them, so reading them is not reading live data.
const FIXED = new Set(["README.md", "events_calendar.json", "duty_cbic.json"]);
const seen = new Set();

function note(file) {
  let p = file;
  if (p instanceof URL) p = require("node:url").fileURLToPath(p);
  if (Buffer.isBuffer(p)) p = p.toString();
  if (typeof p !== "string") return; // an open file number: its open() was seen
  p = path.resolve(p);
  // Windows paths differ in case without meaning anything else.
  const same = (a, b) => (process.platform === "win32" ? a.toLowerCase() === b.toLowerCase() : a === b);
  if (same(p, DATA.slice(0, -1))) return void seen.add("(the whole data/ directory)"); // a copy of the folder
  if (!same(p.slice(0, DATA.length), DATA)) return;
  const rel = path.relative(path.join(ROOT, "data"), p).split(path.sep).join("/");
  if (!FIXED.has(rel)) seen.add(rel);
}

// Every way this process can take a file's content: read, stream, open, or copy (a copy of data/ into a
// temp "deploy" read it just the same: test_sw_update_headless.js did). Listing names or existsSync is not a read.
for (const [owner, names] of [
  [fs, ["readFileSync", "readFile", "createReadStream", "openSync", "open", "copyFileSync", "copyFile", "cpSync", "cp"]],
  [fs.promises, ["readFile", "open", "copyFile", "cp"]],
]) {
  for (const name of names) {
    const real = owner[name];
    if (typeof real !== "function") continue; // an older Node without fs.cp
    owner[name] = function (file, ...rest) {
      note(file);
      return real.call(this, file, ...rest);
    };
  }
}
require("node:module").syncBuiltinESMExports(); // `import { readFileSync } from "node:fs"` sees the same functions

process.on("exit", () => {
  if (!seen.size) return;
  const test = path.relative(ROOT, process.argv[1] || "?").split(path.sep).join("/");
  const files = [...seen].sort();
  if (process.env.NO_LIVE_DATA === "record") {
    fs.appendFileSync(process.env.NO_LIVE_DATA_OUT, JSON.stringify({ test, files }) + "\n");
    return;
  }
  console.error(`LIVE DATA READ by ${test}: ${files.map((f) => "data/" + f).join(", ")}. Give the test its own data.`);
  process.exitCode = process.exitCode || 1;
});
