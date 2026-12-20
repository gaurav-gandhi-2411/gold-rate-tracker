// tests/helpers/narrowing_validate_cli.js -- runs the REAL app.js narrowingValidate on a JSON file, so
// tests/test_narrowing_block.py can check that what the Python producer (ml/narrowing_block.py) writes
// is exactly what the page accepts. Prints "valid" or "invalid"; exit code 0 either way, 2 on bad usage.
//
// Usage: node tests/helpers/narrowing_validate_cli.js <file with a JSON array of blocks> <nowMs>
// Prints one line per block.

import { readFileSync } from "node:fs";
import { loadApp } from "./load_app.js";

const [file, nowArg] = process.argv.slice(2);
const nowMs = Number(nowArg);
if (!file || !Number.isFinite(nowMs)) {
  console.error("usage: narrowing_validate_cli.js <blocks.json> <nowMs>");
  process.exit(2);
}
const blocks = JSON.parse(readFileSync(file, "utf8"));
const ctx = loadApp({ nowMs });
const validate = ctx.pure("narrowingValidate");
for (const b of blocks) console.log(validate(b, nowMs) ? "valid" : "invalid");
ctx.dispose();
