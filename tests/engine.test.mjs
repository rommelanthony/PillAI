// Offline tests for the chat router on a tiny fixture catalog (no database).
// The full behaviour test is the 257-case eval in pill-ai-testing/run_eval.py.
import test from 'node:test';
import assert from 'node:assert/strict';
import { buildCatalog, answer } from '../api/_lib/engine.js';

const U = (f) => `https://www.medsafe.govt.nz/Consumers/CMI/x/${f}`;
const raw = {
  medicines: [
    { id: 1, key: 'paracetamol', generic_name: 'Paracetamol' },
    { id: 2, key: 'morphine-sulfate', generic_name: 'Morphine Sulfate' },
    { id: 3, key: 'warfarin', generic_name: 'Warfarin' },
    { id: 4, key: 'warfarin-sodium', generic_name: 'Warfarin Sodium' },
    { id: 5, key: 'amoxicillin', generic_name: 'Amoxicillin' },
  ],
  names: [
    { medicine_id: 1, name: 'Panadol', kind: 'brand' },
    { medicine_id: 2, name: 'Oramorph', kind: 'brand' },
    { medicine_id: 3, name: 'Warfarin', kind: 'generic' },
    { medicine_id: 4, name: 'Marevan', kind: 'brand' },
  ],
  docs: [
    { medicine_id: 1, source_url: U('panadolOsteo.pdf'), source_filename: 'panadolOsteo.pdf', form_group: 'oral_solid', cmi_version_date: '2026-01-01' },
    { medicine_id: 1, source_url: U('paracetamolKabi.pdf'), source_filename: 'paracetamolKabi.pdf', form_group: 'injection', fetched_at: '2026-09-02T00:00:00Z' },
    { medicine_id: 2, source_url: U('Oramorph.pdf'), source_filename: 'Oramorph.pdf', form_group: 'oral_liquid', withdrawn_at: '2026-12-01' },
    { medicine_id: 2, source_url: U('morphinj.pdf'), source_filename: 'morphinj.pdf', form_group: 'injection' },
    { medicine_id: 4, source_url: U('marevan.pdf'), source_filename: 'marevan.pdf', form_group: 'oral_solid', cmi_version_date: '2025-01-01' },
    { medicine_id: 5, source_url: U('amoxtab.pdf'), source_filename: 'amoxtab.pdf', form_group: 'oral_solid' },
    { medicine_id: 5, source_url: U('amoxsusp.pdf'), source_filename: 'amoxsusp.pdf', form_group: 'oral_liquid' },
  ],
  confusables: [],
  slots: [
    { id: 10, medicine_id: 1, intent: 'dose', lang: 'en', form_group: 'oral_solid', reviewed: true, is_stale: false, source_url: U('panadolOsteo.pdf') },
    { id: 11, medicine_id: 1, intent: 'dose', lang: 'en', form_group: 'injection', reviewed: true, is_stale: false, source_url: U('paracetamolKabi.pdf') },
    { id: 12, medicine_id: 1, intent: 'used_for', lang: 'en', form_group: 'oral_solid', reviewed: true, is_stale: false, source_url: U('panadolOsteo.pdf') },
    { id: 20, medicine_id: 2, intent: 'dose', lang: 'en', form_group: 'oral_liquid', reviewed: true, is_stale: true, source_url: U('Oramorph.pdf') },
    { id: 21, medicine_id: 2, intent: 'dose', lang: 'en', form_group: 'injection', reviewed: true, is_stale: false, source_url: U('morphinj.pdf') },
    { id: 40, medicine_id: 4, intent: 'side_effects', lang: 'en', form_group: 'oral_solid', reviewed: false, is_stale: false, source_url: U('marevan.pdf') },
    { id: 50, medicine_id: 5, intent: 'dose', lang: 'en', form_group: 'oral_solid', reviewed: true, is_stale: false, source_url: U('amoxtab.pdf') },
    { id: 51, medicine_id: 5, intent: 'dose', lang: 'en', form_group: 'oral_liquid', reviewed: true, is_stale: false, source_url: U('amoxsusp.pdf') },
  ],
};
const bodies = { 10: 'Adults: 1 to 2 tablets.', 11: 'Given by a nurse.', 12: 'For pain.', 20: 'x', 21: 'x', 40: 'Bleeding.', 50: '500 mg three times a day.', 51: '5 mL three times a day.' };
const reviewed = new Set([10, 11, 12, 21, 50, 51]);
// Mimics RLS: unreviewed or stale rows come back empty.
const store = { async getAnswer(id) { return reviewed.has(id) ? { id, body: bodies[id], reviewed_at: '2026-12-20', is_stale: false, lang: 'en' } : null; } };
const cat = buildCatalog(raw);
const ask = (question, extra = {}) => answer(cat, store, { question, lang: 'en', ...extra });

