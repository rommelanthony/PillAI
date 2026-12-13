// Interaction checker and change alerts, offline on a tiny catalog.
import test from 'node:test';
import assert from 'node:assert/strict';
import { buildCatalog } from '../api/_lib/engine.js';
import { checkInteractions, buildPairs, resolveEntry } from '../api/_lib/interactions.js';
import { buildFeed } from '../api/_lib/changes.js';
import { normalize as serverNormalize } from '../api/_lib/text.js';

const U = (f) => `https://www.medsafe.govt.nz/Consumers/CMI/x/${f}`;
const slot = (id, mid, f) => ({ id, medicine_id: mid, intent: 'dose', lang: 'en', form_group: 'oral_solid', reviewed: true, is_stale: false, source_url: U(f) });
const raw = {
  medicines: [
    { id: 1, key: 'paracetamol', generic_name: 'Paracetamol' },
    { id: 4, key: 'warfarin-sodium', generic_name: 'Warfarin Sodium' },
    { id: 5, key: 'amoxicillin', generic_name: 'Amoxicillin' },
    { id: 6, key: 'ibuprofen', generic_name: 'Ibuprofen' },
    { id: 7, key: 'paracetamol-with-codeine-phosphate', generic_name: 'Paracetamol with Codeine Phosphate' },
    { id: 8, key: 'lisinopril', generic_name: 'Lisinopril' },
  ],
  names: [
    { medicine_id: 1, name: 'Panadol', kind: 'brand' },
    { medicine_id: 4, name: 'Marevan', kind: 'brand' },
    { medicine_id: 6, name: 'Nurofen', kind: 'brand' },
    { medicine_id: 7, name: 'Panadeine', kind: 'brand' },
  ],
  docs: [
    { medicine_id: 1, source_url: U('panadol.pdf'), source_filename: 'panadol.pdf', form_group: 'oral_solid', source_type: 'cmi' },
    { medicine_id: 4, source_url: U('marevan.pdf'), source_filename: 'marevan.pdf', form_group: 'oral_solid', source_type: 'cmi' },
    { medicine_id: 5, source_url: U('amoxtab.pdf'), source_filename: 'amoxtab.pdf', form_group: 'oral_solid', source_type: 'cmi' },
    { medicine_id: 6, source_url: U('nurofen.pdf'), source_filename: 'nurofen.pdf', form_group: 'oral_solid', source_type: 'cmi' },
    { medicine_id: 7, source_url: U('panadeine.pdf'), source_filename: 'panadeine.pdf', form_group: 'oral_solid', source_type: 'cmi' },
    { medicine_id: 8, source_url: U('DS_lisinopril.pdf'), source_filename: 'DS_lisinopril.pdf', form_group: 'oral_solid', source_type: 'datasheet' },
  ],
  confusables: [],
  slots: [slot(10, 1, 'panadol.pdf'), slot(40, 4, 'marevan.pdf'), slot(50, 5, 'amoxtab.pdf'), slot(60, 6, 'nurofen.pdf'), slot(70, 7, 'panadeine.pdf'), slot(80, 8, 'DS_lisinopril.pdf')],
};
const cat = buildCatalog(raw);

const MENTIONS = [
  // approved: Marevan's leaflet names Nurofen
  { leaflet_medicine_id: 4, other_medicine_id: 6, checked: true, quote: 'Some medicines may interfere with MAREVAN … NSAIDs, such as Nurofen', source_url: U('marevan.pdf'), match_kind: 'name' },
  // found, not approved: the RPC sends no text for these
  { leaflet_medicine_id: 4, other_medicine_id: 5, checked: false, quote: null, source_url: null, match_kind: 'name' },
];
const store = {
  calls: [],
  async getInteractions(ids) { this.calls.push(ids); return MENTIONS.filter((m) => ids.includes(m.leaflet_medicine_id) && ids.includes(m.other_medicine_id)); },
};
const CUR_OK = { pairs: [
  { group: 'warfarin', a: 'warfarin', b: 'ibuprofen', warning: 'Raises bleeding risk.', approved: true, approved_by: 'A Pharmacist' },
  { group: 'triple whammy', a: 'ibuprofen', b: 'lisinopril', warning: 'Can harm the kidneys.', approved: true, approved_by: 'A Pharmacist' },
  { group: 'test', a: 'warfarin', b: 'amoxicillin', warning: 'x', approved: false, approved_by: null },
] };
const CUR_NONE = { pairs: [] };
const pairOf = (r, a, b) => r.pairs.find((p) => (p.a === a && p.b === b) || (p.a === b && p.b === a));

