// Reads the text OCR found on a pharmacy-dispensed label and turns it into
// fields for the user to check. Pure functions, no network, no storage.
//
// Safety rule: no best guesses. Each field comes back in one of three states:
//   found   - exactly one clear reading; shown filled in, still needs a tick
//   choose  - several readings; shown as options, none picked for the user
//   missing - nothing clear; shown empty for the user to type in
// The user must confirm every field before anything is saved.

const NUM_WORDS = {
  one: 1, two: 2, three: 3, four: 4, five: 5, six: 6,
  half: 0.5, '½': 0.5, 'one half': 0.5, 'a half': 0.5,
};

const field = (state, value = null, options = [], source = '') => ({ state, value, options, source });
const found = (value, source) => field('found', value, [], source);
const choose = (options) => field('choose', null, options);
const missing = () => field('missing');

const norm = (s) => String(s || '').toLowerCase().normalize('NFKD').replace(/[^a-z0-9%½.]+/g, ' ').replace(/\s+/g, ' ').trim();
const uniq = (arr) => [...new Set(arr)];

function splitLines(text) {
  return String(text || '').split(/\r?\n/).map((l) => l.replace(/\s+/g, ' ').trim()).filter(Boolean);
}

// ---------------------------------------------------------------- medicine

// Index the bundled name table: [{ g: generic, n?: [brand/alias names] }].
// A name can point to more than one medicine (e.g. "Metoprolol" is an alias of
// both the succinate and the tartrate). Those stay ambiguous unless a longer,
// more specific name on the label settles it.
export function buildNameIndex(table) {
  const byName = new Map();
  for (const row of table || []) {
    for (const name of [row.g, ...(row.n || [])]) {
      const key = norm(name);
      if (!key) continue;
      if (!byName.has(key)) byName.set(key, { name, generics: new Set() });
      byName.get(key).generics.add(row.g);
    }
  }
  return [...byName.entries()].map(([key, v]) => ({ key, name: v.name, generics: [...v.generics] }))
    .sort((a, b) => b.key.length - a.key.length);
}

const STRENGTH_RE = /(\d+(?:\.\d+)?)\s?(mg|mcg|micrograms?|g|ml|%|units?|iu)\b/i;

export function matchMedicine(lines, index) {
  const normLines = lines.map((l) => ` ${norm(l)} `);
  const hits = [];
  for (const entry of index) {
    // Very short names ("Yaz", "Tmp", "Beta") are too easy to hit by accident.
    // Names of 3 letters or fewer never auto-match; 4-letter names only count
    // on a line that also carries a strength (the product line of a label).
    if (entry.key.length <= 3) continue;
    for (let i = 0; i < normLines.length; i++) {
      if (!normLines[i].includes(` ${entry.key} `)) continue;
      if (entry.key.length === 4 && !STRENGTH_RE.test(lines[i])) continue;
      hits.push({ ...entry, line: i });
    }
  }
  if (!hits.length) return { field: missing(), hits };

  // Drop hits that sit inside a longer hit on the same line ("metformin" inside
  // "apo metformin"); the longer one is more specific.
  const kept = hits.filter((h) => !hits.some((o) => o !== h && o.line === h.line
    && o.key.length > h.key.length && ` ${o.key} `.includes(` ${h.key} `)));

  // A medicine every hit agrees on, or the single medicine a specific name
  // narrows an ambiguous alias down to.
  let candidates = uniq(kept.flatMap((h) => h.generics));
  const specific = kept.filter((h) => h.generics.length === 1);
  if (candidates.length > 1 && specific.length) {
    const s = uniq(specific.map((h) => h.generics[0]));
    if (s.length === 1 && kept.every((h) => h.generics.includes(s[0]))) candidates = s;
  }
  if (candidates.length === 1) {
    const best = kept.find((h) => h.generics.length === 1) || kept[0];
    return { field: found({ name: best.name, generic: candidates[0] }, lines[best.line]), hits };
  }
  return {
    field: choose(candidates.sort().map((g) => ({ name: g, generic: g }))),
    hits,
  };
}

// Fuzzy fallback for OCR slips ("Metf0rmin"). Only ever offers options; it
// never fills the field in.
export function fuzzyCandidates(lines, index, max = 4) {
  const words = uniq(lines.flatMap((l) => norm(l).split(' ')).filter((w) => w.length >= 6 && /[a-z]/.test(w)));
  const scored = [];
  for (const entry of index) {
    if (entry.key.length < 6 || entry.key.includes(' ')) continue;
    for (const w of words) {
      const d = editDistance(w, entry.key);
      if (d > 0 && d <= Math.max(1, Math.floor(entry.key.length / 6))) scored.push({ d, entry });
    }
  }
  scored.sort((a, b) => a.d - b.d);
  const out = [];
  for (const { entry } of scored) {
    for (const g of entry.generics) if (!out.some((o) => o.generic === g)) out.push({ name: entry.name, generic: g });
    if (out.length >= max) break;
  }
  return out.slice(0, max);
}

