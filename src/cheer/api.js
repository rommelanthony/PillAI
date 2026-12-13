// src/cheer/api.js
// Cheer Squad client. No accounts: this phone makes a random secret once and
// keeps it in local storage; the server only ever stores a hash of it. Losing
// it (clearing the app's data) means starting a new squad.
import { apiUrl } from '../apiBase.js';

const SECRET_KEY = 'pillai:cheerSecret';

function makeSecret() {
  const bytes = new Uint8Array(32);
  crypto.getRandomValues(bytes);
  return btoa(String.fromCharCode(...bytes)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function secret() {
  let s = null;
  try { s = localStorage.getItem(SECRET_KEY); } catch { /* storage blocked */ }
  if (!s || s.length < 32) {
    s = makeSecret();
    try { localStorage.setItem(SECRET_KEY, s); } catch { /* keeps working this session */ }
  }
  return s;
}

export class CheerError extends Error {
  constructor(code) { super(code); this.code = code; }
}

async function call(action, data = {}) {
  let res;
  try {
    res = await fetch(apiUrl('/api/cheer'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action, secret: secret(), ...data }),
      cache: 'no-store',
    });
  } catch {
    throw new CheerError('offline');
  }
  const body = await res.json().catch(() => null);
  if (!res.ok) throw new CheerError(body?.error || 'unavailable');
  return body;
}

export const getState    = () => call('state');
export const setNickname = (nickname) => call('set_nickname', { nickname });
export const createInvite = () => call('create_invite');
export const joinSquad   = (code) => call('join', { code });
export const sendCheer   = (to, kind, preset) => call('send', { to, kind, preset });
export const markRead    = () => call('mark_read');
export const removeMate  = (other) => call('remove', { other });
export const deleteMe    = async () => {
  const r = await call('delete_me');
  try {
    localStorage.removeItem(SECRET_KEY);
    localStorage.removeItem('pillai:cheerNickname');
    localStorage.removeItem('pillai:cheerShareProgress');
  } catch { /* ignore */ }
  return r;
};

// Only phones that have set a nickname are in a squad at all, so automatic
// messages are skipped (no network call) for everyone else.
export function hasJoinedCheer() {
  try { return !!localStorage.getItem('pillai:cheerNickname'); } catch { return false; }
}
export function rememberNickname(n) {
  try { if (n) localStorage.setItem('pillai:cheerNickname', n); } catch { /* ignore */ }
}

// Whether this person lets the Track tab tell their squad about missed doses
// and milestones. Off until they turn it on in the Cheer tab.
const SHARE_KEY = 'pillai:cheerShareProgress';
export function shareProgressOn() {
  try { return localStorage.getItem(SHARE_KEY) === '1'; } catch { return false; }
}
export function setShareProgress(on) {
  try { on ? localStorage.setItem(SHARE_KEY, '1') : localStorage.removeItem(SHARE_KEY); } catch { /* ignore */ }
}

// Automatic messages from the Track tab to the whole squad. They carry no
// medicine, dose or time: only "could use a nudge" or "reached 50%".
export async function notifySquad(kind, { milestone } = {}) {
  if (!hasJoinedCheer() || !shareProgressOn()) return { ok: true, sent: 0 };
  if (kind !== 'NUDGE_REQUEST' && kind !== 'CHEER_REQUEST') throw new Error('notifySquad: bad kind');
  return call('send', { kind, milestone: milestone ?? undefined });
}
