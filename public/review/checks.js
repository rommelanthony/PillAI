// Pure helpers for the review page (also run by tests/review_checks.test.mjs).

const UNIT = '(?:mg|mcg|micrograms?|µg|g|kg|mL|ml|L|units?|IU|%|mmol|hours?|hrs?|days?|weeks?|months?|years?|times?|doses?|tablets?|capsules?|puffs?|drops?)';
const NUM_RE = new RegExp(`(\\d+(?:[.,]\\d+)?)(?:\\s*(?:-|–|to)\\s*(\\d+(?:[.,]\\d+)?))?(\\s*${UNIT}\\b)?`, 'gi');

const norm = (n) => n.replace(',', '.').replace(/\.0+$/, '');

// Every number the source mentions, normalised ("7,5" -> "7.5", "10.0" -> "10").
export function sourceNumbers(text) {
  const out = new Set();
  for (const m of String(text || '').matchAll(/\d+(?:[.,]\d+)?/g)) out.add(norm(m[0]));
  return out;
}

// Numbers in the answer that never appear in the leaflet. A dose figure the
// leaflet doesn't contain is the most common way a generated answer goes wrong.
// Returns [{ start, end, text }] spans in `answer`.
export function numbersNotInSource(answer, source) {
  const have = sourceNumbers(source);
  const spans = [];
  for (const m of String(answer || '').matchAll(NUM_RE)) {
    const nums = [m[1], m[2]].filter(Boolean).map(norm);
    // Small counts ("1 or 2 tablets", "step 3") are noise; small amounts with a
    // measuring unit ("2 mg", "1 mL") are not.
    const measured = /^\s*(mg|mcg|micro|µg|g|kg|ml|l|unit|iu|%|mmol)/i.test(m[3] || '');
    if (!measured && nums.every((n) => Number(n) <= 3)) continue;
    if (nums.some((n) => !have.has(n))) spans.push({ start: m.index, end: m.index + m[0].length, text: m[0].trim() });
  }
  return spans;
}

// Where `needle` sits in `hay`, ignoring differences in whitespace and case.
// Returns { start, end } in `hay`, or null.
export function findLoose(hay, needle) {
  hay = String(hay || ''); needle = String(needle || '').trim();
  if (!needle) return null;
  const words = needle.split(/\s+/).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  if (words.length > 200) return null;
  const m = new RegExp(words.join('\\s+'), 'i').exec(hay);
  return m ? { start: m.index, end: m.index + m[0].length } : null;
}

// Every case-insensitive occurrence of `term` in `hay` as { start, end }.
export function findAll(hay, term) {
  hay = String(hay || ''); term = String(term || '').trim();
  if (term.length < 3) return [];
  const re = new RegExp(term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi');
  return [...hay.matchAll(re)].map((m) => ({ start: m.index, end: m.index + m[0].length }));
}

// Split `text` into [{ text, cls }] pieces for the given spans (non-overlapping
// after sorting; later overlaps are dropped).
export function pieces(text, spans) {
  text = String(text || '');
  const sorted = [...spans].sort((a, b) => a.start - b.start);
  const out = [];
  let at = 0;
  for (const s of sorted) {
    if (s.start < at) continue;
    if (s.start > at) out.push({ text: text.slice(at, s.start) });
    out.push({ text: text.slice(s.start, s.end), cls: s.cls || 'hit' });
    at = s.end;
  }
  if (at < text.length) out.push({ text: text.slice(at) });
  return out;
}
