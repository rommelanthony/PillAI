import { test } from 'node:test';
import assert from 'node:assert/strict';
import { sessionOf, appVersionOf, within, REASONS } from '../api/_lib/beta.js';

test('session id: only random-looking ids are kept', () => {
  assert.equal(sessionOf({ session: 'a1b2c3d4e5f60718293a4b5c' }), 'a1b2c3d4e5f60718293a4b5c');
  assert.equal(sessionOf({ session: 'jane@example.com' }), null);
  assert.equal(sessionOf({ session: 'short' }), null);
  assert.equal(sessionOf({}), null);
});

test('app version is sanitised', () => {
  assert.equal(appVersionOf({ app_version: '3a2aa2e' }), '3a2aa2e');
  assert.equal(appVersionOf({ app_version: '<script>' }), null);
  assert.equal(appVersionOf({}), null);
});

test('within() never waits past its limit and swallows errors', async () => {
  const t0 = Date.now();
  assert.equal(await within(new Promise(() => {}), 50), null);
  assert.ok(Date.now() - t0 < 500);
  assert.equal(await within(Promise.reject(new Error('x')), 50), null);
  assert.equal(await within(Promise.resolve(7), 50), 7);
});

test('report reasons match the database check', () => {
  assert.deepEqual(REASONS, ['wrong_medicine', 'wrong_form', 'out_of_date', 'confusing', 'unsafe', 'missing_info', 'other']);
});
