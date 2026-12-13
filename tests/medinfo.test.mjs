// Leaflet cards on My medicines: the shared /api/cards feed (server) and the
// on-phone matching and helpers (src/health/medInfoMatch.js).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildCatalog } from '../api/_lib/engine.js';
import { buildCards } from '../api/_lib/cards.js';
import { normalize as serverNormalize } from '../api/_lib/text.js';
import { normalize, matchMedicine, keyPoint, fullText, sourceLine, doseTiming } from '../src/health/medInfoMatch.js';

const raw = {
  medicines: [
    { id: 1, key: 'metformin-hydrochloride', generic_name: 'Metformin hydrochloride' },
    { id: 2, key: 'colchicine', generic_name: 'Colchicine' },
    { id: 3, key: 'metoprolol-succinate', generic_name: 'Metoprolol succinate' },
    { id: 4, key: 'metoprolol-tartrate', generic_name: 'Metoprolol tartrate' },
    { id: 5, key: 'amoxicillin', generic_name: 'Amoxicillin' },
  ],
  names: [
    { medicine_id: 1, name: 'Metformin Viatris', kind: 'brand' },
    { medicine_id: 1, name: 'metformin', kind: 'generic' },
    { medicine_id: 2, name: 'Colgout', kind: 'brand' },
    { medicine_id: 3, name: 'metoprolol', kind: 'generic' },
    { medicine_id: 4, name: 'metoprolol', kind: 'generic' },
    { medicine_id: 4, name: 'Lopresor', kind: 'brand' },
  ],
  docs: [{ id: 10, medicine_id: 1, source_url: 'https://medsafe/met.pdf', source_filename: 'metforminviatristab.pdf', form_group: 'oral_solid', cmi_version_date: '2024-05-01', source_type: 'cmi' }],
  confusables: [],
  slots: [
    { id: 100, medicine_id: 1, intent: 'missed_dose', lang: 'en', form_group: 'oral_solid', reviewed: true, is_stale: false, source_url: 'https://medsafe/met.pdf' },
    { id: 101, medicine_id: 1, intent: 'used_for', lang: 'en', form_group: 'oral_solid', reviewed: false, is_stale: false },
    { id: 102, medicine_id: 1, intent: 'first_week', lang: 'en', form_group: 'oral_solid', reviewed: false, is_stale: true },
    { id: 103, medicine_id: 1, intent: 'side_effects', lang: 'en', form_group: 'oral_solid', reviewed: true, is_stale: false },
    { id: 200, medicine_id: 5, intent: 'missed_dose', lang: 'en', form_group: 'oral_solid', reviewed: true, is_stale: false },
    { id: 201, medicine_id: 5, intent: 'missed_dose', lang: 'en', form_group: 'oral_liquid', reviewed: true, is_stale: false },
  ],
};
const cat = buildCatalog(raw);
const MISSED = 'Key points: If it is almost time for your next dose, skip the missed dose.\n\n- Take your next dose at the usual time.';
const answers = [
  { id: 100, medicine_id: 1, intent: 'missed_dose', lang: 'en', form_group: 'oral_solid', body: MISSED, reviewed_at: '2026-12-13', is_stale: false, source_url: 'https://medsafe/met.pdf' },
  { id: 101, medicine_id: 1, intent: 'used_for', lang: 'en', form_group: 'oral_solid', body: 'Key points: draft text', reviewed_at: null, is_stale: false },
  { id: 103, medicine_id: 1, intent: 'side_effects', lang: 'en', form_group: 'oral_solid', body: 'not a card intent', reviewed_at: '2026-12-13', is_stale: false },
  { id: 201, medicine_id: 5, intent: 'missed_dose', lang: 'en', form_group: 'oral_liquid', body: 'Key points: liquid', reviewed_at: '2026-12-13', is_stale: false },
  { id: 200, medicine_id: 5, intent: 'missed_dose', lang: 'en', form_group: 'oral_solid', body: 'Key points: tablets', reviewed_at: '2026-12-13', is_stale: false },
];
const brands = [
  { id: 2, medicine_id: 2, old_brand: 'Colgout', new_brand: 'Colchicine Indoco', explainer: 'Key points: Same medicine, new pack.', reviewed_at: '2026-12-13', notice_url: 'https://pharmac/x', notice_title: 'Colchicine brand change' },
  { id: 1, medicine_id: 2, old_brand: 'Old', new_brand: 'Older', explainer: 'older notice', reviewed_at: '2026-01-01' },
  { id: 3, medicine_id: 1, old_brand: 'A', new_brand: 'B', explainer: 'unreviewed', reviewed_at: null },
];

const byId = (feed, id) => feed.meds.find((m) => m.id === id);