function editDistance(a, b) {
  if (Math.abs(a.length - b.length) > 2) return 99;
  const prev = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    let diag = prev[0];
    prev[0] = i;
    for (let j = 1; j <= b.length; j++) {
      const tmp = prev[j];
      prev[j] = Math.min(prev[j] + 1, prev[j - 1] + 1, diag + (a[i - 1] === b[j - 1] ? 0 : 1));
      diag = tmp;
    }
  }
  return prev[b.length];
}

// ---------------------------------------------------------------- strength

export function parseStrength(lines) {
  const re = /(\d+(?:\.\d+)?)\s?(mg|mcg|micrograms?|g|ml|%|units?|iu)(\s?\/\s?\d*(?:\.\d+)?\s?(?:ml|dose|actuation|g))?\b/gi;
  const all = [];
  for (const line of lines) {
    if (/\b(qty|quantity|take|use|apply|inhale|give)\b/i.test(line)) continue; // dose, not strength
    for (const m of line.matchAll(re)) {
      const unit = m[2].toLowerCase().replace(/^micrograms?$/, 'mcg').replace(/^units?$/, 'units');
      all.push({ value: `${m[1]} ${unit}${m[3] ? m[3].replace(/\s+/g, '').toLowerCase() : ''}`.trim(), line });
    }
  }
  const values = uniq(all.map((a) => a.value));
  if (values.length === 1) return found(values[0], all[0].line);
  if (values.length > 1) return choose(values);
  return missing();
}

// ---------------------------------------------------------------- directions

const VERB_RE = /^(take|use|apply|inhale|insert|instil|instill|place|chew|dissolve|inject|spray|give|suck)\b/i;

export function findDirections(lines) {
  const i = lines.findIndex((l) => VERB_RE.test(l));
  if (i < 0) {
    const j = lines.findIndex((l) => /\b(daily|times a day|every \d+ hours|at night|in the morning)\b/i.test(l));
    return j < 0 ? missing() : found(lines[j], lines[j]);
  }
  // Directions often wrap onto a second line ("Take ONE tablet" / "TWICE daily").
  let text = lines[i];
  const next = lines[i + 1];
  if (next && !VERB_RE.test(next) && /^(once|twice|three|four|daily|every|in the|at night|at bedtime|with|after|before|when|as needed|morning|night|\d+ times)/i.test(next)) {
    text = `${text} ${next}`;
  }
  return found(text, text);
}

export function parseFrequency(directions) {
  const d = ` ${norm(directions).replace(/\./g, '')} `; // "b.d." -> "bd"
  if (!d.trim()) return missing();
  if (/\b(as needed|when needed|when required|as required|prn|if needed)\b/.test(d)
    && !/\b(daily|times a day|every \d+ hours|morning|night)\b/.test(d)) return found('as needed', directions);

  const rules = [
    [4, /\b(four times|4 times|qid|qds|every 6 hours)\b/],
    [3, /\b(three times|3 times|tds|tid|every 8 hours)\b/],
    [2, /\b(twice|two times|2 times|bd|bid|every 12 hours)\b/],
    [1, /\b(once|1 time|daily|every day|each day|mane|nocte|every 24 hours)\b/],
  ];
  const hits = rules.filter(([, re]) => re.test(d)).map(([n]) => n);
  // "twice daily" hits both 2 and 1; the higher, explicit count wins.
  if (hits.length) {
    const n = Math.max(...hits);
    // Weekly or every-other-day schedules don't fit times-per-day.
    if (/\b(weekly|once a week|every week|every other day|alternate days|monthly)\b/.test(d)) return choose([n, 'not daily']);
    return found(n, directions);
  }
  const parts = ['morning', 'midday|lunch|noon', 'evening|teatime|dinner', 'night|bedtime'];
  const n = parts.filter((p) => new RegExp(`\\b(${p})\\b`).test(d)).length;
  if (n) return found(n, directions);
  return missing();
}

export function parseUnitsPerDose(directions) {
  const d = norm(directions).replace(/½/g, ' half ');
  // A range ("1-2 tablets", "one or two") is a judgement call: ask.
  if (/\b(\d+|one|two|three)\s*(to|or|-|–)\s*(\d+|two|three|four)\b/i.test(directions)) return missing();
  const m = d.match(/\b(take|use|chew|dissolve|insert|inhale|give|suck|apply|spray)\s+(a half|one half|half|one|two|three|four|five|six|\d+(?:\.\d+)?)\b/)
    || d.match(/\b(a half|one half|half|one|two|three|four|five|six|\d+(?:\.\d+)?)\s+(tablets?|tabs?|capsules?|caps?|puffs?|drops?|sachets?|patch(?:es)?|lozenges?|sprays?)\b/);
  if (!m) return missing();
  const word = m[1] && /^(take|use|chew|dissolve|insert|inhale|give|suck|apply|spray)$/.test(m[1]) ? m[2] : m[1];
  const n = NUM_WORDS[word] ?? Number(word);
  return Number.isFinite(n) && n > 0 ? found(n, directions) : missing();
}

