// The pharmacist review migration in an in-memory Postgres. Checks the gate:
// only an active reviewer can read or decide, reviewed_by comes from the
// signed-in email, stale or raw rows can't be published, and every decision
// is logged.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { makeReviewDb } from './fixtures/review_fixture.mjs';

const db = await makeReviewDb();

async function as(role, email, sql, params = []) {
  await db.exec(`set role ${role}`);
  await db.query(`select set_config('request.jwt.claims', $1, false)`, [email ? JSON.stringify({ email }) : '']);
  try { return (await db.query(sql, params)).rows; } finally { await db.exec('reset role'); }
}
const err = async (p) => { try { await p; return null; } catch (e) { return e.message; } };
const rpc = (sql, params, email = 'pharm@example.nz') => as('authenticated', email, sql, params).then((r) => Object.values(r[0])[0]);

test('anon, strangers and inactive reviewers are refused', async () => {
  assert.match(await err(as('anon', null, `select review_stats()`)), /permission denied/);
  assert.match(await err(as('authenticated', 'someone@else.nz', `select review_stats()`)), /Not a reviewer/);
  assert.match(await err(as('authenticated', 'old@example.nz', `select review_queue('answer')`)), /Not a reviewer/);
  assert.match(await err(as('authenticated', 'pharm@example.nz', `select * from review.reviewers`)), /permission denied/);
});

test('queue puts flagged tier-1 items first and hides raw rows', async () => {
  const q = await rpc(`select review_queue('answer')`);
  assert.equal(q[0].id, 1341);
  assert.match(q[0].reason, /once a week/);
  assert.ok(!q.some((r) => r.id === 6), 'raw-section row never listed');
  assert.ok(!q.some((r) => r.id === 5), 'stale row not in to-do');
  const ds = await rpc(`select review_queue('datasheet')`);
  assert.deepEqual(ds.map((r) => r.id), [17951]);
  const stats = await rpc(`select review_stats()`);
  assert.equal(stats.answer.todo, 2);
  assert.equal(stats.answer.stale, 1);
  assert.equal(stats.interaction.todo, 1);
});

test('item carries leaflet sections, the used ones first', async () => {
  const it = await rpc(`select review_item('answer', 1341)`);
  assert.equal(it.source.sections[0].key, 'dose');
  assert.equal(it.source.sections[0].used, true);
  assert.equal(it.version.length, 32);
});

test('approve sets reviewer from the JWT and logs it', async () => {
  const it = await rpc(`select review_item('answer', 1341)`);
  await rpc(`select review_decide('answer', 1341, 'OK', $1)`, [it.version]);
  const [a] = (await db.query(`select reviewed_by, reviewed_at, review_decision from answers where id = 1341`)).rows;
  assert.equal(a.reviewed_by, 'pharm@example.nz');
  assert.ok(a.reviewed_at);
  assert.equal(a.review_decision, 'OK');
  const [l] = (await db.query(`select * from review_log where item_id = 1341`)).rows;
  assert.equal(l.reviewer, 'pharm@example.nz');
  assert.equal(l.item_kind, 'answer');
});

test('edit saves text, a stale version is refused', async () => {
  const it = await rpc(`select review_item('answer', 1345)`);
  assert.match(await err(rpc(`select review_decide('answer', 1345, 'OK', 'wrong')`)), /changed since you opened/);
  assert.match(await err(rpc(`select review_decide('answer', 1345, 'EDIT', $1, null, '{"body":" "}')`, [it.version])), /corrected text/);
  await rpc(`select review_decide('answer', 1345, 'EDIT', $1, 'added RA', '{"body":"For rheumatoid arthritis and psoriasis."}')`, [it.version]);
  const [a] = (await db.query(`select body, reviewed_at from answers where id = 1345`)).rows;
  assert.equal(a.body, 'For rheumatoid arthritis and psoriasis.');
  assert.ok(a.reviewed_at);
  const [l] = (await db.query(`select body_before, body_after from review_log where item_id = 1345`)).rows;
  assert.equal(l.body_before, 'For arthritis.');
});

test('stale and raw rows can never be published', async () => {
  const st = await rpc(`select review_item('answer', 5)`);
  assert.match(await err(rpc(`select review_decide('answer', 5, 'OK', $1)`, [st.version])), /stale/);
  await rpc(`select review_decide('answer', 5, 'REJECT', $1, 'old brand')`, [st.version]);
  assert.match(await err(rpc(`select review_decide('answer', 6, 'OK', $1)`, ['x'])), /raw leaflet text/);
});

test('query needs a note; reset undoes', async () => {
  const it = await rpc(`select review_item('answer', 17951)`);
  assert.match(await err(rpc(`select review_decide('answer', 17951, 'QUERY', $1)`, [it.version])), /note/);
  await rpc(`select review_decide('datasheet', 17951, 'QUERY', $1, 'check max dose')`, [it.version]);
  let ds = await rpc(`select review_queue('datasheet', 'query')`);
  assert.deepEqual(ds.map((r) => r.id), [17951]);
  await rpc(`select review_decide('datasheet', 17951, 'RESET', $1)`, [it.version]);
  ds = await rpc(`select review_queue('datasheet')`);
  assert.deepEqual(ds.map((r) => r.id), [17951]);
});

test('quiz edit validates four choices', async () => {
  const it = await rpc(`select review_item('quiz', 1)`);
  assert.match(await err(rpc(`select review_decide('quiz', 1, 'EDIT', $1, null, '{"question":"Q","choices":["a","b"],"correct_index":0,"explanation":"e"}')`, [it.version])), /4 choices/);
  await rpc(`select review_decide('quiz', 1, 'EDIT', $1, null, $2)`, [it.version,
    JSON.stringify({ question: 'How often do you take it?', choices: ['Every day', 'Once a week', 'Once a month', 'Only when sore'], correct_index: 1, explanation: 'Once a week.' })]);
  const [q] = (await db.query(`select question, choices, correct_index, reviewed_by from quiz_questions where id = 1`)).rows;
  assert.equal(q.question, 'How often do you take it?');
  assert.equal(q.choices[3], 'Only when sore');
  assert.equal(q.reviewed_by, 'pharm@example.nz');
});

test('interactions: approve or reject only, never edit', async () => {
  const it = await rpc(`select review_item('interaction', 1)`);
  assert.equal(it.other_medicine, 'Ibuprofen');
  assert.match(await err(rpc(`select review_decide('interaction', 1, 'EDIT', $1, null, '{"body":"x"}')`, [it.version])), /word for word/);
  await rpc(`select review_decide('interaction', 1, 'OK', $1)`, [it.version]);
  const [i] = (await db.query(`select review_decision, reviewed_by from interaction_mentions where id = 1`)).rows;
  assert.equal(i.review_decision, 'APPROVE');
  assert.equal(i.reviewed_by, 'pharm@example.nz');
});

test('brand switch explainer can be edited', async () => {
  const it = await rpc(`select review_item('brand_switch', 1)`);
  await rpc(`select review_decide('brand_switch', 1, 'EDIT', $1, null, '{"explainer":"Pharmac changed the brand."}')`, [it.version]);
  const [b] = (await db.query(`select explainer, reviewed_at from brand_switches where id = 1`)).rows;
  assert.equal(b.explainer, 'Pharmac changed the brand.');
  assert.ok(b.reviewed_at);
  const h = await rpc(`select review_history()`);
  assert.equal(h[0].kind, 'brand_switch');
});
