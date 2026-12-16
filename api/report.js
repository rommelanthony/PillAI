// POST /api/report — "Report a problem" on a chat reply (closed beta).
// { reason, comment?, answer_id?, log_id?, route?, medicine_key?, session?, app_version? }
// -> { ok: true, id } | { ok: false, error }
// The comment is optional and capped at 500 characters; the app asks people
// not to type names, NHI numbers or other personal details.

import { getState } from './_lib/state.js';
import { cors } from './_lib/cors.js';
import { sessionOf, appVersionOf, REASONS } from './_lib/beta.js';

const num = (v) => (Number.isSafeInteger(Number(v)) && Number(v) > 0 ? Number(v) : null);

export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  if (cors(req, res)) return;
  if (req.method !== 'POST') return res.status(405).json({ ok: false, error: 'POST only' });

  let body = req.body;
  if (typeof body === 'string') { try { body = JSON.parse(body); } catch { body = {}; } }
  body = body && typeof body === 'object' ? body : {};

  const reason = String(body.reason || '');
  if (!REASONS.includes(reason)) return res.status(400).json({ ok: false, error: 'Pick a reason' });

  try {
    const st = await getState();
    if (!st.logger) throw new Error('logging not configured');
    const med = body.medicine_key ? st.cat.keyToId.get(String(body.medicine_key)) : null;
    const id = await st.logger.reportProblem({
      p_reason: reason,
      p_comment: String(body.comment || '').slice(0, 500),
      p_answer_id: num(body.answer_id),
      p_question_log_id: num(body.log_id),
      p_route: String(body.route || '').slice(0, 20) || null,
      p_medicine_id: med ?? null,
      p_session_hash: sessionOf(body),
      p_app_version: appVersionOf(body),
    });
    return res.status(200).json({ ok: true, id });
  } catch (err) {
    console.error('[report] failed:', err?.message || err);
    return res.status(200).json({ ok: false, error: 'Could not send the report. Please try again.' });
  }
}