test('approved quote is shown word for word with its leaflet link', async () => {
  const r = await checkInteractions(cat, store, ['Marevan', 'Nurofen'], CUR_OK);
  const p = pairOf(r, 'Marevan', 'Nurofen');
  assert.equal(p.status, 'mentioned');
  assert.match(p.text, /Raises bleeding risk/);
  assert.equal(p.quotes[0].quote, MENTIONS[0].quote);
  assert.equal(p.quotes[0].source_url, U('marevan.pdf'));
  assert.match(p.text, /talk to your pharmacist/i);
});

test('an unapproved match shows no leaflet text, only "ask your pharmacist"', async () => {
  const r = await checkInteractions(cat, store, ['Marevan', 'amoxicillin'], CUR_OK);
  const p = pairOf(r, 'Marevan', 'Amoxicillin');
  assert.equal(p.status, 'pending');
  assert.deepEqual(p.quotes, []);
  assert.match(p.text, /Ask your pharmacist/);
  assert.doesNotMatch(p.text, /mentions/);
});

test('nothing found never reads as "safe together"', async () => {
  const r = await checkInteractions(cat, store, ['Panadol', 'amoxicillin']);
  const p = pairOf(r, 'Panadol', 'Amoxicillin');
  assert.equal(p.status, 'not_found');
  assert.match(p.text, /does NOT mean .* are safe together/);
  assert.equal(p.leaflets.length, 2);
  for (const pr of r.pairs) assert.doesNotMatch(pr.text, /\b(no interaction|safe to take|is safe|are safe)\b(?! together\. Ask)/i);
});

test('same medicine twice and shared ingredients are flagged', async () => {
  const r = await checkInteractions(cat, store, ['Panadol', 'paracetamol', 'Panadeine']);
  assert.equal(pairOf(r, 'Panadol', 'Paracetamol').status, 'same_medicine');
  const combo = pairOf(r, 'Panadol', 'Panadeine');
  assert.deepEqual(combo.same_ingredient, ['paracetamol']);
  assert.match(combo.text, /both contain paracetamol/);
  assert.equal(r.pairs[0].status, 'same_medicine'); // most important first
});

test('a medicine with only a prescriber data sheet says there is no leaflet to check', async () => {
  const r = await checkInteractions(cat, store, ['lisinopril', 'Panadol']);
  const p = pairOf(r, 'Lisinopril', 'Panadol');
  assert.equal(p.status, 'no_leaflet');
});

test('unknown names are listed, fewer than two medicines asks for more', async () => {
  const r = await checkInteractions(cat, store, ['Panadol', 'zzzzqqq']);
  assert.equal(r.status, 'too_few');
  assert.deepEqual(r.unknown, ['zzzzqqq']);
});

test('at most 20 medicines are looked up', async () => {
  store.calls = [];
  const names = Array.from({ length: 40 }, (_, i) => `Panadol ${i}`);
  await checkInteractions(cat, store, [...names, 'Marevan']);
  // only the first 20 are kept, so Marevan (the 41st) is never looked up
  assert.equal(store.calls.length, 1);
  assert.ok(!store.calls[0].includes(4));
});

test('resolveEntry uses the same matching as the quiz', () => {
  assert.deepEqual(resolveEntry(cat, 'nurofen 200mg').ids, [6]);
  assert.equal(resolveEntry(cat, 'qwertyuiop').matched, false);
});

test('an approved quote outside the curated list stays hidden', async () => {
  const r = await checkInteractions(cat, store, ['Marevan', 'Nurofen'], CUR_NONE);
  const p = pairOf(r, 'Marevan', 'Nurofen');
  assert.equal(p.status, 'pending');
  assert.deepEqual(p.quotes, []);
});

