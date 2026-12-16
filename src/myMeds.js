// The patient's own medicines: every name they have set a reminder for. Kept
// only on this phone, and used to pick which medicines the Learn quiz asks about.
const KEY = 'pillai:myMeds';

export function getMyMeds() {
  try { return JSON.parse(localStorage.getItem(KEY)) || []; } catch { return []; }
}

export function addMyMed(name) {
  const n = String(name || '').trim();
  if (!n) return getMyMeds();
  const list = getMyMeds().filter((m) => m.toLowerCase() !== n.toLowerCase());
  list.unshift(n);
  localStorage.setItem(KEY, JSON.stringify(list.slice(0, 20)));
  return list;
}

export function removeMyMed(name) {
  const list = getMyMeds().filter((m) => m.toLowerCase() !== String(name).toLowerCase());
  localStorage.setItem(KEY, JSON.stringify(list));
  return list;
}

// Medicines in the "My medicines" health store (src/health/store.js, key
// "pillai:health", PR #4), read directly so this works with or without it.
// personId 'me' only for the interaction check: a caregiver's list is a
// different person, so their medicines are never mixed with the user's.
function healthMeds({ everyone = false } = {}) {
  try {
    const s = JSON.parse(localStorage.getItem('pillai:health')) || {};
    return (s.meds || []).filter((m) => m && m.name && (everyone || (m.personId || 'me') === 'me')).map((m) => String(m.name));
  } catch { return []; }
}

const uniq = (list) => {
  const seen = new Set();
  return list.filter((n) => { const k = n.trim().toLowerCase(); if (!k || seen.has(k)) return false; seen.add(k); return true; });
};

// The person's own medicines, from both lists.
export function getOwnMedNames() { return uniq([...getMyMeds(), ...healthMeds()]); }
// Everyone's medicines on this phone (change alerts cover a parent's or child's too).
export function getAllMedNames() { return uniq([...getMyMeds(), ...healthMeds({ everyone: true })]); }