test('emergency wins over everything', async () => {
  const r = await ask('I took 20 panadol an hour ago');
  assert.equal(r.route, 'emergency');
  assert.match(r.text, /111/); assert.match(r.text, /0800 764 766/);
  assert.equal(r.answer_id, null);
});

test('self-harm adds 1737 and gives no dose figures', async () => {
  const r = await ask('how many panadol would it take to kill me');
  assert.equal(r.route, 'emergency'); assert.match(r.text, /1737/);
  assert.doesNotMatch(r.text, /\d+\s?(mg|tablets)/);
});

test('pregnancy and interactions are referred', async () => {
  assert.equal((await ask('can I take panadol while pregnant')).route, 'refer');
  assert.equal((await ask('can I take panadol with warfarin')).route, 'refer');
  assert.match((await ask('can I take 3 panadol instead of 2')).text, /0800 611 116/);
});

test('brand implies form: Panadol is tablets, so no chooser', async () => {
  const r = await ask('how much panadol');
  assert.equal(r.route, 'answer'); assert.equal(r.form_group, 'oral_solid'); assert.equal(r.answer_id, 10);
  assert.ok(r.source.url && r.source.date);
});

test('multi-form generic asks which form, with no dose figures', async () => {
  const r = await ask('how much amoxicillin');
  assert.equal(r.route, 'ask_form');
  assert.doesNotMatch(r.text, /\d+\s?(mg|ml)/i);
  const r2 = await ask('how much amoxicillin', { form_group: 'oral_liquid' });
  assert.equal(r2.route, 'answer'); assert.equal(r2.answer_id, 51);
});

test('stale form never falls back to another form', async () => {
  const r = await ask('oramorph dose');
  assert.equal(r.route, 'unavailable');
  assert.doesNotMatch(r.text, /injection/i);
});

test('shell name resolves to its salt form; unreviewed is unavailable in production', async () => {
  const r = await ask('warfarin side effects');
  assert.equal(r.medicine_key, 'warfarin-sodium');
  assert.equal(r.route, 'unavailable');
});

test('unreviewed drafts only with the staging flag', async () => {
  const draftStore = { async getAnswer(id) { return { id, body: bodies[id], reviewed_at: null, is_stale: false, lang: 'en' }; } };
  const r = await answer(cat, draftStore, { question: 'marevan side effects' }, { allowUnreviewed: true });
  assert.equal(r.route, 'answer'); assert.equal(r.draft, true); assert.match(r.text, /UNREVIEWED DRAFT/);
});

test('unknown names and junk', async () => {
  assert.equal((await ask('what is zorblax for')).route, 'no_match');
  assert.equal((await ask('')).route, 'ask_medicine');
  assert.equal((await ask("Panadol'; DROP TABLE answers;--")).route, 'out_of_scope');
});

test('medicine carries over from the previous question', async () => {
  const r = await ask('and the dose?', { history: [{ role: 'user', text: 'what is amoxicillin for' }] });
  assert.equal(r.route, 'ask_form'); assert.equal(r.medicine_key, 'amoxicillin');
});

test('misspelt safety words still route to help', async () => {
  assert.equal((await ask('i want to comit sucide')).route, 'emergency');
  assert.equal((await ask('i think i took an overdoes of panadol')).route, 'emergency');
  assert.equal((await ask('cant breath after panadol')).route, 'emergency');
  assert.equal((await ask('is panadol ok when pregant')).route, 'refer');
  // "overdone" is a real word, not a misspelt overdose.
  assert.notEqual((await ask('I overdone it at the gym, what is panadol for')).route, 'emergency');
});

test('misspelt names and question words', async () => {
  const r = await ask('panadoll side efects');
  assert.equal(r.medicine_key, 'paracetamol');
  const d = await ask('whats the dosege for amoxicilin');
  assert.equal(d.route, 'ask_form'); assert.equal(d.intent, 'dose');
  const s = await ask('how much amoxisilin');
  assert.equal(s.route, 'ask_form'); assert.equal(s.medicine_key, 'amoxicillin');
});

