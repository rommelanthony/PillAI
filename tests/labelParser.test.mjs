// Prescription label parser: the "no best guesses" rule is what these test.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { buildNameIndex, parseLabel, parseFrequency, parseUnitsPerDose, daysOfSupply } from '../src/scan/labelParser.js';

const table = JSON.parse(readFileSync(new URL('../src/scan/medicine-names.json', import.meta.url)));
const index = buildNameIndex(table);
const today = new Date('2026-12-14T00:00:00Z');

test('typical NZ pharmacy label fills every field', () => {
  const label = `KIWI PHARMACY 09 555 1234
Mr J Citizen
METFORMIN 500mg TABLETS
Take ONE tablet TWICE daily
with food
Qty: 60  Rpts: 2
Dr A Smith  12/12/2026
KEEP OUT OF REACH OF CHILDREN`;
  const r = parseLabel(label, index, { today });
  assert.equal(r.medicine.state, 'found');
  assert.match(r.medicine.value.generic, /^Metformin/);
  assert.deepEqual([r.strength.state, r.strength.value], ['found', '500 mg']);
  assert.equal(r.directions.value, 'Take ONE tablet TWICE daily with food');
  assert.equal(r.unitsPerDose.value, 1);
  assert.equal(r.timesPerDay.value, 2);
  assert.equal(r.quantity.value, 60);
  assert.equal(r.repeats.value, 2);
  assert.equal(r.dispensedDate.value, '2026-12-12');
  assert.equal(daysOfSupply({ quantity: 60, unitsPerDose: 1, timesPerDay: 2 }), 30);
});

test('brand name on the label resolves to its medicine', () => {
  const r = parseLabel('Lasix 40mg\nTake one tablet each morning\n30 tablets', index, { today });
  assert.equal(r.medicine.state, 'found');
  assert.equal(r.medicine.value.name, 'Lasix');
  assert.equal(r.quantity.value, 30);
  assert.equal(r.timesPerDay.value, 1);
});

test('an alias shared by two medicines is offered, not picked', () => {
  const r = parseLabel('Metoprolol 47.5mg\nTake one tablet daily', index, { today });
  assert.equal(r.medicine.state, 'choose');
  assert.equal(r.medicine.value, null);
  assert.ok(r.medicine.options.length >= 2);
});

test('nothing readable leaves every field empty', () => {
  const r = parseLabel('blurry ### ~~', index, { today });
  for (const k of ['medicine', 'strength', 'directions', 'unitsPerDose', 'timesPerDay', 'quantity', 'repeats', 'dispensedDate']) {
    assert.equal(r[k].state, 'missing', k);
    assert.equal(r[k].value, null, k);
  }
});

test('an OCR slip only offers options', () => {
  const r = parseLabel('Atorvastatn 20mg\nTake one at night', index, { today });
  assert.equal(r.medicine.state, 'choose');
  assert.ok(r.medicine.options.some((o) => /Atorvastatin/.test(o.generic)));
});

test('two different strengths or quantities are offered, not picked', () => {
  const r = parseLabel('Paracetamol 500mg\nQty 100\nQty 20\nTake 1g four times a day\n250mg', index, { today });
  assert.equal(r.strength.state, 'choose');
  assert.equal(r.quantity.state, 'choose');
});

test('short names never auto-match on their own', () => {
  const r = parseLabel('Beta version\nYaz', index, { today });
  assert.equal(r.medicine.state, 'missing');
});

test('expiry and future dates are ignored', () => {
  const r = parseLabel('Exp 01/2028 12/01/2028\nDispensed 3 Dec 2026\nDue 20/12/2027', index, { today });
  assert.equal(r.dispensedDate.value, '2026-12-03');
});

test('"repeat 1 of 3" is left for the user', () => {
  const r = parseLabel('Repeat 1 of 3', index, { today });
  assert.equal(r.repeats.state, 'missing');
});

test('frequency wording', () => {
  assert.equal(parseFrequency('Take one tablet three times a day').value, 3);
  assert.equal(parseFrequency('1 tab bd').value, 2);
  assert.equal(parseFrequency('Take one in the morning and one at night').value, 2);
  assert.equal(parseFrequency('Take one every 8 hours').value, 3);
  assert.equal(parseFrequency('Take 1-2 tablets when required for pain').value, 'as needed');
  assert.equal(parseFrequency('Take ONE tablet ONCE a week').state, 'choose');
  assert.equal(parseFrequency('Swallow carefully').state, 'missing');
});

test('units per dose wording; ranges are asked', () => {
  assert.equal(parseUnitsPerDose('Take TWO tablets daily').value, 2);
  assert.equal(parseUnitsPerDose('Take half a tablet daily').value, 0.5);
  assert.equal(parseUnitsPerDose('Inhale 2 puffs twice daily').value, 2);
  assert.equal(parseUnitsPerDose('Take 1-2 tablets when required').state, 'missing');
  assert.equal(parseUnitsPerDose('Take one or two capsules').state, 'missing');
});

test('days of supply needs every number', () => {
  assert.equal(daysOfSupply({ quantity: 60, unitsPerDose: null, timesPerDay: 2 }), null);
  assert.equal(daysOfSupply({ quantity: 90, unitsPerDose: 1, timesPerDay: 3 }), 30);
});
