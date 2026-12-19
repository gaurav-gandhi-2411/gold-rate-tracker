// tests/helpers/narrowing_fixture.js -- the narrowing-range card's test fixture, rebased in time.
//
// tests/fixtures/forecast_narrowing.json carries fixed 2026-12-20 timestamps. The card hides itself
// when issued_at is older than 3 h, so every test shifts ALL of the block's times by one delta so that
// issued_at lands `issuedAgoMs` before `nowMs`. hours_to_fix is a difference of two shifted times and
// so stays consistent. Each call returns a fresh deep copy a test may mutate.

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const FIXTURE = JSON.parse(fs.readFileSync(path.join(ROOT, "tests", "fixtures", "forecast_narrowing.json"), "utf8"));

const shift = (iso, delta) => new Date(Date.parse(iso) + delta).toISOString();

export function narrowingBlock(nowMs = Date.now(), issuedAgoMs = 5 * 60 * 1000) {
  const block = structuredClone(FIXTURE.narrowing);
  const delta = nowMs - issuedAgoMs - Date.parse(block.issued_at);
  block.issued_at = shift(block.issued_at, delta);
  block.target_fix_at = shift(block.target_fix_at, delta);
  for (const s of block.slots) s.issue_at = shift(s.issue_at, delta);
  if (block.next_issue_at) block.next_issue_at = shift(block.next_issue_at, delta);
  return block;
}
