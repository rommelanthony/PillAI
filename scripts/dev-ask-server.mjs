// Local, dev-only server for /api/ask that can serve UNREVIEWED drafts, for
// running the eval before pharmacist sign-off.
//
// It reads the database directly with the DB password, so it bypasses RLS.
// That is exactly why it lives in scripts/ and not api/: it is never deployed.
//
//   PILLAI_DB_PASSWORD=... node scripts/dev-ask-server.mjs [--port 3001] [--reviewed-only]
//
// Then: python run_eval.py --url http://localhost:3001/api/ask

import http from 'node:http';
import pg from 'pg';
import { buildCatalog, answer } from '../api/_lib/engine.js';

if (process.env.VERCEL || process.env.VERCEL_ENV) {
  console.error('dev-ask-server must never run on Vercel.');
  process.exit(1);
}
const args = process.argv.slice(2);
const port = Number(args[args.indexOf('--port') + 1]) || 3001;
const allowUnreviewed = !args.includes('--reviewed-only');
const password = process.env.PILLAI_DB_PASSWORD;
if (!password) { console.error('Set PILLAI_DB_PASSWORD'); process.exit(1); }

const pool = new pg.Pool({
  host: process.env.PILLAI_DB_HOST || 'aws-0-ap-southeast-2.pooler.supabase.com',
  port: 5432,
  user: process.env.PILLAI_DB_USER || 'postgres.tmwdtttwzwjeogtwaiht',
  database: 'postgres',
  password,
  ssl: { rejectUnauthorized: false },
  max: 3,
});

const store = {
  async loadCatalog() {
    const q = (s) => pool.query(s).then((r) => r.rows);
    const [medicines, names, docs, confusables, slots] = await Promise.all([
      q('select id, key, generic_name, is_active from medicines order by id'),
      q('select medicine_id, name, kind from medicine_names order by id'),
      q(`select id, medicine_id, source_url, source_filename, form_group,
                to_char(cmi_version_date,'YYYY-MM-DD') cmi_version_date, fetched_at, withdrawn_at
         from cmi_documents order by id`),
      q('select a_id, b_id from confusable_pairs'),
      q('select * from answer_slots() order by id'),
    ]);
    return { medicines, names, docs, confusables, slots };
  },
  async getAnswer(id) {
    const r = await pool.query('select id, body, reviewed_at, is_stale, lang from answers where id = $1', [id]);
    const row = r.rows[0];
    if (!row) return null;
    if (!allowUnreviewed && (!row.reviewed_at || row.is_stale)) return null; // mimic RLS
    return row;
  },
  async getExtras(ids) {
    const r = await pool.query(`select distinct on (url) url, title, label, reviewed_at from secondary_links
                                where medicine_id = any($1) order by url`, [ids]);
    const healthify = r.rows.filter((l) => l.reviewed_at || allowUnreviewed)
      .map((l) => ({ url: l.url, title: l.title, label: l.label, draft: !l.reviewed_at }));
    return { healthify, brand_switch: await this.getBrandSwitch(ids) };
  },
  async getBrandSwitch(ids) {
    const r = await pool.query(`select old_brand, new_brand, product, change_window, explainer, notice_url,
                                       notice_title, notice_fetched_at, reviewed_at
                                from brand_switches where medicine_id = any($1) order by notice_fetched_at desc`, [ids]);
    return r.rows.find((b) => b.reviewed_at || allowUnreviewed) || null;
  },
};

const cat = buildCatalog(await store.loadCatalog());
console.log(`catalog: ${cat.meds.size} medicines, ${cat.index.size} name keys; unreviewed drafts ${allowUnreviewed ? 'ON (dev only)' : 'off'}`);

http.createServer(async (req, res) => {
  if (req.method !== 'POST' || !req.url.startsWith('/api/ask')) { res.writeHead(404); return res.end(); }
  let raw = '';
  for await (const c of req) raw += c;
  let body = {};
  try { body = JSON.parse(raw || '{}'); } catch {}
  try {
    const r = await answer(cat, store, body, { allowUnreviewed });
    res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
    res.end(JSON.stringify(r));
  } catch (e) {
    console.error(e);
    res.writeHead(500); res.end(JSON.stringify({ error: String(e) }));
  }
}).listen(port, () => console.log(`dev /api/ask on http://localhost:${port}/api/ask`));
