// POST /api/interactions  { medicines: ["<names the person saved on this phone>"] }
// What the Medsafe leaflets for these medicines say about each other. Only
// pharmacist-approved quotes are ever shown; see api/_lib/interactions.js.
// Names are used for this one lookup and never logged or stored.
//
// -> { status: 'ok' | 'too_few' | 'off', intro, help, medicines, unknown, unknown_text,
//      pairs: [{ a, b, status, text, quotes: [{ leaflet, quote, source_url }], same_ingredient, leaflets }] }
//  | { status: 'error', message }

import { checkInteractions } from './_lib/interactions.js';
import { getState } from './_lib/state.js';
import { cors } from './_lib/cors.js';

export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  if (cors(req, res)) return;
  if (req.method !== 'POST') return res.status(405).json({ error: 'POST only' });
  // Kill switch: set INTERACTIONS_OFF=1 on Vercel and redeploy.
  if (process.env.INTERACTIONS_OFF === '1') {
    return res.status(200).json({ status: 'off', message: 'The medicine checker is switched off for now. Please ask your pharmacist.' });
  }
  let body = req.body;
  if (typeof body === 'string') { try { body = JSON.parse(body); } catch { body = {}; } }
  body = body && typeof body === 'object' ? body : {};
  const names = Array.isArray(body.medicines) ? body.medicines : [];

  try {
    const st = await getState();
    return res.status(200).json(await checkInteractions(st.cat, st.store, names));
  } catch (err) {
    console.error('[interactions] failed:', err?.message || err);
    return res.status(200).json({ status: 'error', message: 'The medicine checker isn’t available right now. Please try again shortly, or ask your pharmacist.' });
  }
}