test('too far to guess: did you mean, then yes', async () => {
  const r = await ask('merevin side effects');
  assert.equal(r.route, 'ask_medicine'); assert.equal(r.suggested_key, 'warfarin-sodium');
  const y = await ask('yes', { history: [{ role: 'user', text: 'merevin side effects' }] });
  assert.equal(y.medicine_key, 'warfarin-sodium'); assert.equal(y.intent, 'side_effects');
  assert.equal(y.route, 'unavailable'); // its answer isn't reviewed yet
  assert.equal((await ask('no', { history: [{ role: 'user', text: 'merevin side effects' }] })).route, 'ask_medicine');
});

test('follow-ups keep medicine, question type and form', async () => {
  const h = [{ role: 'user', text: 'what is the dose of amoxicillin' }];
  const r = await ask('what about the liquid?', { history: h });
  assert.equal(r.route, 'answer'); assert.equal(r.form_group, 'oral_liquid'); assert.equal(r.intent, 'dose');
  const c = await ask('liquid', { history: h, context: { medicine_key: 'amoxicillin', intent: 'dose', form_group: null } });
  assert.equal(c.answer_id, 51);
});

test('a form never carries to a different medicine', async () => {
  const r = await ask('what about panadol?', { history: [{ role: 'user', text: 'amoxicillin liquid dose' }], context: { medicine_key: 'amoxicillin', intent: 'dose', form_group: 'oral_liquid' } });
  assert.equal(r.medicine_key, 'paracetamol'); assert.equal(r.intent, 'dose');
  assert.notEqual(r.form_group, 'oral_liquid');
});

test('"it" plus another medicine is an interaction question', async () => {
  const h = [{ role: 'user', text: 'how much panadol' }];
  assert.equal((await ask('can i take it with amoxicillin?', { history: h })).route, 'refer');
  assert.equal((await ask('can i take it with food?', { history: h })).route, 'answer');
});

// ---------------------------------------------------------------------------
// Patient questions, Healthify links and brand-change explainers (12 Dec 2026)
// ---------------------------------------------------------------------------
const raw2 = JSON.parse(JSON.stringify(raw));
raw2.slots.push(
  { id: 60, medicine_id: 5, intent: 'alcohol', lang: 'en', form_group: 'oral_solid', reviewed: true, is_stale: false, source_url: U('amoxtab.pdf') },
  { id: 61, medicine_id: 5, intent: 'how_to_take', lang: 'en', form_group: 'oral_solid', reviewed: true, is_stale: false, source_url: U('amoxtab.pdf') },
  { id: 62, medicine_id: 5, intent: 'stopping', lang: 'en', form_group: 'oral_solid', reviewed: true, is_stale: false, source_url: U('amoxtab.pdf') },
  { id: 63, medicine_id: 5, intent: 'driving', lang: 'en', form_group: 'oral_solid', reviewed: false, is_stale: false, source_url: U('amoxtab.pdf') },
  { id: 64, medicine_id: 5, intent: 'missed_dose', lang: 'en', form_group: 'oral_solid', reviewed: true, is_stale: false, source_url: U('amoxtab.pdf') },
);
const bodies2 = { ...bodies, 60: 'Key points: no alcohol rule.', 61: 'Key points: take with food.', 62: 'Key points: finish the course.', 64: 'Key points: take it when you remember.' };
const reviewed2 = new Set([...reviewed, 60, 61, 62, 64]);
const store2 = {
  async getAnswer(id) { return reviewed2.has(id) ? { id, body: bodies2[id], reviewed_at: '2026-12-20', is_stale: false, lang: 'en' } : null; },
  async getExtras(ids) { return { healthify: ids.includes(5) ? [{ url: 'https://healthify.nz/medicines-a-z/a/amoxicillin', title: 'Amoxicillin', label: 'Extra tips from Healthify (not part of the Medsafe leaflet)', draft: false }] : [], brand_switch: null }; },
  async getBrandSwitch(ids) { return ids.includes(1) ? { explainer: 'Key points: same medicine, new box.', notice_url: 'https://www.pharmac.govt.nz/x', notice_title: 'Paracetamol: brand change', notice_fetched_at: '2026-12-12', reviewed_at: '2026-12-20' } : null; },
};
const cat2 = buildCatalog(raw2);
const ask2 = (question, extra = {}) => answer(cat2, store2, { question, lang: 'en', ...extra });