// ---------------------------------------------------------------- quantity, repeats, date

const UNIT_WORDS = 'tablets?|tabs?|capsules?|caps?|sachets?|patch(?:es)?|lozenges?|puffs?|doses?|ml|suppositor(?:y|ies)|pessar(?:y|ies)';

export function parseQuantity(lines) {
  const vals = [];
  for (const line of lines) {
    const q = line.match(/\b(?:qty|quantity|qnty)\b\s*[:.]?\s*(\d{1,4})\b/i);
    if (q) { vals.push(Number(q[1])); continue; }
    if (VERB_RE.test(line) || /\b(each|per)\b/i.test(line)) continue; // dose instructions, not supply
    const u = line.match(new RegExp(`^\\s*(\\d{1,4})\\s*(?:x\\s*)?(${UNIT_WORDS})\\b`, 'i'));
    if (u) vals.push(Number(u[1]));
  }
  const values = uniq(vals.filter((n) => n > 0));
  if (values.length === 1) return found(values[0]);
  if (values.length > 1) return choose(values);
  return missing();
}

export function parseRepeats(lines) {
  const vals = [];
  for (const line of lines) {
    let m = line.match(/\b(?:rpts?|repeats?)\b\s*(?:left|remaining)?\s*[:.]?\s*(\d{1,2})\b(?!\s*of)/i)
      || line.match(/\b(\d{1,2})\s+repeats?\b(?!\s*of)/i);
    if (m) { vals.push(Number(m[1])); continue; }
    // "Repeat 1 of 3" is worded differently by each pharmacy system, so it's
    // left for the user rather than worked out here.
    if (/\bno repeats?\b/i.test(line)) vals.push(0);
  }
  const values = uniq(vals);
  if (values.length === 1) return found(values[0]);
  if (values.length > 1) return choose(values);
  return missing();
}

const MONTHS = { jan: 1, feb: 2, mar: 3, apr: 4, may: 5, jun: 6, jul: 7, aug: 8, sep: 9, sept: 9, oct: 10, nov: 11, dec: 12 };

export function parseDispensedDate(lines, today = new Date()) {
  const vals = [];
  for (const line of lines) {
    if (/\b(exp|expiry|expires|discard|use by|best before|dob|born)\b/i.test(line)) continue;
    for (const m of line.matchAll(/\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})\b/g)) vals.push(toIso(+m[1], +m[2], +m[3]));
    for (const m of line.matchAll(/\b(\d{1,2})\s+(jan|feb|mar|apr|may|jun|jul|aug|sept?|oct|nov|dec)[a-z]*\.?\s+(\d{2,4})\b/gi)) {
      vals.push(toIso(+m[1], MONTHS[m[2].toLowerCase()], +m[3]));
    }
  }
  const limit = new Date(today.getTime() + 864e5).toISOString().slice(0, 10);
  const values = uniq(vals.filter((v) => v && v <= limit));
  if (values.length === 1) return found(values[0]);
  if (values.length > 1) return choose(values);
  return missing();
}

function toIso(d, m, y) {
  if (y < 100) y += 2000;
  if (m < 1 || m > 12 || d < 1 || d > 31 || y < 2000 || y > 2100) return null;
  const dt = new Date(Date.UTC(y, m - 1, d));
  if (dt.getUTCDate() !== d) return null;
  return dt.toISOString().slice(0, 10);
}

// ---------------------------------------------------------------- whole label

export function parseLabel(text, index, { today = new Date() } = {}) {
  const lines = splitLines(text);
  const { field: medicine } = matchMedicine(lines, index);
  if (medicine.state === 'missing') {
    const fuzzy = fuzzyCandidates(lines, index);
    if (fuzzy.length) Object.assign(medicine, choose(fuzzy));
  }
  const directions = findDirections(lines);
  const dirText = directions.value || '';
  return {
    medicine,
    strength: parseStrength(lines),
    directions,
    unitsPerDose: dirText ? parseUnitsPerDose(dirText) : missing(),
    timesPerDay: dirText ? parseFrequency(dirText) : missing(),
    quantity: parseQuantity(lines),
    repeats: parseRepeats(lines),
    dispensedDate: parseDispensedDate(lines, today),
    lineCount: lines.length,
  };
}

// Days a confirmed supply lasts. Only from confirmed numbers; null otherwise.
export function daysOfSupply({ quantity, unitsPerDose, timesPerDay }) {
  if (![quantity, unitsPerDose, timesPerDay].every((n) => typeof n === 'number' && n > 0)) return null;
  return Math.floor(quantity / (unitsPerDose * timesPerDay));
}
