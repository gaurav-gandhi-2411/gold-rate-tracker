// Writes reports/lang_<code>/items.json: every string of i18n-<code>.js next to its English, as the reader
// sees it, for the blind judging in scripts/lang_judge.py.
//
//   node scripts/lang_items.js ta
//
// A string that takes values is rendered with visible placeholders ("{delta}"); one that does arithmetic on a
// value (or picks between sentences) is rendered with the invented values in CASES instead.
"use strict";
const fs = require("fs");
const path = require("path");

const ROOT = path.resolve(__dirname, "..");
const code = process.argv[2];
if (!/^[a-z]{2}$/.test(code || "")) { console.error("usage: node scripts/lang_items.js <language code>"); process.exit(2); }

const read = (f) => fs.readFileSync(path.join(ROOT, f), "utf8");
const stub = "const localStorage={getItem(){return null},setItem(){}};const navigator={languages:['en']};" +
  "const document={documentElement:{getAttribute(){return null},dataset:{}}};";
// eslint-disable-next-line no-new-func -- the repo's own two files, read from this checkout
const { STRINGS, setLang } = new Function(
  `${stub}${read("i18n.js")}\n${read(`i18n-${code}.js`)}\nreturn { STRINGS, setLang: (l) => { currentLang = l; } };`)();

const since = (l) => STRINGS[l].sinceYesterday;
const onDate = (l) => STRINGS[l].sinceDate({ date: "{date}" });
const silver = [(l) => ({ delta: "{delta}", pct: "{pct}", since: since(l) }), (l) => ({ delta: "{delta}", pct: "{pct}", since: onDate(l) })];
const CASES = {
  firstVisitText: [() => null, () => ({ hours: "{hours}", days: "{days}", longestHours: "{longestHours}", asOf: "{asOf}" })],
  trackRecordCaption: [() => ({ retro: 41, live: 12 }), () => ({ retro: 41, live: 0 }), () => ({ retro: 0, live: 12 }), () => ({})],
  reliabilityCoverage: [() => ({ pct: 78 })],
  calibrationConfidenceAppend: [() => ({ amount: "{amount}", coverage: 78, n: 60 }), () => ({ amount: "{amount}" })],
  longHistoryTooltip: [() => ({ value: "{value}", n: 1, min: "{min}", max: "{max}" }), () => ({ value: "{value}", n: 7, min: "{min}", max: "{max}" })],
  verdictReasonDown: [() => ({ delta: "{delta}", avgDelta: "{avgDelta}" }), () => ({ delta: "{delta}", avgDelta: null })],
  verdictReasonUp: [() => ({ delta: "{delta}", avgDelta: "{avgDelta}" }), () => ({ delta: "{delta}", avgDelta: null })],
  verdictReasonFlatMoved: [(l) => ({ amount: "{amount}", dirWord: STRINGS[l].dirWordUp }), (l) => ({ amount: "{amount}", dirWord: STRINGS[l].dirWordDown })],
  weekTextMoved: [(l) => ({ amount: "{amount}", dirWord: STRINGS[l].dirWordUp })],
  verdictReasonFlatDayMove: [
    (l) => ({ amount: "{amount}", dayWord: STRINGS[l].dayWordUp, weekText: STRINGS[l].weekTextBarely, since: since(l) }),
    (l) => ({ amount: "{amount}", dayWord: STRINGS[l].dayWordDown, weekText: STRINGS[l].weekTextMoved({ amount: "{week}", dirWord: STRINGS[l].dirWordUp }), since: onDate(l) }),
  ],
  cmpCheaperThan: [(l) => ({ avgLabel: STRINGS[l].avgLabel7d })],
  cmpPricierThan: [(l) => ({ avgLabel: STRINGS[l].avgLabel30d })],
  driverHeadline: [
    (l) => ({ lead: STRINGS[l].driverWeekUp({ total: "{total}" }), first: STRINGS[l].driverPartGoldAdded({ gold: "{gold}" }), second: STRINGS[l].driverPartRupeeTookOff({ inr: "{inr}" }) }),
    (l) => ({ lead: STRINGS[l].driverWeekDown({ total: "{total}" }), first: STRINGS[l].driverPartGoldTookOff({ gold: "{gold}" }), second: STRINGS[l].driverPartRupeeAdded({ inr: "{inr}" }) }),
    (l) => ({ lead: STRINGS[l].driverWeekUp({ total: "{total}" }), first: STRINGS[l].driverPartGoldAdded({ gold: "{gold}" }), second: STRINGS[l].driverPartRupeeFlat }),
  ],
  driverRupeeWeakened: [(l) => ({ pct: "{pct}", mechanism: STRINGS[l].driverMechanismWeaker })],
  driverRupeeStrengthened: [(l) => ({ pct: "{pct}", mechanism: STRINGS[l].driverMechanismStronger })],
  sparklineAria: [(l) => ({ delta: "{delta}", dir: STRINGS[l].trendDirUp }), (l) => ({ delta: "{delta}", dir: STRINGS[l].trendDirDown })],
  silverUp: silver, silverDown: silver, silverSame: silver,
};
// Fragments: judged inside the sentence above that uses them, never alone.
const FRAGMENTS = new Set(["driverMechanismWeaker", "driverMechanismStronger", "driverPartGoldFlat", "dayWordUp", "dayWordDown",
  "dirWordUp", "dirWordDown", "dirWordUnchanged", "weekTextBarely", "trendDirUp", "trendDirDown"]);

const holes = () => new Proxy({}, { get: (_t, name) => (typeof name === "string" ? `{${name}}` : undefined) });
const plain = (s) => s.replace(/<a [^>]*>/g, "<a>").trim();

function kindOf(key, text) {
  if (/AriaLabel|Aria$/.test(key)) return "screen-reader label";
  if (/Heading|^eyebrow$|Eyebrow$/.test(key)) return "heading";
  if (/^nav|Btn|^share(Label|CopyLink)$|^dismiss/.test(key)) return "button";
  if (/^banner|^offline|^err/.test(key)) return "banner";
  return text.length < 40 ? "label" : "sentence";
}

const items = [];
for (const key of Object.keys(STRINGS[code])) {
  if (FRAGMENTS.has(key)) continue;
  if (!(key in STRINGS.en)) throw new Error(`${key} is not an English key`);
  const cases = CASES[key] || [holes];
  cases.forEach((make, i) => {
    const say = (l) => {
      setLang(l);
      const v = STRINGS[l][key];
      const out = plain(typeof v === "function" ? v(make(l)) : v);
      if (!out || /undefined|NaN|\[object/.test(out)) throw new Error(`${l}.${key} renders as "${out}"`);
      return out;
    };
    const en = say("en");
    items.push({ id: cases.length > 1 ? `${key}#${i + 1}` : key, kind: kindOf(key, en), en, text: say(code) });
  });
}
fs.writeFileSync(path.join(ROOT, "reports", `lang_${code}`, "items.json"), JSON.stringify(items, null, 1) + "\n", "utf8");
const missing = Object.keys(STRINGS.en).filter((k) => !(k in STRINGS[code]));
console.log(`${items.length} lines from ${Object.keys(STRINGS[code]).length} strings; no ${code} string for: ${missing.join(", ")}`);
