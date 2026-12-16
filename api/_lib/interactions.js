// Interaction checker logic (no I/O, so it can be tested offline).
//
// What it can say about a pair of the person's medicines, and nothing more:
//   mentioned        a curated high-risk pair (curatedPairs.js) that a
//                    pharmacist approved, with an approved leaflet quote shown
//                    word for word with its link.
//   known_risk       the same, with the pharmacist-approved warning line only
//                    (the leaflets name it by group, or there is no leaflet).
//   pending          anything else our matcher found. Nothing from it is
//                    shown, only "ask your pharmacist". Pairs outside the
//                    curated list always land here, even if a quote was
//                    approved, so review stays at ~170 pair decisions.
//   not_found        neither leaflet names the other. Never "safe together":
//                    leaflets name groups, not every medicine, and are not
//                    complete lists.
//   no_leaflet       one of them has no Medsafe consumer leaflet to check.
// Plus same_ingredient: both contain the same active ingredient (from our
// medicine list, not from a leaflet), the double-dose risk.
//
// Every text here is a fixed template. No model is called.

import { findNames, resolveIds } from './engine.js';
import { CURATED } from './curatedPairs.js';

export const MAX_MEDICINES = 20;

const SALTS = new Set(('hydrochloride hcl sodium potassium calcium magnesium phosphate sulfate sulphate ' +
  'maleate fumarate tartrate succinate monohydrate dihydrate trihydrate hemihydrate besylate besilate ' +
  'mesylate mesilate citrate acetate hyclate bromide hydrobromide nitrate lactate gluconate ' +
  'dipropionate propionate valerate disodium dihydrochloride embonate pamoate oxalate carbonate bicarbonate chloride').split(' '));

function baseKey(key) {
  const parts = String(key || '').split('-');
  while (parts.length > 1 && SALTS.has(parts[parts.length - 1])) parts.pop();
  return parts.join('-');
}

// Active ingredients of a medicine, from its key: "paracetamol-with-codeine-phosphate"
// -> ["paracetamol", "codeine"].
export function ingredients(cat, id) {
  const m = cat.meds.get(Number(id));
  if (!m) return [];
  return String(m.key).split('-with-').map(baseKey);
}

function pretty(s) {
  const t = String(s || '').trim();
  return t ? t[0].toUpperCase() + t.slice(1) : t;
}

// One of the person's saved names -> the medicine(s) it means, the same way
// the Learn quiz does: an exact name, or a misspelling we are sure of.
export function resolveEntry(cat, name) {
  const { exact, fuzzy } = findNames(cat, name);
  const hit = exact[0] || fuzzy.find((f) => f.sure);
  if (!hit) return { name, matched: false };
  const r = resolveIds(cat, hit.ids);
  const ids = r.kind === 'one' ? r.group : r.kind === 'choose' ? r.ids : [];
  if (!ids.length) return { name, matched: false };
  const generic = [...new Set(ids.map((id) => cat.meds.get(id)?.generic_name).filter(Boolean))];
  const leaflets = ids.flatMap((id) => (cat.docsByMed.get(id) || [])
    .filter((d) => !d.withdrawn_at && (d.source_type || 'cmi') === 'cmi'));
  return {
    name,
    matched: true,
    display: pretty(name),
    generic: generic.join(' / '),
    ids,
    ingredients: [...new Set(ids.flatMap((id) => ingredients(cat, id)))],
    leaflet_url: leaflets[0]?.source_url || null,
    has_leaflet: leaflets.length > 0,
  };
}

const ASK = 'Ask your pharmacist before you take them together.';

const pairKey = (x, y) => [baseKey(x), baseKey(y)].sort().join('|');

// The curated pairs touching any ingredient of A with any ingredient of B.
export function curatedFor(A, B, curated = CURATED) {
  const map = new Map();
  for (const p of curated?.pairs || []) {
    const k = pairKey(p.a, p.b);
    if (!map.has(k)) map.set(k, []);
    map.get(k).push(p);
  }
  const out = [];
  for (const x of A.ingredients) for (const y of B.ingredients) out.push(...(map.get(pairKey(x, y)) || []));
  return out;
}
const isApproved = (p) => p.approved === true && !!String(p.approved_by || '').trim() && !!String(p.warning || '').trim();

export const TEXT = {
  intro: 'This shows what the official Medsafe leaflets for your medicines say about each other. ' +
    'It is not a full interaction check. Always tell your pharmacist and doctor about every medicine you take, ' +
    'including ones you buy yourself. Don’t stop or change a medicine without talking to them first.',
  help: 'If you feel unwell after taking medicines together, call Healthline free on 0800 611 116. In an emergency call 111.',
  mentioned: (a, b) => `The Medsafe leaflet for ${a} mentions ${b}. Read what it says below, and talk to your pharmacist or doctor about taking them together.`,
  known_risk: (a, b, warning) => `${a} and ${b}: ${warning} Talk to your pharmacist or doctor about taking them together, ` +
    `and don’t stop a medicine without advice.`,
  pending: (a, b) => `A pharmacist hasn’t checked ${a} and ${b} together in Pill-AI. ${ASK}`,
  not_found: (a, b) => `We didn’t find either leaflet naming the other. Leaflets often describe medicines by group ` +
    `(for example “anti-inflammatory medicines”) and don’t list every interaction, so this does NOT mean ${a} and ${b} ` +
    `are safe together. ${ASK}`,
  no_leaflet: (a, b, missing) => `We don’t have a Medsafe consumer leaflet for ${missing} to check, so we can’t say anything about ${a} and ${b}. ${ASK}`,
  same_ingredient: (a, b, ing) => `${a} and ${b} both contain ${ing}. Taking two medicines with the same ingredient can mean ` +
    `taking too much. Check with your pharmacist before taking both.`,
  same_medicine: (a, b) => `${a} and ${b} look like the same medicine. Taking both could mean a double dose. Check with your pharmacist.`,
  unknown: (names) => `We couldn’t match ${names.join(', ')}. Check the spelling, or ask your pharmacist.`,
  too_few: 'Add at least two medicines to check them together.',
};

