// Medicine info cards, matched on this phone.
//
// The app downloads the same feed for everyone (/api/cards) and keeps only the
// entries for medicines saved here. The request never names a medicine, and
// only the matched entries are stored (localStorage "pillai:medInfo").
import { apiUrl } from '../apiBase.js';
import { matchMedicine } from './medInfoMatch.js';

const KEY = 'pillai:medInfo';
const FRESH_MS = 12 * 3600e3;

function read() {
  try { return JSON.parse(localStorage.getItem(KEY)) || null; } catch { return null; }
}
function write(v) { try { localStorage.setItem(KEY, JSON.stringify(v)); } catch { /* storage full or off */ } }

const k = (n) => String(n || '').trim().toLowerCase();

// Cached results, keyed by lower-case saved name: { status, med?, medicines? }.
export function cachedInfo() { return read()?.byName || {}; }

/**
 * Info for each saved name. Downloads the feed when a name is new or the
 * cache is older than 12 hours; offline, keeps what it had.
 */
export async function loadMedInfo(names, { force = false } = {}) {
  const list = [...new Set((names || []).map(k).filter(Boolean))];
  const cache = read() || { at: 0, byName: {} };
  const missing = list.some((n) => !cache.byName[n]);
  if (!list.length) return {};
  if (force || missing || Date.now() - Number(cache.at || 0) > FRESH_MS) {
    try {
      const r = await fetch(apiUrl('/api/cards'));
      const feed = await r.json();
      if (Array.isArray(feed?.meds) && !feed.error) {
        const byName = {};
        for (const n of list) byName[n] = matchMedicine(n, feed.meds);
        write({ at: Date.now(), as_of: feed.as_of, byName });
        return byName;
      }
    } catch { /* offline */ }
  }
  // A medicine removed from the list takes its info with it.
  const byName = {};
  for (const n of list) if (cache.byName[n]) byName[n] = cache.byName[n];
  return byName;
}

export function infoFor(byName, name) { return byName?.[k(name)] || null; }
