// Shared by /api/ask and /api/quiz: Supabase config and the cached catalog.
import { buildCatalog } from './engine.js';
import { restStore } from './store.js';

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
  // Logging and problem reports go through security-definer functions
  // (log_question, report_problem), so the publishable key is enough.
  return { url, key: allowUnreviewed ? service : anon, allowUnreviewed, logKey: anon };
}

export async function getState() {
  if (cached && Date.now() - cached.at < CATALOG_TTL_MS) return cached;
  const cfg = config();
  const store = restStore({ url: cfg.url, key: cfg.key });
  const cat = buildCatalog(await store.loadCatalog());
  const logger = cfg.logKey ? restStore({ url: cfg.url, key: cfg.logKey }) : null;
  cached = { at: Date.now(), cat, store, logger, allowUnreviewed: cfg.allowUnreviewed };
  return cached;
}

