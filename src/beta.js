// Closed beta: a random id for this browser tab (not linked to a person, gone
// when the tab closes) and the app's build version, sent with each question so
// beta stats can count sessions without knowing who anyone is.
/* global __APP_VERSION__ */

function makeId() {
  const a = new Uint8Array(12);
  (globalThis.crypto || window.crypto).getRandomValues(a);
  return Array.from(a, (b) => b.toString(16).padStart(2, '0')).join('');
}

let id = null;
export function betaSession() {
  if (id) return id;
  try {
    id = sessionStorage.getItem('pillai_session');
    if (!id) { id = makeId(); sessionStorage.setItem('pillai_session', id); }
  } catch { id = id || makeId(); }
  return id;
}

export const APP_VERSION = typeof __APP_VERSION__ === 'string' ? __APP_VERSION__ : 'dev';
