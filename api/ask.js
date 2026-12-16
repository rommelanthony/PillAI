// POST /api/ask  — Pill-AI medicines chat.
// Contract: pill-ai-testing/CONTRACT.md. No model call on this path: every
// reply is a pharmacist-reviewed answer from Supabase or a fixed template.

import { answer } from './_lib/engine.js';
import { getState } from './_lib/state.js';
import { cors } from './_lib/cors.js';
import { sessionOf, appVersionOf, within } from './_lib/beta.js';

export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  if (cors(req, res)) return;
  if (req.method !== 'POST') return res.status(405).json({ error: 'POST only' });

  const t0 = Date.now();
  let body = req.body;
  if (typeof body === 'string') { try { body = JSON.parse(body); } catch { body = {}; } }
  body = body && typeof body === 'object' ? body : {};

  try {
    const st = await getState();
    const r = await answer(st.cat, st.store, body, { allowUnreviewed: st.allowUnreviewed });
    const latency = Date.now() - t0;

    // Log the shape of the question, never its words. Eval traffic is tagged
    // so beta stats can leave it out. The log id comes back so "Report a
    // problem" can point at this exact reply; logging never delays the answer
    // by more than 400 ms or breaks it.
    let logId = null;
    if (st.logger) {
      const med = r.medicine_key ? st.cat.keyToId.get(r.medicine_key) : null;
      logId = await within(st.logger.logQuestion({
        p_route: r.route, p_medicine_id: med ?? null, p_intent: r.intent ?? null,
        p_form_group: r.form_group ?? null, p_answer_id: r.answer_id ?? null,
        p_match_score: typeof r.match_score === 'number' ? r.match_score : null,
        p_lang: body.lang || 'en', p_latency_ms: latency,
        p_session_hash: sessionOf(body), p_app_version: appVersionOf(body),
        p_is_eval: !!req.headers['x-eval-case'],
      }), 400);
    }
    return res.status(200).json({ ...r, log_id: typeof logId === 'number' ? logId : null });
  } catch (err) {
    console.error('[ask] failed:', err?.message || err);
    // Fail safe: a fixed message, never a guess.
    return res.status(200).json({
      route: 'unavailable', medicine_key: null, intent: null, form_group: null, answer_id: null,
      refer_reason: 'error', source: null, options: [], log_id: null,
      text: 'Sorry, Pill-AI can’t answer right now. Please try again shortly, or ask your pharmacist, or call Healthline free on 0800 611 116. In an emergency call 111.',
    });
  }
}
