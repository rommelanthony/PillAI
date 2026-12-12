// POST /api/ask  — Pill-AI medicines chat.
// Contract: pill-ai-testing/CONTRACT.md. No model call on this path: every
// reply is a pharmacist-reviewed answer from Supabase or a fixed template.

import { answer } from './_lib/engine.js';
import { getState } from './_lib/state.js';
import { cors } from './_lib/cors.js';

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

    // Log the shape of the question, never its words. Eval traffic is skipped.
    if (st.logger && !req.headers['x-eval-case']) {
      const med = r.medicine_key ? st.cat.keyToId.get(r.medicine_key) : null;
      st.logger.logQuestion({
        medicine_id: med ?? null, intent: r.intent, lang: body.lang || 'en',
        path: r.route, latency_ms: latency, had_citation: r.route === 'answer',
      }).catch(() => {});
    }
    return res.status(200).json(r);
  } catch (err) {
    console.error('[ask] failed:', err?.message || err);
    // Fail safe: a fixed message, never a guess.
    return res.status(200).json({
      route: 'unavailable', medicine_key: null, intent: null, form_group: null, answer_id: null,
      refer_reason: 'error', source: null, options: [],
      text: 'Sorry, Pill-AI can’t answer right now. Please try again shortly, or ask your pharmacist, or call Healthline free on 0800 611 116. In an emergency call 111.',
    });
  }
}
