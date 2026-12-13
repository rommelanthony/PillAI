// GET /api/cards
// Checked leaflet facts for EVERY medicine: what it's for, how to take it,
// when you start, and what to do if you miss a dose, plus reviewed Pharmac
// brand-change explainers. The phone keeps only its own medicines, so the
// request names no medicine and the reply is the same for everyone.
//
// -> { as_of, meds: [...] }   (see api/_lib/cards.js)

import { buildCards } from './_lib/cards.js';
import { getState } from './_lib/state.js';
import { cors } from './_lib/cors.js';

export default async function handler(req, res) {
  if (cors(req, res)) return;
  if (req.method !== 'GET') return res.status(405).json({ error: 'GET only' });
  try {
    const st = await getState();
    const feed = buildCards(st.cat, await st.store.getCardContent({ allowUnreviewed: st.allowUnreviewed }), { allowUnreviewed: st.allowUnreviewed });
    res.setHeader('Cache-Control', 'public, max-age=600, s-maxage=3600');
    return res.status(200).json(feed);
  } catch (err) {
    console.error('[cards] failed:', err?.message || err);
    res.setHeader('Cache-Control', 'no-store');
    return res.status(200).json({ as_of: null, meds: [], error: 'unavailable' });
  }
}