const label = (e) => (e.generic && e.generic.toLowerCase() !== e.display.toLowerCase()
  ? `${e.display} (${e.generic})` : e.display);

// entries: resolved entries (matched ones only); mentions: rows of
// interactions_for() for all their ids.
export function buildPairs(cat, entries, mentions, curated = CURATED) {
  const pairs = [];
  for (let i = 0; i < entries.length; i++) {
    for (let j = i + 1; j < entries.length; j++) {
      const A = entries[i], B = entries[j];
      const a = label(A), b = label(B);
      const pair = { a: A.display, b: B.display, status: null, text: '', quotes: [], same_ingredient: null,
        leaflets: [A, B].filter((e) => e.leaflet_url).map((e) => ({ medicine: e.display, url: e.leaflet_url })) };

      const sameIds = A.ids.some((id) => B.ids.includes(id));
      const shared = A.ingredients.filter((x) => B.ingredients.includes(x));
      if (sameIds && A.ingredients.length === 1 && B.ingredients.length === 1) {
        pair.same_ingredient = shared;
        pair.status = 'same_medicine';
        pair.text = TEXT.same_medicine(a, b);
        pairs.push(pair);
        continue;
      }
      if (shared.length) pair.same_ingredient = shared;

      const inA = new Set(A.ids), inB = new Set(B.ids);
      const rows = mentions.filter((m) => {
        const l = Number(m.leaflet_medicine_id), o = Number(m.other_medicine_id);
        return (inA.has(l) && inB.has(o)) || (inB.has(l) && inA.has(o));
      });
      const cur = curatedFor(A, B, curated);
      const ok = cur.filter(isApproved);
      // Quotes only for an approved curated pair: approved lines elsewhere stay hidden.
      const checked = ok.length ? rows.filter((m) => m.checked && m.quote && m.source_url) : [];
      if (ok.length) {
        const seen = new Set();
        for (const m of checked) {
          const k = m.quote.replace(/\s+/g, ' ').trim().toLowerCase();
          if (seen.has(k)) continue;
          seen.add(k);
          const fromA = inA.has(Number(m.leaflet_medicine_id));
          pair.quotes.push({ leaflet: fromA ? A.display : B.display, quote: m.quote, source_url: m.source_url });
          if (pair.quotes.length === 3) break;
        }
        const warning = [...new Set(ok.map((p) => p.warning.trim()))].join(' ');
        if (pair.quotes.length) {
          const first = inA.has(Number(checked[0].leaflet_medicine_id));
          pair.status = 'mentioned';
          pair.text = (first ? TEXT.mentioned(a, b) : TEXT.mentioned(b, a)) + ' ' + warning;
        } else {
          pair.status = 'known_risk';
          pair.text = TEXT.known_risk(a, b, warning);
        }
      } else if (rows.length || cur.length) {
        pair.status = 'pending';
        pair.text = TEXT.pending(a, b);
      } else if (!A.has_leaflet || !B.has_leaflet) {
        pair.status = 'no_leaflet';
        pair.text = TEXT.no_leaflet(a, b, [A, B].filter((e) => !e.has_leaflet).map(label).join(' or '));
      } else {
        pair.status = 'not_found';
        pair.text = TEXT.not_found(a, b);
      }
      if (pair.same_ingredient) pair.text = TEXT.same_ingredient(a, b, shared.join(' and ')) + ' ' + pair.text;
      pairs.push(pair);
    }
  }
  // Most important first: same medicine, approved quotes, then the rest.
  const order = { same_medicine: 0, mentioned: 1, known_risk: 1, pending: 2, no_leaflet: 3, not_found: 4 };
  return pairs.sort((x, y) => (order[x.status] - order[y.status]) || (y.same_ingredient ? 1 : 0) - (x.same_ingredient ? 1 : 0));
}

// The whole check, with the store passed in.
export async function checkInteractions(cat, store, names, curated = CURATED) {
  const list = [...new Set((names || []).map((n) => String(n || '').trim().slice(0, 120)).filter(Boolean))]
    .slice(0, MAX_MEDICINES);
  const resolved = list.map((n) => resolveEntry(cat, n));
  const entries = resolved.filter((e) => e.matched);
  const unknown = resolved.filter((e) => !e.matched).map((e) => e.name);
  const base = {
    intro: TEXT.intro, help: TEXT.help,
    medicines: entries.map((e) => ({ name: e.display, generic: e.generic, leaflet_url: e.leaflet_url })),
    unknown, unknown_text: unknown.length ? TEXT.unknown(unknown) : null,
  };
  if (entries.length < 2) return { status: 'too_few', ...base, pairs: [], text: TEXT.too_few };
  const ids = [...new Set(entries.flatMap((e) => e.ids))];
  const mentions = await store.getInteractions(ids);
  return { status: 'ok', ...base, pairs: buildPairs(cat, entries, mentions, curated) };
}
