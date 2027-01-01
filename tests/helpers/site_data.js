// tests/helpers/site_data.js -- the site's data/ files for tests, from invented committed fixtures.
//
// Bots rewrite data/ every few hours, so a test that reads it can go red with no code change
// (test_silver_headless.js did on 2026-12-30). A test's own web server and its direct reads call
// readServed()/readSiteJson() instead: a path under data/ is answered from tests/fixtures/site_data/<same
// name> (made by tests/fixtures/make_site_data.py), a name with no fixture is a 404 like a file that is not
// served, and every other path is read unchanged. tests/helpers/no_live_data.cjs fails a test that reads
// data/ anyway; tests/test_no_live_data.py checks that each test uses this helper.
//
// The page hides or marks stale data, so the fixture's "now" (_anchor.json) is moved to the real now.
// Full timestamps move by one exact delta, so ages and gaps between them are kept. A date-only string moves
// by whole BUSINESS days, so the fixture's newest IBJA day becomes the latest weekday up to today (India):
// "the day of the fix" is never stale and never in the future, and a weekday stays a weekday, which the
// silver chart needs (it refuses a weekend row). A whole-week shift would make the newest day up to six
// days old; a calendar-day shift would put rows on weekends. The fixture writes weekdays only (make_site_data.py).
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const DATA = path.join(ROOT, "data");
const FIXTURES = path.join(ROOT, "tests", "fixtures", "site_data");
// Fixed files that no workflow rewrites (also exempt in no_live_data.cjs): read as they are.
const FIXED = new Set(["README.md", "events_calendar.json", "duty_cbic.json"]);
// The "now" of the whole test run, read once. Read per request, two loads of a page on either side of a
// minute change showed "checked 12:31 PM" and "checked 12:32 PM" (lint run 52920138986, 2026-12-31).
const STARTED = Date.now();
const DAY = 86400000;
const IST = 330 * 60000;
const DATE = /^\d{4}-\d{2}-\d{2}$/;
const STAMP = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})?$/;

const istDay = (ms) => Math.floor((ms + IST) / DAY); // whole India days since 1970-01-01
// Weekdays are counted from 1970-01-05, a Monday (day 4): five to a week. A weekend day counts as the Friday before it.
const bizIndex = (day) => { const n = day - 4; const w = Math.floor(n / 7); return w * 5 + Math.min(n - 7 * w, 4); };
const isWeekend = (day) => ((day - 4) % 7 + 7) % 7 >= 5;
const bizDay = (i) => 4 + 7 * Math.floor(i / 5) + (i - 5 * Math.floor(i / 5)); // the day of weekday number i

// The fixture name for a path under data/, or null for any other path (and for the fixed files).
function fixtureName(p) {
  const rel = path.relative(DATA, path.resolve(p));
  if (rel.startsWith("..") || path.isAbsolute(rel) || FIXED.has(rel)) return null;
  return rel.split(path.sep).join("/");
}

/** The path to read for `p`: the fixture for a data/ file, `p` itself otherwise. */
export function siteDataPath(p) {
  const name = fixtureName(p);
  return name === null ? p : path.join(FIXTURES, name);
}

function shifted(value, delta, biz) {
  if (Array.isArray(value)) return value.map((v) => shifted(v, delta, biz));
  if (value && typeof value === "object") {
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, shifted(v, delta, biz)]));
  }
  if (typeof value !== "string") return value;
  if (DATE.test(value)) {
    const day = Date.parse(value) / DAY;
    const to = isWeekend(day) ? day + 7 * Math.floor(biz / 5) : bizDay(bizIndex(day) + biz); // no weekend in the fixture
    return new Date(to * DAY).toISOString().slice(0, 10);
  }
  if (!STAMP.test(value)) return value;
  const hasZone = /(Z|[+-]\d{2}:\d{2})$/.test(value);
  const t = Date.parse(hasZone ? value : value + "Z") + delta;
  const iso = new Date(t).toISOString();
  if (/[+-]\d{2}:\d{2}$/.test(value)) return iso.replace(".000Z", "+00:00"); // an offset form: same instant, in UTC
  return hasZone ? iso : iso.slice(0, -1);
}

/** The fixture `name` (e.g. "forecast.json") parsed, with its dates and times moved to `nowMs`. */
export function readSiteJson(name, nowMs = STARTED) {
  const anchor = Date.parse(JSON.parse(fs.readFileSync(path.join(FIXTURES, "_anchor.json"), "utf8")).anchor_utc);
  const delta = nowMs - 120000 - anchor; // newest reading is two minutes old
  const biz = bizIndex(istDay(nowMs)) - bizIndex(istDay(anchor)); // the latest weekday up to today is the newest fix
  return shifted(JSON.parse(fs.readFileSync(path.join(FIXTURES, name), "utf8")), delta, biz);
}

/** What a test's web server answers for `p`. Throws ENOENT (a 404) like fs.readFileSync would. */
export function readServed(p, nowMs = STARTED) {
  const name = fixtureName(p);
  if (name === null) return fs.readFileSync(p);
  if (!name.endsWith(".json") || name.includes("/")) return fs.readFileSync(path.join(FIXTURES, name));
  return Buffer.from(JSON.stringify(readSiteJson(name, nowMs)));
}

/** True when the page is served a data/ file called `name`: the fixture exists. */
export const siteDataExists = (name) => fs.existsSync(path.join(FIXTURES, name));