test('an unapproved curated pair (or one with no pharmacist name) shows nothing', async () => {
  const cur = { pairs: [{ a: 'warfarin', b: 'ibuprofen', warning: 'w', approved: true, approved_by: '' }] };
  const p = pairOf(await checkInteractions(cat, store, ['Marevan', 'Nurofen'], cur), 'Marevan', 'Nurofen');
  assert.equal(p.status, 'pending');
  assert.deepEqual(p.quotes, []);
});

test('an approved curated pair with no leaflet line shows the warning only', async () => {
  const r = await checkInteractions(cat, store, ['Nurofen', 'lisinopril'], CUR_OK);
  const p = pairOf(r, 'Nurofen', 'Lisinopril');
  assert.equal(p.status, 'known_risk');
  assert.match(p.text, /Can harm the kidneys/);
  assert.match(p.text, /Talk to your pharmacist/);
});

test('shipped curated list is all unapproved until a pharmacist signs off', async () => {
  const { CURATED } = await import('../api/_lib/curatedPairs.js');
  assert.ok(CURATED.pairs.length > 100);
  assert.ok(CURATED.pairs.every((p) => p.approved === false));
});

test('buildPairs with no mentions at all', () => {
  const e = ['Marevan', 'Nurofen'].map((n) => resolveEntry(cat, n));
  assert.equal(buildPairs(cat, e, [], CUR_NONE)[0].status, 'not_found');
  assert.equal(buildPairs(cat, e, [])[0].status, 'pending'); // a curated pair waiting for the pharmacist
});

// ── change alerts ─────────────────────────────────────────────────────────
const FEED_ROWS = {
  leaflets: [
    { id: 1, medicine_id: 4, kind: 'leaflet_updated', product: 'marevan', source_url: U('marevan.pdf'), detected_on: '2026-12-20', created_at: '2026-12-20T03:00:00Z' },
    { id: 2, medicine_id: 5, kind: 'leaflet_withdrawn', product: 'amoxtab', source_url: U('amoxtab.pdf'), detected_on: '2026-12-20', created_at: '2026-12-20T03:00:01Z' },
    { id: 3, medicine_id: 999, kind: 'leaflet_updated', detected_on: '2026-12-20', created_at: '2026-12-20T03:00:02Z' },
  ],
  brands: [
    { id: 9, medicine_id: 1, old_brand: 'Panadol', new_brand: 'Pacimol', explainer: 'Key points: same medicine, new box.', notice_url: 'https://pharmac.govt.nz/x', reviewed_at: '2026-12-21T00:00:00Z' },
    { id: 10, medicine_id: 6, explainer: 'Unreviewed', notice_url: 'https://pharmac.govt.nz/y', reviewed_at: null },
  ],
};

test('feed: fixed wording, names for on-phone matching, unreviewed brand rows dropped', () => {
  const f = buildFeed(cat, FEED_ROWS, new Date('2026-12-22'));
  assert.deepEqual(f.changes.map((c) => c.id), ['b9', 'l2', 'l1']);
  const upd = f.changes.find((c) => c.id === 'l1');
  assert.ok(upd.names.includes('marevan') && upd.names.includes('warfarin sodium'));
  assert.match(upd.text, /usually doesn’t mean your medicine has changed/);
  const wd = f.changes.find((c) => c.id === 'l2');
  assert.match(wd.text, /Keep taking it as prescribed/);
});

test('phone-side matching: whole words, strengths ignored, never sends names', async () => {
  const { matchChanges, nameMatches, normalize } = await import('../src/changeMatch.js');
  for (const s of ['Panadol® 500mg', 'St John’s Wort', 'Naïve-name x']) assert.equal(normalize(s), serverNormalize(s));
  const feed = buildFeed(cat, FEED_ROWS).changes;
  const mine = matchChanges(feed, ['Marevan 3 mg', 'panadol']);
  assert.deepEqual(mine.map((c) => c.id).sort(), ['b9', 'l1']);
  assert.equal(mine.find((c) => c.id === 'l1').mine, 'Marevan 3 mg');
  assert.equal(nameMatches('Marevanish', ['marevan']), false);
});
