// Medicine change alerts, matched on this phone.
//
// The app downloads the same feed for everyone (/api/changes) and keeps only
// the changes for medicines saved here (myMeds.js). The request never names a
// medicine, and nothing about the match is sent anywhere.
import { apiUrl } from './apiBase.js';
import { getAllMedNames } from './myMeds.js';

const SINCE = 'pillai:changes:since';
const DISMISSED = 'pillai:changes:dismissed';
const CACHE = 'pillai:changes:cache';
const CHECKED = 'pillai:changes:checkedAt';
const FIRST_LOOK_DAYS = 30;     // a new install sees the last month's changes
const RECHECK_MS = 6 * 3600e3;

import { matchChanges } from './changeMatch.js';

function read(key, fallback) {
  try { const v = JSON.parse(localStorage.getItem(key)); return v ?? fallback; } catch { return fallback; }
}
function write(key, v) { try { localStorage.setItem(key, JSON.stringify(v)); } catch { /* storage full or off */ } }

function sinceDate() {
  let s = read(SINCE, null);
  if (!s) {
    s = new Date(Date.now() - FIRST_LOOK_DAYS * 864e5).toISOString().slice(0, 10);
    write(SINCE, s);
  }
  return s;
}

// Alerts to show now: matched, not dismissed. Fetches at most every 6 hours.
export async function loadAlerts({ force = false } = {}) {
  const myMeds = getAllMedNames();
  const dismissed = new Set(read(DISMISSED, []));
  let cache = read(CACHE, []);
  const sig = myMeds.join('|');
  const last = read(CHECKED, {});
  // Fetch again when the list changed, or 6 hours have passed.
  const due = force || last.sig !== sig || Date.now() - Number(last.at || 0) > RECHECK_MS;
  if (due && myMeds.length) {
    try {
      const r = await fetch(apiUrl(`/api/changes?since=${encodeURIComponent(sinceDate())}`));
      const feed = await r.json();
      if (Array.isArray(feed?.changes) && !feed.error) {
        cache = matchChanges(feed.changes, myMeds);
        write(CACHE, cache);
        write(CHECKED, { at: Date.now(), sig });
      }
    } catch { /* offline: keep what we had */ }
  }
  // A medicine removed from the list takes its alerts with it.
  return cache.filter((c) => !dismissed.has(c.id) && myMeds.some((m) => m === c.mine));
}

export function dismissAlert(id) {
  const d = read(DISMISSED, []);
  if (!d.includes(id)) d.push(id);
  write(DISMISSED, d.slice(-300));
}
