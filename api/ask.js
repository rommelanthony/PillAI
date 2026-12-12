// POST /api/ask  — Pill-AI medicines chat.
// Contract: pill-ai-testing/CONTRACT.md. No model call on this path: every
// reply is a pharmacist-reviewed answer from Supabase or a fixed template.

import { buildCatalog, answer } from './_lib/engine.js';
import { restStore } from './_lib/store.js';

const CATALOG_TTL_MS = 10 * 60 * 1000;
let cached = null; // { at, cat, store, allowUnreviewed }

function config() {
  const url = process.env.SUPABASE_URL || process.env.VITE_SUPABASE_URL;
  const anon = process.env.SUPABASE_ANON_KEY || process.env.VITE_SUPABASE_ANON_KEY;
  const service = process.env.SUPABASE_SERVICE_ROLE_KEY;
  const isProd = process.env.VERCEL_ENV === 'production';

  // Staging only: serve unreviewed drafts. Refused in production, whatever the
  // environment variables say.
  let allowUnreviewed = process.env.ALLOW_UNREVIEWED === '1';
  if (allowUnreviewed && isProd) {
    console.error('[ask] ALLOW_UNREVIEWED is set in production and has been IGNORED.');
    allowUnreviewed = false;
  }
  if (allowUnreviewed && !service) {
    console.error('[ask] ALLOW_UNREVIEWED needs SUPABASE_SERVICE_ROLE_KEY; serving reviewed answers only.');
    allowUnreviewed = false;
  }
  return { url, key: allowUnreviewed ? service : anon, allowUnreviewed, logKey: service };
}

async function getState() {
  if (cached && Date.now() - cached.at < CATALOG_TTL_MS) return cached;
  const cfg = config();
  const store = restStore({ url: cfg.url, key: cfg.key });
  const cat = buildCatalog(await store.loadCatalog());
  const logger = cfg.logKey ? restStore({ url: cfg.url, key: cfg.logKey }) : null;
  cached = { at: Date.now(), cat, store, logger, allowUnreviewed: cfg.allowUnreviewed };
  return cached;
}

export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  if (req.method === 'OPTIONS') return res.status(204).end();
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