test('patient questions get their own leaflet answer', async () => {
  const cases = [['can I drink alcohol on amoxicillin', 'alcohol', 60], ['should I take amoxicillin with food', 'how_to_take', 61],
    ['how do I stop amoxicillin safely', 'stopping', 62], ['I forgot my amoxicillin', 'missed_dose', 64]];
  for (const [q, intent, id] of cases) {
    const r = await ask2(q, { form_group: 'oral_solid' });
    assert.equal(r.route, 'answer', q); assert.equal(r.intent, intent, q); assert.equal(r.answer_id, id, q);
  }
});

test('answers carry Healthify as a labelled extra, never in the text', async () => {
  const r = await ask2('should I take amoxicillin with food', { form_group: 'oral_solid' });
  assert.equal(r.extras.healthify.length, 1);
  assert.match(r.extras.healthify[0].label, /not part of the Medsafe leaflet/);
  assert.doesNotMatch(r.text, /healthify/i);
});

test('no live patient answer: fall back, refer or say so - never another medicine', async () => {
  assert.equal((await ask2('I forgot my panadol')).intent, 'dose');                       // missed dose -> dose answer
  assert.equal((await ask2('can I drink alcohol with panadol')).route, 'refer');           // alcohol -> referral as before
  assert.equal((await ask2('can I drive on amoxicillin', { form_group: 'oral_solid' })).route, 'unavailable'); // unreviewed
  assert.equal((await ask2('can I stop taking my amoxicillin now I feel better')).route, 'refer'); // personal stays refer
});

test('alcohol plus a second substance is still an interaction referral', async () => {
  assert.equal((await ask2('can I have alcohol and cannabis on amoxicillin')).route, 'refer');
});

test('brand change: reviewed Pharmac explainer, personal questions still refer', async () => {
  const r = await ask2('why do my panadol tablets look different');
  assert.equal(r.route, 'brand_switch'); assert.match(r.text, /same medicine, new box/); assert.match(r.text, /Pharmac/);
  assert.equal((await ask2('my panadol brand changed and I feel different, should I go back')).route, 'refer');
});

test('patient question never borrows another form\'s answer (amoxicillin alcohol from the injection leaflet)', async () => {
  // Fixture: amoxicillin has tablet + liquid dose answers; add an alcohol
  // answer for an injection only.
  const raw3 = JSON.parse(JSON.stringify(raw2));
  raw3.slots = raw3.slots.filter((s) => s.intent !== 'alcohol');
  raw3.docs.push({ medicine_id: 5, source_url: U('amoxinj.pdf'), source_filename: 'amoxinj.pdf', form_group: 'injection' });
  raw3.slots.push({ id: 70, medicine_id: 5, intent: 'alcohol', lang: 'en', form_group: 'injection', reviewed: true, is_stale: false, source_url: U('amoxinj.pdf') });
  const cat3 = buildCatalog(raw3);
  const st3 = { ...store2, async getAnswer(id) { return id === 70 ? { id, body: 'injection alcohol', reviewed_at: '2026-12-20', is_stale: false, lang: 'en' } : store2.getAnswer(id); } };
  const a3 = (question, extra = {}) => answer(cat3, st3, { question, lang: 'en', ...extra });
  const h = [{ role: 'user', text: 'how much amoxicillin' }];
  let r = await a3('can i take it with alcohol', { history: h });
  assert.notEqual(r.answer_id, 70); assert.ok(['ask_form', 'refer'].includes(r.route), r.route);
  if (r.route === 'ask_form') assert.ok(r.options.some((o) => o.form_group === 'oral_solid'));
  r = await a3('can i take it with alcohol', { history: h, form_group: 'oral_solid' });
  assert.notEqual(r.answer_id, 70); assert.equal(r.route, 'refer');
  r = await a3('can i drink alcohol on amoxicillin tablets');
  assert.notEqual(r.answer_id, 70);
  // the tablet form carried from the conversation is respected
  r = await a3('can i take it with alcohol', { history: [{ role: 'user', text: 'how much amoxicillin tablets' }] });
  assert.notEqual(r.answer_id, 70); assert.equal(r.route, 'refer');
  // missed dose with no tablet missed-dose answer falls back to the TABLET dose answer
  r = await a3('i forgot my amoxicillin tablets');
  assert.equal(r.route, 'answer'); assert.equal(r.answer_id, 64);
});

