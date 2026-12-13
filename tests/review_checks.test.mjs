import { test } from 'node:test';
import assert from 'node:assert/strict';
import { numbersNotInSource, findLoose, findAll, pieces } from '../public/review/checks.js';

test('flags dose figures the leaflet does not contain', () => {
  const src = 'The usual dose is 7.5 mg once a week. Do not take more than 25 mg.';
  const miss = numbersNotInSource('Take 7,5 mg weekly. Maximum 30 mg. Take 1 or 2 tablets.', src);
  assert.deepEqual(miss.map((m) => m.text), ['30 mg']);
});

test('ranges are checked on both ends', () => {
  const miss = numbersNotInSource('Take 500-1000 mg every 4 to 6 hours.', 'Adults: 500 mg to 1000 mg every 4 hours.');
  assert.deepEqual(miss.map((m) => m.text), ['4 to 6 hours']);
});

test('finds a quote across line breaks and case', () => {
  const hay = 'Tell your doctor if you\n  are taking IBUPROFEN or other NSAIDs.';
  const at = findLoose(hay, 'tell your doctor if you are taking ibuprofen');
  assert.ok(at);
  assert.equal(hay.slice(at.start, at.end).toLowerCase().replace(/\s+/g, ' '), 'tell your doctor if you are taking ibuprofen');
  assert.equal(findLoose(hay, 'aspirin'), null);
});

test('pieces splits text around spans', () => {
  const p = pieces('abc def ghi', [...findAll('abc def ghi', 'def')]);
  assert.deepEqual(p, [{ text: 'abc ' }, { text: 'def', cls: 'hit' }, { text: ' ghi' }]);
});
