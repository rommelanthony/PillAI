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
import { normalize, detectForm } from './_lib/text.js';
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
    const scopes = new Map(); // medicine id -> what the person has of it: { urls, forms } | null (all)
    for (const name of names) {
      const { exact, fuzzy } = findNames(st.cat, name);
      const hit = exact[0] || fuzzy.find((f) => f.sure);
      if (!hit) continue;
      const r = resolveIds(st.cat, hit.ids);
      let ids = r.kind === 'one' ? r.group : r.kind === 'choose' ? r.ids : [];
      const scope = productScope(st.cat, ids, hit, name);
      if (scope?.ids) ids = scope.ids;
      for (const id of ids) {
        display.set(id, hit.display || name);
        // Two reminders for one medicine (a capsule and an ointment) widen it.
        const prev = scopes.has(id) ? scopes.get(id) : undefined;
        if (prev === null || !scope) scopes.set(id, null);
        else scopes.set(id, prev ? { urls: new Set([...prev.urls, ...scope.urls]), forms: new Set([...prev.forms, ...scope.forms]) } : scope);
      }
    }
    if (!display.size) {
      return res.status(200).json({ status: 'unknown', message: 'We couldn’t match your medicine’s name, so there’s no quiz for it yet. Check the spelling in your reminder.' });
    }
    const rows = matchProduct(st.cat, await st.store.getQuizQuestions([...display.keys()]), scopes);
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

// Quiz questions are made per leaflet, so a medicine's questions can be about a
// product the person doesn't have: a tacrolimus capsule user was asked about
// Zematop ointment, a Rivotril user about Paxam, a methotrexate tablet user
// about the injection. When the saved name says which brand or form, keep to it.
export function productScope(cat, ids, hit, name) {
  const docs = ids.flatMap((id) => (cat.docsByMed.get(id) || []).filter((d) => !d.withdrawn_at));
  const brandOnly = hit.kinds?.includes('brand') && !hit.kinds?.includes('generic');
  let mine = [];
  if (brandOnly) {
    const key = normalize(hit.key || '');
    const file = (d) => normalize(d.source_filename || '').replace(/ /g, '');
    mine = docs.filter((d) => file(d).includes(key.replace(/ /g, '')));
    if (!mine.length) mine = docs.filter((d) => file(d).includes(key.split(' ')[0]));
  }
  const form = detectForm(name);
  if (form) mine = (mine.length ? mine : docs).filter((d) => d.form_group === form);
  if (!mine.length) return null;
  return {
    ids: [...new Set(mine.map((d) => Number(d.medicine_id)))],
    urls: new Set(mine.map((d) => d.source_url)),
    forms: new Set(mine.map((d) => d.form_group)),
  };
}

// The person's own leaflet first; otherwise another brand in the same form;
// never a different form.
export function matchProduct(cat, rows, scopes) {
  const out = [];
  for (const [id, scope] of scopes) {
    const own = rows.filter((q) => Number(q.medicine_id) === id);
    if (!scope) { out.push(...own); continue; }
    const exact = own.filter((q) => scope.urls.has(q.source_url));
    out.push(...(exact.length ? exact
      : own.filter((q) => scope.forms.has(cat.docByUrl.get(q.source_url)?.form_group))));
  }
  return out;
}