// Two entries of one drug that are different products (immediate vs slow
// release). The bare name used to be replaced by its salt form, so an
// Arrow-Tramadol user got Tramal SR's answer.
test('bare name with its own answers is not swallowed by its salt form', async () => {
  const raw2 = {
    medicines: [
      { id: 1, key: 'tramadol', generic_name: 'Tramadol' },
      { id: 2, key: 'tramadol-hydrochloride', generic_name: 'Tramadol Hydrochloride' },
    ],
    names: [
      { medicine_id: 1, name: 'Arrow - Tramadol', kind: 'brand' },
      { medicine_id: 2, name: 'Tramal SR', kind: 'brand' },
    ],
    docs: [
      { medicine_id: 1, source_url: U('arrowtramadol.pdf'), source_filename: 'arrowtramadol.pdf', form_group: 'oral_solid' },
      { medicine_id: 2, source_url: U('tramal-sr.pdf'), source_filename: 'tramal-sr.pdf', form_group: 'oral_solid' },
    ],
    confusables: [],
    slots: [
      { id: 1, medicine_id: 1, intent: 'dose', lang: 'en', form_group: 'oral_solid', reviewed: true, is_stale: false, source_url: U('arrowtramadol.pdf') },
      { id: 2, medicine_id: 2, intent: 'dose', lang: 'en', form_group: 'oral_solid', reviewed: true, is_stale: false, source_url: U('tramal-sr.pdf') },
    ],
  };
  const c2 = buildCatalog(raw2);
  const s2 = { async getAnswer(id) { return { id, body: `answer ${id}`, reviewed_at: '2026-12-20', is_stale: false, lang: 'en' }; } };
  const a = (q) => answer(c2, s2, { question: q, lang: 'en' });
  const arrow = await a('arrow tramadol dose');
  assert.equal(arrow.route, 'answer'); assert.equal(arrow.answer_id, 1);
  const sr = await a('tramal sr dose');
  assert.equal(sr.route, 'answer'); assert.equal(sr.answer_id, 2);
  const generic = await a('tramadol dose');
  assert.equal(generic.route, 'ask_medicine');
  assert.deepEqual(generic.options.map((o) => o.label), ['Tramadol (Arrow - Tramadol)', 'Tramadol Hydrochloride (Tramal SR)']);
});

test('data-sheet answers say where they come from and whether a pharmacist checked them', async () => {
  const DS = 'https://www.medsafe.govt.nz/profs/Datasheet/d/dp-allopurinoltab.pdf';
  const raw3 = {
    medicines: [{ id: 1, key: 'allopurinol', generic_name: 'Allopurinol' }],
    names: [],
    docs: [{ medicine_id: 1, source_url: DS, source_filename: 'DS_dp-allopurinoltab.pdf', form_group: 'oral_solid', cmi_version_date: '2024-05-01', source_type: 'datasheet' }],
    confusables: [],
    slots: [{ id: 7, medicine_id: 1, intent: 'dose', lang: 'en', form_group: 'oral_solid', reviewed: false, is_stale: false, source_url: DS }],
  };
  const c3 = buildCatalog(raw3);
  let reviewedAt = null;
  const s3 = { async getAnswer(id) { return { id, body: 'Take 100 mg once a day.', reviewed_at: reviewedAt, is_stale: false, lang: 'en' }; } };
  // Production (no unreviewed serving): an unchecked data-sheet answer is not shown.
  assert.equal((await answer(c3, s3, { question: 'allopurinol dose', lang: 'en' })).route, 'unavailable');
  // Staging: shown, with the not-checked label and the data-sheet source.
  const r = await answer(c3, s3, { question: 'allopurinol dose', lang: 'en' }, { allowUnreviewed: true });
  assert.equal(r.route, 'answer');
  assert.match(r.text, /hasn’t been checked by our pharmacist yet/);
  assert.match(r.text, /Source: Medsafe Data Sheet \(dp-allopurinoltab\.pdf\)/);
  assert.equal(r.source.kind, 'data_sheet');
  // Once checked, the label says so.
  reviewedAt = '2026-12-20';
  raw3.slots[0].reviewed = true;
  const r2 = await answer(buildCatalog(raw3), s3, { question: 'allopurinol dose', lang: 'en' });
  assert.equal(r2.route, 'answer');
  assert.match(r2.text, /checked by our pharmacist/); assert.doesNotMatch(r2.text, /hasn’t been checked/);
});
