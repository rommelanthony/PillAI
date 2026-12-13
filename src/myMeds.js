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
