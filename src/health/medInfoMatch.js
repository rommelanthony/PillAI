// Matching a saved medicine name ("Panadol 500 mg") to one medicine in the
// /api/cards feed, on the phone. Pure functions, no I/O (tests/medinfo.test.mjs).

// Same as normalize() in api/_lib/text.js (the feed's names are normalized with it).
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

// Every run of whole words in the saved name, strength words left out.
function runsOf(saved) {
  const toks = normalize(saved).split(' ').filter((t) => t && !STRENGTH.test(t));
  const runs = new Set();
  for (let n = 1; n <= Math.min(6, toks.length); n++) {
    for (let i = 0; i + n <= toks.length; i++) runs.add(toks.slice(i, i + n).join(' '));
  }
  return runs;
}

/**
 * Which medicine does this saved name mean?
 *  { status: 'match', med }               one medicine, by its longest matching name
 *  { status: 'ambiguous', medicines[] }   two or more equally good: never guess
 *  { status: 'none' }
 */
export function matchMedicine(saved, meds) {
  const runs = runsOf(saved);
  if (!runs.size) return { status: 'none' };
  let best = 0;
  let hits = [];
  for (const m of meds || []) {
    let len = 0;
    for (const k of m.names || []) if (k && k.length >= 3 && runs.has(k) && k.length > len) len = k.length;
    if (!len) continue;
    if (len > best) { best = len; hits = [m]; } else if (len === best) hits.push(m);
  }
  if (!hits.length) return { status: 'none' };
  if (hits.length > 1) return { status: 'ambiguous', medicines: hits.map((m) => m.medicine) };
  return { status: 'match', med: hits[0] };
}

// The first paragraph of a reviewed answer ("Key points: ..."), without the
// label. The rest stays one tap away ("Read more"). Nothing is reworded.
export function keyPoint(text) {
  const first = String(text || '').trim().split(/\n\s*\n/)[0] || '';
  return first.replace(/^key points:\s*/i, '').trim();
}

// The text without the "Key points:" label, for the full view.
export function fullText(text) {
  return String(text || '').trim().replace(/^key points:\s*/i, '');
}

export function sourceLine(src) {
  if (!src) return '';
  if (src.publisher === 'Pharmac') return `Source: Pharmac${src.title ? `, "${src.title}"` : ''}${src.date ? `, retrieved ${src.date}` : ''}.`;
  const dated = src.date ? (src.date_kind === 'leaflet' ? `, dated ${src.date}` : `, retrieved ${src.date}`) : '';
  const file = src.filename ? ` (${src.filename})` : '';
  return src.kind === 'data_sheet'
    ? `Source: Medsafe Data Sheet${file}${dated}. There is no consumer leaflet for this medicine.`
    : `Source: Medsafe Consumer Medicine Information${file}${dated}.`;
}

// Last logged dose and next planned time, from this phone's own log.
export function doseTiming(med, doses, now = new Date()) {
  const mine = (doses || []).filter((d) => d.medId === med.id).map((d) => new Date(d.at)).filter((d) => d <= now);
  const last = mine.length ? new Date(Math.max(...mine.map(Number))) : null;
  let next = null;
  const times = (med.times || []).filter((t) => /^\d{2}:\d{2}$/.test(t)).sort();
  for (let add = 0; add < 2 && !next; add++) {
    for (const t of times) {
      const [h, m] = t.split(':').map(Number);
      const d = new Date(now); d.setDate(d.getDate() + add); d.setHours(h, m, 0, 0);
      if (d > now) { next = d; break; }
    }
  }
  return { last, next };
}
