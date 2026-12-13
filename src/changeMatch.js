// Matching the change feed against the medicines saved on this phone. Pure
// functions, no I/O (tests/interactions.test.mjs).

// Same as normalize() in api/_lib/text.js (tests/changes.test.mjs keeps them equal).
export function normalize(s = '') {
  return String(s)
    .normalize('NFKD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase()
    .replace(/[™®©]/g, ' ')
    .replace(/[’‘`]/g, "'")
    .replace(/'s\b/g, '')
    .replace(/[^a-z0-9]+/g, ' ')
    .trim();
}

const STRENGTH = /^(\d[\d.,/]*|\d[\d.,/]*(mg|mcg|ml|g|iu|%)|mg|mcg|microgram|micrograms|ml|iu)$/;

// Does a saved name ("Panadol 500 mg tablets") name this medicine? Whole words
// only: one of the medicine's names must appear as a run of the saved words.
export function nameMatches(saved, names) {
  const toks = normalize(saved).split(' ').filter((t) => t && !STRENGTH.test(t));
  if (!toks.length) return false;
  const runs = new Set();
  for (let n = 1; n <= Math.min(6, toks.length); n++) {
    for (let i = 0; i + n <= toks.length; i++) runs.add(toks.slice(i, i + n).join(' '));
  }
  return (names || []).some((k) => k && k.length >= 3 && runs.has(k));
}

// Changes that concern any saved medicine, each with the saved name it matched.
export function matchChanges(changes, myMeds) {
  const out = [];
  for (const c of changes || []) {
    const mine = myMeds.find((m) => nameMatches(m, c.names));
    if (mine) out.push({ ...c, mine, names: undefined });
  }
  return out;
}
