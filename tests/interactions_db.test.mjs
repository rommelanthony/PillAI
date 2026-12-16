// The interaction / change-alert migration in an in-memory Postgres, read as
// the anon role the app uses: unreviewed quotes must never come back.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { PGlite } from '@electric-sql/pglite';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';

const db = new PGlite();
await db.exec(`create role anon; create role authenticated;
  create table public.medicines (id bigint primary key, key text, generic_name text, is_active boolean default true);
  create table public.cmi_documents (id bigint primary key, medicine_id bigint, source_url text);
  insert into medicines values (1,'warfarin-sodium','Warfarin Sodium',true),(2,'ibuprofen','Ibuprofen',true),(3,'amoxicillin','Amoxicillin',true),(4,'aspirin','Aspirin',true);
  insert into cmi_documents values (10,1,'u/marevan.pdf');`);
await db.exec(fs.readFileSync(fileURLToPath(new URL('../supabase/migrations/20261214000000_interactions_and_change_alerts.sql', import.meta.url)), 'utf8'));
await db.exec(`grant usage on schema public to anon;
  insert into interaction_mentions (id, leaflet_medicine_id, other_medicine_id, document_id, source_url, quote, quote_hash,
      matched_term, match_kind, source_hash, generated_by, reviewed_at, review_decision, is_stale) values
    (1, 1, 2, 10, 'u/marevan.pdf', 'approved quote', 'q1', 'ibuprofen', 'name', 'h', 't', now(), 'APPROVE', false),
    (2, 1, 3, 10, 'u/marevan.pdf', 'unreviewed quote', 'q2', 'amoxicillin', 'name', 'h', 't', null, null, false),
    (3, 1, 4, 10, 'u/marevan.pdf', 'rejected quote', 'q3', 'aspirin', 'name', 'h', 't', null, 'REJECT', false),
    (4, 1, 2, 10, 'u/marevan.pdf', 'stale approved quote', 'q4', 'ibuprofen', 'name', 'h0', 't', now(), 'APPROVE', true);
  insert into medicine_changes (medicine_id, kind, document_id, detected_on, published) values
    (1, 'leaflet_updated', 10, '2026-12-20', true), (1, 'leaflet_withdrawn', 10, '2026-12-20', false);`);

const anon = async (sql) => { await db.exec('set role anon'); try { return (await db.query(sql)).rows; } finally { await db.exec('reset role'); } };
const err = async (p) => { try { await p; return null; } catch (e) { return e.message; } };

test('anon cannot read interaction_mentions directly', async () => {
  assert.notEqual(await err(anon('select * from interaction_mentions')), null);
});

test('interactions_for: approved text only, unchecked rows carry no text, rejected rows gone', async () => {
  const rows = await anon('select * from interactions_for(array[1,2,3,4]::bigint[]) order by other_medicine_id, checked desc');
  const texts = rows.map((r) => r.quote).filter(Boolean);
  assert.deepEqual(texts, ['approved quote']);
  assert.ok(rows.some((r) => Number(r.other_medicine_id) === 3 && r.checked === false && r.quote === null && r.source_url === null));
  assert.ok(rows.some((r) => Number(r.other_medicine_id) === 2 && r.checked === false && r.quote === null), 'stale approved row is unchecked');
  assert.ok(!rows.some((r) => Number(r.other_medicine_id) === 4), 'rejected row not returned');
});

test('only pairs inside the given medicines', async () => {
  const rows = await anon('select * from interactions_for(array[1,3]::bigint[])');
  assert.deepEqual(rows.map((r) => Number(r.other_medicine_id)), [3]);
});

test('editing an approved quote clears its approval', async () => {
  await db.exec(`update interaction_mentions set quote = 'edited' where id = 1`);
  const r = (await db.query('select reviewed_at, review_decision from interaction_mentions where id = 1')).rows[0];
  assert.equal(r.reviewed_at, null); assert.equal(r.review_decision, null);
});

test('change feed: anon sees published rows only and cannot write', async () => {
  const rows = await anon('select kind from medicine_changes');
  assert.deepEqual(rows.map((r) => r.kind), ['leaflet_updated']);
  assert.notEqual(await err(anon(`insert into medicine_changes (medicine_id, kind, detected_on) values (1,'leaflet_updated','2026-12-21')`)), null);
});
