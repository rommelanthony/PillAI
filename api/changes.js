// GET /api/changes?since=YYYY-MM-DD
// Leaflet updates, withdrawn leaflets and reviewed brand changes since a date,
// for EVERY medicine. The phone keeps only the ones for its own medicines, so
// the request names no medicine and the reply can be cached for everyone.
//
// -> { as_of, changes: [{ id, kind, medicine_id, medicine, date, source_url, text, names[] }] }

import { buildFeed } from './_lib/changes.js';
import { getState } from './_lib/state.js';
import { cors } from './_lib/cors.js';

const MAX_DAYS = 120;

export default async function handler(req, res) {
  if (cors(req, res)) return;
  if (req.method !== 'GET') return res.status(405).json({ error: 'GET only' });
  const q = String(req.query?.since || '');
  const floor = new Date(Date.now() - MAX_DAYS * 864e5);
  let since = /^\d{4}-\d{2}-\d{2}$/.test(q) ? new Date(`${q}T00:00:00Z`) : floor;
  if (Number.isNaN(since.getTime()) || since < floor) since = floor;
  try {
    const st = await getState();
    const feed = buildFeed(st.cat, await st.store.getChanges(since.toISOString()));
    // Same answer for everyone: let the CDN keep it for an hour.
    res.setHeader('Cache-Control', 'public, max-age=300, s-maxage=3600');
    return res.status(200).json(feed);
  } catch (err) {
    console.error('[changes] failed:', err?.message || err);
    res.setHeader('Cache-Control', 'no-store');
    return res.status(200).json({ as_of: null, changes: [], error: 'unavailable' });
  }
}
