// Supply details the user confirmed from a scanned pharmacy label. Kept only
// on this phone. The refill tracker reads this key and the window event.
//
// Shape, keyed by lower-cased medicine name:
//   { medicine, quantity, unitsPerDose, timesPerDay, repeats, dispensedDate, scannedAt }
// quantity is in units (tablets, capsules, mL), not packs. timesPerDay is null
// for "as needed". Any field the user left blank is null.
const KEY = 'pillai:labelSupply';

function load() {
  try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch { return {}; }
}

export function getAllLabelSupply() {
  return load();
}

export function getLabelSupply(name) {
  return load()[String(name || '').trim().toLowerCase()] || null;
}

export function saveLabelSupply(entry) {
  const medicine = String(entry.medicine || '').trim();
  if (!medicine) return null;
  const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);
  const clean = {
    medicine,
    quantity: num(entry.quantity),
    unitsPerDose: num(entry.unitsPerDose),
    timesPerDay: num(entry.timesPerDay),
    repeats: num(entry.repeats),
    dispensedDate: /^\d{4}-\d{2}-\d{2}$/.test(entry.dispensedDate || '') ? entry.dispensedDate : null,
    scannedAt: new Date().toISOString(),
  };
  const all = load();
  all[medicine.toLowerCase()] = clean;
  localStorage.setItem(KEY, JSON.stringify(all));
  try { window.dispatchEvent(new CustomEvent('pillai:labelSupply', { detail: clean })); } catch { /* no window in tests */ }
  return clean;
}
