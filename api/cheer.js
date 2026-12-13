// POST /api/cheer  { action, secret, ... }
// Cheer Squad (peer support). A thin pass-through to the cheer_* database
// functions (supabase/migrations/20261213100000_cheer_squad.sql), which do
// every check. Uses the publishable key: those functions are the only thing
// it can reach. `secret` is the phone's random key; it is never logged.
//
// actions:
//   state                                   -> { me, squad, events, invites }
//   set_nickname { nickname }               -> { ok, nickname }
//   create_invite                           -> { code, expires_at }
//   join { code }                           -> { ok, friend_id, nickname } | { ok:false, error }
//   send { kind, to?, preset?, milestone? } -> { ok, sent } | { ok:false, error }
//   mark_read                               -> { ok }
//   remove { other }                        -> { ok }
//   delete_me                               -> { ok }

import { cors } from './_lib/cors.js';

const ACTIONS = {
  state:         (b) => ['cheer_state', {}],
  set_nickname:  (b) => ['cheer_set_nickname', { p_nickname: str(b.nickname, 60) }],
  create_invite: (b) => ['cheer_create_invite', {}],
  join:          (b) => ['cheer_join', { p_code: str(b.code, 12) }],
  send:          (b) => ['cheer_send', {
    p_kind: str(b.kind, 16),
    p_to: uuid(b.to),
    p_preset: b.preset == null ? null : str(b.preset, 24),
    p_milestone: Number.isInteger(b.milestone) ? b.milestone : null,
  }],
  mark_read:     (b) => ['cheer_mark_read', {}],
  remove:        (b) => ['cheer_remove', { p_other: uuid(b.other) }],
  delete_me:     (b) => ['cheer_delete_me', {}],
};

// Errors the database raises on purpose; anything else is a 500.
const KNOWN = ['bad_secret', 'not_member', 'no_nickname', 'bad_nickname', 'too_many_tries', 'bad_kind', 'needs_recipient'];

function str(v, max) { return String(v ?? '').slice(0, max); }
function uuid(v) { return /^[0-9a-f-]{36}$/i.test(String(v || '')) ? String(v) : null; }

export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  if (cors(req, res)) return;
  if (req.method !== 'POST') return res.status(405).json({ error: 'POST only' });

  let body = req.body;
  if (typeof body === 'string') { try { body = JSON.parse(body); } catch { body = {}; } }
  body = body || {};
  const build = ACTIONS[body.action];
  if (!build) return res.status(400).json({ ok: false, error: 'bad_action' });
  const secret = String(body.secret || '');
  if (secret.length < 32 || secret.length > 128) return res.status(400).json({ ok: false, error: 'bad_secret' });

  const url = process.env.SUPABASE_URL;
  const key = process.env.SUPABASE_ANON_KEY;
  if (!url || !key) return res.status(503).json({ ok: false, error: 'not_configured' });

  const [fn, args] = build(body);
  try {
    const r = await fetch(`${url.replace(/\/$/, '')}/rest/v1/rpc/${fn}`, {
      method: 'POST',
      headers: { apikey: key, Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ p_secret: secret, ...args }),
    });
    const data = await r.json().catch(() => null);
    if (r.ok) return res.status(200).json(data);
    const msg = data?.message || '';
    if (KNOWN.includes(msg)) return res.status(400).json({ ok: false, error: msg });
    console.error(`[cheer] ${body.action} failed: HTTP ${r.status} ${msg.slice(0, 120)}`);
    return res.status(502).json({ ok: false, error: 'unavailable' });
  } catch (err) {
    console.error(`[cheer] ${body.action} failed:`, err?.message || err);
    return res.status(502).json({ ok: false, error: 'unavailable' });
  }
}