test('production feed: reviewed, non-stale card intents only, unreviewed marked pending', () => {
  const feed = buildCards(cat, { answers, brands });
  const met = byId(feed, 1);
  assert.equal(met.facts.missed_dose.length, 1);
  assert.equal(met.facts.missed_dose[0].text, MISSED);
  assert.equal(met.facts.missed_dose[0].draft, false);
  assert.equal(met.facts.missed_dose[0].source.filename, 'metforminviatristab.pdf');
  assert.equal(met.facts.used_for, undefined, 'unreviewed body is never in the production feed');
  assert.equal(met.pending.used_for, 'unreviewed');
  assert.equal(met.pending.first_week, 'stale');
  assert.equal(met.facts.side_effects, undefined, 'only card intents');
  assert.equal(met.brand, null, 'unreviewed brand explainer is not served');
  assert.ok(met.names.includes('metformin viatris') && met.names.includes('metformin'));
});

test('staging feed (allowUnreviewed) marks drafts', () => {
  const feed = buildCards(cat, { answers, brands }, { allowUnreviewed: true });
  const met = byId(feed, 1);
  assert.equal(met.facts.used_for[0].draft, true);
  assert.equal(met.brand.draft, true);
});

test('brand: newest reviewed explainer per medicine, with its Pharmac source', () => {
  const b = byId(buildCards(cat, { answers, brands }), 2).brand;
  assert.equal(b.new_brand, 'Colchicine Indoco');
  assert.equal(b.source.publisher, 'Pharmac');
  assert.match(sourceLine(b.source), /^Source: Pharmac, "Colchicine brand change"/);
});

test('forms are ordered tablets first and labelled', () => {
  const list = byId(buildCards(cat, { answers, brands }), 5).facts.missed_dose;
  assert.deepEqual(list.map((x) => x.form), ['oral_solid', 'oral_liquid']);
  assert.equal(list[0].form_label, 'Tablets or capsules');
});

test('phone normalize() equals the server one', () => {
  for (const s of ['Panadol® 500mg', 'Metformin  Viatris™', 'Mum’s Lopresor', 'Ácido fólico', 'Co-trimoxazole']) {
    assert.equal(normalize(s), serverNormalize(s), s);
  }
});

test('matching a saved name: brand, generic with strength, unknown, ambiguous', () => {
  const { meds } = buildCards(cat, { answers, brands }, { allowUnreviewed: true });
  assert.equal(matchMedicine('Metformin Viatris 500 mg', meds).med.id, 1);
  assert.equal(matchMedicine('metformin', meds).med.id, 1);
  assert.equal(matchMedicine('Colgout', meds).med.id, 2);
  assert.equal(matchMedicine('Lopresor 50mg', meds).med.id, 4, 'a brand picks one medicine');
  assert.equal(matchMedicine('Lipitor', meds).status, 'none');
  const amb = matchMedicine('metoprolol', meds);
  assert.equal(amb.status, 'ambiguous', 'never guess between two medicines');
  assert.equal(amb.medicines.length, 2);
  assert.equal(matchMedicine('met', meds).status, 'none', 'no partial words');
});

test('key point is the leaflet text’s own first paragraph, unchanged', () => {
  assert.equal(keyPoint(MISSED), 'If it is almost time for your next dose, skip the missed dose.');
  assert.ok(fullText(MISSED).startsWith('If it is almost'));
  assert.ok(fullText(MISSED).includes('- Take your next dose'));
});

test('medsafe source line', () => {
  assert.equal(sourceLine({ kind: 'cmi', filename: 'x.pdf', date: '2024-05-01', date_kind: 'leaflet' }),
    'Source: Medsafe Consumer Medicine Information (x.pdf), dated 2024-05-01.');
  assert.match(sourceLine({ kind: 'data_sheet', date: '2025-01-01', date_kind: 'retrieved' }), /Data Sheet, retrieved 2025-01-01\. There is no consumer leaflet/);
});

test('dose timing: last logged and next planned', () => {
  const now = new Date(2026, 11, 14, 13, 0);
  const med = { id: 'm1', times: ['20:00', '08:00'] };
  const doses = [
    { medId: 'm1', at: new Date(2026, 11, 14, 8, 5).toISOString() },
    { medId: 'm1', at: new Date(2026, 11, 13, 20, 1).toISOString() },
    { medId: 'other', at: new Date(2026, 11, 14, 12, 0).toISOString() },
  ];
  const t = doseTiming(med, doses, now);
  assert.equal(t.last.getHours(), 8);
  assert.equal(t.next.getHours(), 20);
  const late = doseTiming(med, doses, new Date(2026, 11, 14, 21, 0));
  assert.equal(late.next.getDate(), 15);
  assert.equal(late.next.getHours(), 8);
  assert.deepEqual(doseTiming({ id: 'x', times: [] }, [], now), { last: null, next: null });
});
