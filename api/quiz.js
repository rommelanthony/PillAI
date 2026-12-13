// POST /api/quiz  { medicines: ["<names from the patient's own reminders>"], seen: [ids] }
// One Learn-tab question about one of the patient's own medicines. No model
// call: questions are made offline from the Medsafe leaflet
// (pipeline/quiz/gen_quiz.py). Each comes back with `checked`: false means a
// pharmacist hasn't reviewed it yet, and the app says so. Names are not logged.
//
// -> { status: 'ok', id, medicine, question, choices[4], correct_index, explanation, source_url, checked }
//  | { status: 'none',    medicines, message }   no questions for these medicines
//  | { status: 'unknown', message }              no name recognised

import { findNames, resolveIds } from './_lib/engine.js';
import { getState } from './_lib/state.js';
import { cors } from './_lib/cors.js';

export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  if (cors(req, res)) return;
  if (req.method !== 'POST') return res.status(405).json({ error: 'POST only' });
  let body = req.body;
  if (typeof body === 'string') { try { body = JSON.parse(body); } catch { body = {}; } }
  body = body && typeof body === 'object' ? body : {};
  const names = (Array.isArray(body.medicines) ? body.medicines : [body.medicine])
    .filter(Boolean).map((n) => String(n).slice(0, 120)).slice(0, 20);
  const seen = new Set((Array.isArray(body.seen) ? body.seen : []).map(Number));

  try {
    const st = await getState();
    const display = new Map(); // medicine id -> name to show
    for (const name of names) {
      const { exact, fuzzy } = findNames(st.cat, name);
      const hit = exact[0] || fuzzy.find((f) => f.sure);
      if (!hit) continue;
      const r = resolveIds(st.cat, hit.ids);
      const ids = r.kind === 'one' ? r.group : r.kind === 'choose' ? r.ids : [];
      for (const id of ids) display.set(id, hit.display || name);
    }
    if (!display.size) {
      return res.status(200).json({ status: 'unknown', message: 'We couldn’t match your medicine’s name, so there’s no quiz for it yet. Check the spelling in your reminder.' });
    }
    const rows = await st.store.getQuizQuestions([...display.keys()]);
    const shown = [...new Set(display.values())];
    if (!rows.length) {
      return res.status(200).json({ status: 'none', medicines: shown, message: `There are no questions about ${shown.join(' or ')} yet.` });
    }
    const fresh = rows.filter((q) => !seen.has(q.id));
    const pool = fresh.length ? fresh : rows;
    const q = pool[Math.floor(Math.random() * pool.length)];
    return res.status(200).json({ status: 'ok', medicine: display.get(q.medicine_id), ...q, all_seen: !fresh.length });
  } catch (err) {
    console.error('[quiz] failed:', err?.message || err);
    return res.status(200).json({ status: 'error', message: 'The quiz is not available right now. Please try again shortly.' });
  }
}
