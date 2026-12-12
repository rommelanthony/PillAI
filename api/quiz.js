// POST /api/quiz  { medicine: "<name from the reminder>", seen: [ids] }
// One Learn-tab question about that medicine. No model call: questions are
// made offline (pipeline/quiz/gen_quiz.py) and served only after a pharmacist
// approves them (RLS on quiz_questions). The medicine name is not logged.
//
// -> { status: 'ok', id, medicine, question, choices[4], correct_index, explanation, source_url }
//  | { status: 'none',    medicine, message }   no approved questions yet
//  | { status: 'unknown', message }             name not recognised

import { findNames, resolveIds } from './_lib/engine.js';
import { getState } from './_lib/state.js';
import { cors } from './_lib/cors.js';

export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  if (cors(req, res)) return;
  if (req.method !== 'POST') return res.status(405).json({ error: 'POST only' });
  let body = req.body;
  if (typeof body === 'string') { try { body = JSON.parse(body); } catch { body = {}; } }
  const name = String(body?.medicine || '').slice(0, 120);
  const seen = new Set((Array.isArray(body?.seen) ? body.seen : []).map(Number));

  try {
    const st = await getState();
    const { exact, fuzzy } = findNames(st.cat, name);
    const hit = exact[0] || fuzzy.find((f) => f.sure);
    const r = hit ? resolveIds(st.cat, hit.ids) : { kind: 'none' };
    const ids = r.kind === 'one' ? r.group : r.kind === 'choose' ? r.ids : [];
    if (!ids.length) {
      return res.status(200).json({ status: 'unknown', message: 'We could not match that medicine name, so there is no quiz for it yet.' });
    }
    const display = hit.display || name;
    // With the staging service key RLS is bypassed, so drafts show only when allowed.
    const rows = (await st.store.getQuizQuestions(ids))
      .filter((q) => st.allowUnreviewed || (q.reviewed_at && !q.is_stale))
      .map(({ reviewed_at, is_stale, ...q }) => ({ ...q, draft: !reviewed_at || is_stale }));
    if (!rows.length) {
      return res.status(200).json({ status: 'none', medicine: display, message: `Our pharmacist hasn't checked any questions about ${display} yet.` });
    }
    const fresh = rows.filter((q) => !seen.has(q.id));
    const pool = fresh.length ? fresh : rows;
    const q = pool[Math.floor(Math.random() * pool.length)];
    return res.status(200).json({ status: 'ok', medicine: display, ...q, all_seen: !fresh.length });
  } catch (err) {
    console.error('[quiz] failed:', err?.message || err);
    return res.status(200).json({ status: 'error', message: 'The quiz is not available right now. Please try again shortly.' });
  }
}
