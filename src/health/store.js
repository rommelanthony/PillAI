// src/health/store.js
//
// "My medicines" data for the Track tab: the people this phone looks after
// (caregiver mode), each person's medicines with their supply (refill
// tracker), a log of doses taken (streaks and adherence calendar), a
// side-effect diary, and questions to ask at the next visit.
//
// Everything is kept in localStorage on this phone only. Nothing here is sent
// to any server, and there are no accounts. Sharing a summary or the diary only
// happens when the user taps Share and picks an app themselves.
//
// Storage key "pillai:health" holds one object:
// {
//   v: 1,
//   activePersonId: 'me',
//   people:    [{ id, name, self, pharmacy?: { name, phone, url } }],
//   meds:      [{ id, personId, name, dosesPerDay, unitsPerDose, times: ['08:00'],
//                 days: null (every day) | [1, 3, 5] (Date.getDay(): 0 = Sunday),
//                 supply, supplyAt, repeatsLeft, lowDays, orderedAt, createdAt }],
//   doses:     [{ id, personId, medId, at }],
//   diary:     [{ id, personId, medId, at, feeling (1-5), note }],
//   questions: [{ id, personId, text, at }],
// }

const KEY = 'pillai:health';
const DAY = 24 * 3600 * 1000;
export const DEFAULT_LOW_DAYS = 7;   // nudge to order a repeat at 7 days left
const MAX_DOSES = 5000;               // keeps the log small (about a year for 4 meds x 3/day)
const MAX_DIARY = 500;

const blank = () => ({
  v: 1,
  activePersonId: 'me',
  people: [{ id: 'me', name: 'Me', self: true }],
  meds: [],
  doses: [],
  diary: [],
  questions: [],
});

export function load() {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY));
    if (!raw || typeof raw !== 'object') return blank();
    const s = { ...blank(), ...raw };
    if (!s.people.length) s.people = blank().people;
    if (!s.people.some((p) => p.id === s.activePersonId)) s.activePersonId = s.people[0].id;
    return s;
  } catch {
    return blank();
  }
}

export function save(s) {
  s.doses = s.doses.slice(-MAX_DOSES);
  s.diary = s.diary.slice(-MAX_DIARY);
  localStorage.setItem(KEY, JSON.stringify(s));
  return s;
}

let counter = 0;
export const newId = () => `${Date.now().toString(36)}${(counter++).toString(36)}${Math.random().toString(36).slice(2, 6)}`;

const update = (fn) => { const s = load(); fn(s); return save(s); };

// ---------- people (caregiver mode) ----------

export function addPerson(name) {
  const n = String(name || '').trim().slice(0, 40);
  if (!n) return load();
  return update((s) => {
    const id = newId();
    s.people.push({ id, name: n, self: false });
    s.activePersonId = id;
  });
}

export function renamePerson(id, name) {
  const n = String(name || '').trim().slice(0, 40);
  if (!n) return load();
  return update((s) => { const p = s.people.find((x) => x.id === id); if (p) p.name = n; });
}

/** Remove a person and everything kept for them. "Me" cannot be removed. */
export function removePerson(id) {
  return update((s) => {
    const p = s.people.find((x) => x.id === id);
    if (!p || p.self) return;
    s.people = s.people.filter((x) => x.id !== id);
    s.meds = s.meds.filter((m) => m.personId !== id);
    s.doses = s.doses.filter((d) => d.personId !== id);
    s.diary = s.diary.filter((d) => d.personId !== id);
    s.questions = s.questions.filter((q) => q.personId !== id);
    if (s.activePersonId === id) s.activePersonId = 'me';
  });
}

/**
 * Where this person orders repeats: { name, phone, url } or null to clear.
 * Only an https link is kept, and the phone keeps digits, spaces and +.
 */
export function cleanPharmacy(input) {
  if (!input) return null;
  const name = String(input.name || '').trim().slice(0, 60);
  const phone = String(input.phone || '').replace(/[^\d+ ]/g, '').trim().slice(0, 20);
  let url = String(input.url || '').trim().slice(0, 300);
  if (url && !/^https:\/\//i.test(url)) url = /^[\w.-]+\.[a-z]{2,}(\/|$)/i.test(url) ? `https://${url}` : '';
  try { if (url) url = new URL(url).href; } catch { url = ''; }
  return name || phone || url ? { name, phone, url } : null;
}

export function setPharmacy(personId, input) {
  return update((s) => { const p = s.people.find((x) => x.id === personId); if (p) p.pharmacy = cleanPharmacy(input); });
}

export function setActivePerson(id) {
  return update((s) => { if (s.people.some((p) => p.id === id)) s.activePersonId = id; });
}

// ---------- medicines and supply ----------

const toInt = (v, min, max, dflt) => {
  const n = Math.round(Number(v));
  return Number.isFinite(n) ? Math.min(max, Math.max(min, n)) : dflt;
};

// Quantities (tablets each time, supply) allow quarters: half a warfarin tablet is common.
const toQty = (v, min, max, dflt) => {
  const n = Math.round(Number(v) * 4) / 4;
  return Number.isFinite(n) ? Math.min(max, Math.max(min, n)) : dflt;
};
const blankish = (v) => v === '' || v == null;

// Days of the week a medicine is taken: null = every day.
function cleanDays(days) {
  if (!Array.isArray(days)) return null;
  const d = [...new Set(days.map(Number).filter((n) => Number.isInteger(n) && n >= 0 && n <= 6))].sort();
  return d.length === 0 || d.length === 7 ? null : d;
}

/** Is this medicine taken on this day? */
export function dueOn(med, date = new Date()) {
  return !med.days || med.days.includes(new Date(date).getDay());
}

/** Share of days the medicine is taken (1 = every day). */
const dayShare = (med) => (med.days ? med.days.length / 7 : 1);

function cleanMed(input, now) {
  const times = (input.times || []).filter((t) => /^\d{2}:\d{2}$/.test(t)).slice(0, 6);
  const dosesPerDay = toInt(input.dosesPerDay ?? (times.length || 1), 0, 12, 1);
  const supply = blankish(input.supply) ? null : toQty(input.supply, 0, 10000, null);
  return {
    name: String(input.name || '').trim().slice(0, 80),
    dosesPerDay,
    // null = not known yet (e.g. a scanned label without it): no refill countdown until it's entered.
    unitsPerDose: input.unitsPerDose === undefined ? 1
      : blankish(input.unitsPerDose) ? null : toQty(input.unitsPerDose, 0.25, 20, null),
    times,
    days: cleanDays(input.days),
    supply,
    supplyAt: supply == null ? null : now.toISOString(),
    repeatsLeft: input.repeatsLeft === '' || input.repeatsLeft == null ? null : toInt(input.repeatsLeft, 0, 20, null),
    lowDays: toInt(input.lowDays ?? DEFAULT_LOW_DAYS, 1, 30, DEFAULT_LOW_DAYS),
  };
}

export function addMed(input, now = new Date()) {
  const m = cleanMed(input, now);
  if (!m.name) return load();
  return update((s) => {
    const personId = input.personId || s.activePersonId;
    const same = s.meds.find((x) => x.personId === personId && x.name.toLowerCase() === m.name.toLowerCase());
    if (same) Object.assign(same, m);
    else s.meds.push({ id: newId(), personId, orderedAt: null, createdAt: now.toISOString(), ...m });
  });
}

/**
 * Change a medicine. `supply` is what is left now: if it differs from the
 * current count, the count restarts from now; if blank, supply is not tracked.
 */
export function updateMed(id, input, now = new Date()) {
  return update((s) => {
    const med = s.meds.find((x) => x.id === id);
    if (!med) return;
    const before = { supply: med.supply, supplyAt: med.supplyAt };
    const leftNow = supplyLeft(med, s.doses, now);
    const m = cleanMed({ ...med, ...input }, now);
    if (!m.name) return;
    Object.assign(med, m);
    if (m.supply != null && leftNow != null && m.supply === leftNow) {
      med.supply = before.supply;
      med.supplyAt = before.supplyAt;
    }
  });
}

export function removeMed(id) {
  return update((s) => {
    s.meds = s.meds.filter((m) => m.id !== id);
    s.doses = s.doses.filter((d) => d.medId !== id);
  });
}

/** The user picked up a repeat: add the new pack to what is left. */
export function addSupply(id, count, now = new Date()) {
  return update((s) => {
    const med = s.meds.find((x) => x.id === id);
    if (!med) return;
    const left = supplyLeft(med, s.doses, now);
    med.supply = Math.max(0, (left ?? med.supply ?? 0) + toQty(count, 0, 10000, 0));
    med.supplyAt = now.toISOString();
    med.orderedAt = null;
    if (med.repeatsLeft != null && med.repeatsLeft > 0) med.repeatsLeft -= 1;
  });
}

/** The user has ordered the repeat: stop nudging until they pick it up. */
export function markOrdered(id, now = new Date()) {
  return update((s) => { const med = s.meds.find((x) => x.id === id); if (med) med.orderedAt = now.toISOString(); });
}

// ---------- doses ----------

export function logDose(medId, at = new Date()) {
  return update((s) => {
    const med = s.meds.find((m) => m.id === medId);
    if (!med) return;
    s.doses.push({ id: newId(), personId: med.personId, medId, at: new Date(at).toISOString() });
  });
}

/** Undo the latest dose logged today for this medicine. */
export function undoDose(medId, now = new Date()) {
  return update((s) => {
    const today = dayKey(now);
    for (let i = s.doses.length - 1; i >= 0; i--) {
      if (s.doses[i].medId === medId && dayKey(new Date(s.doses[i].at)) === today) { s.doses.splice(i, 1); return; }
    }
  });
}

/**
 * Called by the existing single-medicine reminder (Meds Taken button). Adds the
 * medicine to "Me" if it is not there yet, then logs the dose.
 */
export function logDoseByName(name, dosesPerDay, at = new Date()) {
  const n = String(name || '').trim();
  if (!n) return load();
  let s = load();
  let med = s.meds.find((m) => m.personId === 'me' && m.name.toLowerCase() === n.toLowerCase());
  if (!med) {
    s = addMed({ name: n, dosesPerDay, personId: 'me' }, new Date(at));
    med = s.meds.find((m) => m.personId === 'me' && m.name.toLowerCase() === n.toLowerCase());
  }
  return logDose(med.id, at);
}

// ---------- diary and questions ----------

export function addDiary({ personId, medId = null, feeling, note }, now = new Date()) {
  const text = String(note || '').trim().slice(0, 500);
  const f = toInt(feeling, 1, 5, 3);
  if (!text && !feeling) return load();
  return update((s) => {
    s.diary.push({ id: newId(), personId: personId || s.activePersonId, medId: medId || null, at: now.toISOString(), feeling: f, note: text });
  });
}

export function removeDiary(id) {
  return update((s) => { s.diary = s.diary.filter((d) => d.id !== id); });
}

export function addQuestion(personId, text, now = new Date()) {
  const q = String(text || '').trim().slice(0, 300);
  if (!q) return load();
  return update((s) => { s.questions.push({ id: newId(), personId: personId || s.activePersonId, text: q, at: now.toISOString() }); });
}

export function removeQuestion(id) {
  return update((s) => { s.questions = s.questions.filter((q) => q.id !== id); });
}

// ---------- pure calculations (no storage) ----------

export function dayKey(d = new Date()) {
  const mm = String(d.getMonth() + 1).padStart(2, '0');
  const dd = String(d.getDate()).padStart(2, '0');
  return `${d.getFullYear()}-${mm}-${dd}`;
}

const startOfDay = (d) => { const x = new Date(d); x.setHours(0, 0, 0, 0); return x; };

/** Units left now, or null when the supply is not being tracked. */
export function supplyLeft(med, doses, now = new Date()) {
  if (med.supply == null || !med.unitsPerDose) return null;
  const since = new Date(med.supplyAt || 0).getTime();
  const t = now.getTime();
  const used = doses.filter((d) => d.medId === med.id && new Date(d.at).getTime() >= since && new Date(d.at).getTime() <= t).length;
  return Math.max(0, med.supply - used * med.unitsPerDose);
}

/** Whole days of medicine left, or null when not tracked or not taken daily. */
export function daysLeft(med, doses, now = new Date()) {
  const left = supplyLeft(med, doses, now);
  const perDay = (med.dosesPerDay || 0) * (med.unitsPerDose || 0) * dayShare(med);
  if (left == null || perDay <= 0) return null;
  return Math.floor(left / perDay);
}

/**
 * Refill status for one medicine:
 * { tracked, left, days, low, out, ordered, runOutDate, nudgeAt }
 * nudgeAt is when to remind (lowDays before running out, at 9am), or null.
 */
export function refillStatus(med, doses, now = new Date()) {
  const left = supplyLeft(med, doses, now);
  const days = daysLeft(med, doses, now);
  if (left == null || days == null) return { tracked: false, left, days };
  const perDay = med.dosesPerDay * med.unitsPerDose * dayShare(med);
  const runOut = startOfDay(now);
  runOut.setDate(runOut.getDate() + Math.floor(left / perDay));
  const lowDays = med.lowDays || DEFAULT_LOW_DAYS;
  const nudge = new Date(runOut);
  nudge.setDate(nudge.getDate() - lowDays);
  nudge.setHours(9, 0, 0, 0);
  const ordered = !!med.orderedAt;
  return {
    tracked: true,
    left,
    days,
    low: days <= lowDays,
    out: left <= 0,
    ordered,
    runOutDate: runOut,
    nudgeAt: ordered ? null : (nudge.getTime() > now.getTime() ? nudge : null),
  };
}

/** Doses expected for one person on one day, from the medicines they had then. */
function expectedOn(meds, day) {
  const end = new Date(day); end.setHours(23, 59, 59, 999);
  return meds
    .filter((m) => new Date(m.createdAt || 0).getTime() <= end.getTime() && dueOn(m, day))
    .reduce((n, m) => n + (m.dosesPerDay || 0), 0);
}

/**
 * Adherence for one person over the last `days` days, ending today.
 * Returns { days: [{ key, date, expected, taken, status }], fullDays, trackedDays,
 *           missed, taken, expected, streak, bestStreak }
 * status: 'full' | 'part' | 'none' | 'empty' (nothing expected) | 'today' (today, not yet complete)
 */
export function adherence(state, personId, days = 28, now = new Date()) {
  const meds = state.meds.filter((m) => m.personId === personId && (m.dosesPerDay || 0) > 0);
  const medIds = new Set(meds.map((m) => m.id));
  const byDay = {};
  for (const d of state.doses) {
    if (d.personId !== personId || !medIds.has(d.medId)) continue;
    const k = dayKey(new Date(d.at));
    byDay[k] = (byDay[k] || 0) + 1;
  }
  const today = startOfDay(now);
  const out = [];
  for (let i = days - 1; i >= 0; i--) {
    const date = new Date(today); date.setDate(date.getDate() - i);
    const key = dayKey(date);
    const expected = expectedOn(meds, date);
    const taken = Math.min(byDay[key] || 0, expected || (byDay[key] || 0));
    let status;
    if (!expected) status = 'empty';
    else if (taken >= expected) status = 'full';
    else if (i === 0) status = 'today';
    else if (taken > 0) status = 'part';
    else status = 'none';
    out.push({ key, date, expected, taken, status });
  }
  const tracked = out.filter((d) => d.status !== 'empty' && d.status !== 'today');
  const past = out.filter((d) => d.status !== 'today');
  let streak = 0;
  if (out[out.length - 1].status === 'full') streak = 1;
  for (let i = past.length - 1 - (out[out.length - 1].status === 'full' ? 1 : 0); i >= 0; i--) {
    if (past[i].status === 'full') streak++;
    else if (past[i].status === 'empty' && streak === 0) continue;
    else break;
  }
  let best = 0; let run = 0;
  for (const d of out) {
    if (d.status === 'full') { run++; best = Math.max(best, run); } else if (d.status !== 'empty' && d.status !== 'today') run = 0;
  }
  return {
    days: out,
    fullDays: tracked.filter((d) => d.status === 'full').length,
    trackedDays: tracked.length,
    taken: tracked.reduce((n, d) => n + d.taken, 0),
    expected: tracked.reduce((n, d) => n + d.expected, 0),
    missed: tracked.reduce((n, d) => n + Math.max(0, d.expected - d.taken), 0),
    streak,
    bestStreak: best,
  };
}

export const DAY_NAMES = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

/**
 * Today's plan for one person, for the Today screen:
 * { slots: [{ med, time, index, status }], asNeeded: [{ med, taken }], next }
 * status: 'taken' | 'overdue' (over an hour late) | 'due' (from 30 min before) | 'later'.
 * A medicine with N doses a day has N slots; the first `taken` of them count as taken.
 */
export function todayPlan(state, personId, now = new Date()) {
  const slots = [];
  const asNeeded = [];
  const mins = now.getHours() * 60 + now.getMinutes();
  for (const med of state.meds.filter((m) => m.personId === personId)) {
    const taken = takenToday(state, med.id, now);
    if (!med.dosesPerDay) { asNeeded.push({ med, taken }); continue; }
    if (!dueOn(med, now)) continue;
    const times = [...(med.times || [])].sort();
    for (let i = 0; i < med.dosesPerDay; i++) {
      const time = times[i] || null;
      let status;
      if (i < taken) status = 'taken';
      else if (!time) status = 'due';
      else {
        const [h, m] = time.split(':').map(Number);
        const at = h * 60 + m;
        status = mins > at + 60 ? 'overdue' : mins >= at - 30 ? 'due' : 'later';
      }
      slots.push({ med, time, index: i, status });
    }
  }
  slots.sort((a, b) => (a.time || '00:00').localeCompare(b.time || '00:00') || a.med.name.localeCompare(b.med.name));
  const next = slots.find((x) => x.status !== 'taken') || null;
  return { slots, asNeeded, next };
}

/** Doses of one medicine logged on the day of `now`. */
export function takenToday(state, medId, now = new Date()) {
  const k = dayKey(now);
  return state.doses.filter((d) => d.medId === medId && dayKey(new Date(d.at)) === k).length;
}

export const FEELINGS = [
  { v: 1, emoji: '😣', label: 'Awful' },
  { v: 2, emoji: '🙁', label: 'Not good' },
  { v: 3, emoji: '😐', label: 'Okay' },
  { v: 4, emoji: '🙂', label: 'Good' },
  { v: 5, emoji: '😄', label: 'Great' },
];

const fmtDate = (d) => new Date(d).toLocaleDateString('en-NZ', { day: 'numeric', month: 'short', year: 'numeric' });
const fmtDateTime = (d) => new Date(d).toLocaleString('en-NZ', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });

/** Plain-text side-effect diary for one person, newest first. */
export function diaryText(state, personId, sinceDays = 90, now = new Date()) {
  const person = state.people.find((p) => p.id === personId);
  const since = now.getTime() - sinceDays * DAY;
  const medName = (id) => state.meds.find((m) => m.id === id)?.name;
  const entries = state.diary
    .filter((d) => d.personId === personId && new Date(d.at).getTime() >= since)
    .sort((a, b) => new Date(b.at) - new Date(a.at));
  const lines = [`Side-effect diary: ${person?.name || ''}`, `Last ${sinceDays} days, to ${fmtDate(now)}`, ''];
  if (!entries.length) lines.push('No entries.');
  for (const e of entries) {
    const f = FEELINGS.find((x) => x.v === e.feeling);
    const med = medName(e.medId);
    lines.push(`- ${fmtDateTime(e.at)}: ${f ? f.label : ''}${med ? ` (${med})` : ''}${e.note ? `. ${e.note}` : ''}`);
  }
  return lines.join('\n');
}

/** Plain-text visit summary for one person: medicines, doses missed, supply, diary, questions. */
export function visitSummaryText(state, personId, now = new Date()) {
  const person = state.people.find((p) => p.id === personId);
  const meds = state.meds.filter((m) => m.personId === personId);
  const a = adherence(state, personId, 28, now);
  const lines = [
    `Medicine summary: ${person?.name || ''}`,
    `Made with Pill-AI on ${fmtDate(now)}. Recorded by the patient or carer, not checked by a health professional.`,
    '',
    'MEDICINES',
  ];
  if (!meds.length) lines.push('- None added.');
  for (const m of meds) {
    const r = refillStatus(m, state.doses, now);
    const dose = `${m.unitsPerDose != null && m.unitsPerDose !== 1 ? `${m.unitsPerDose} at a time, ` : ''}${m.dosesPerDay ? `${m.dosesPerDay} time${m.dosesPerDay > 1 ? 's' : ''} a day` : 'as needed'}`;
    const times = `${m.times?.length ? ` at ${m.times.join(', ')}` : ''}${m.days ? ` on ${m.days.map((d) => DAY_NAMES[d]).join(', ')}` : ''}`;
    const supply = r.tracked ? `. About ${r.days} day${r.days === 1 ? '' : 's'} left` : '';
    const repeats = m.repeatsLeft != null ? `. Repeats left: ${m.repeatsLeft}` : '';
    lines.push(`- ${m.name}: ${dose}${times}${supply}${repeats}`);
  }
  lines.push('', 'DOSES IN THE LAST 4 WEEKS');
  if (!a.trackedDays) lines.push('- Not enough doses logged yet.');
  else {
    lines.push(`- All doses taken on ${a.fullDays} of ${a.trackedDays} days`);
    lines.push(`- ${a.taken} of ${a.expected} doses logged, ${a.missed} missed`);
  }
  const diary = state.diary
    .filter((d) => d.personId === personId && new Date(d.at).getTime() >= now.getTime() - 28 * DAY)
    .sort((x, y) => new Date(y.at) - new Date(x.at));
  lines.push('', 'HOW I HAVE BEEN FEELING (LAST 4 WEEKS)');
  if (!diary.length) lines.push('- No diary entries.');
  for (const e of diary.slice(0, 15)) {
    const f = FEELINGS.find((x) => x.v === e.feeling);
    const med = state.meds.find((m) => m.id === e.medId)?.name;
    lines.push(`- ${fmtDate(e.at)}: ${f ? f.label : ''}${med ? ` (${med})` : ''}${e.note ? `. ${e.note}` : ''}`);
  }
  if (diary.length > 15) lines.push(`- and ${diary.length - 15} more`);
  const qs = state.questions.filter((q) => q.personId === personId);
  lines.push('', 'QUESTIONS TO ASK');
  if (!qs.length) lines.push('- None.');
  qs.forEach((q, i) => lines.push(`${i + 1}. ${q.text}`));
  return lines.join('\n');
}

// ---------- scanned pharmacy labels ----------
// The label scanner (when present) writes confirmed labels to localStorage
// "pillai:labelSupply", keyed by lower-cased medicine name:
// { medicine, quantity, unitsPerDose, timesPerDay, repeats, dispensedDate, scannedAt }
// Each label is imported once (by scannedAt) as supply for "Me".

export function importLabelSupply(now = new Date()) {
  let labels;
  try { labels = JSON.parse(localStorage.getItem('pillai:labelSupply')) || {}; } catch { labels = {}; }
  const s = load();
  const done = new Set(s.importedLabels || []);
  let changed = false;
  for (const l of Object.values(labels)) {
    if (!l || !l.medicine || !l.scannedAt || done.has(l.scannedAt)) continue;
    const at = new Date(l.scannedAt);
    const when = Number.isNaN(at.getTime()) ? now : at;
    let med = s.meds.find((m) => m.personId === 'me' && m.name.toLowerCase() === String(l.medicine).trim().toLowerCase());
    if (!med) {
      med = { id: newId(), personId: 'me', orderedAt: null, createdAt: when.toISOString(),
        ...cleanMed({ name: l.medicine, dosesPerDay: l.timesPerDay ?? 0, unitsPerDose: l.unitsPerDose ?? null }, when) };
      s.meds.push(med);
    } else {
      if (l.timesPerDay != null) med.dosesPerDay = toInt(l.timesPerDay, 0, 12, med.dosesPerDay);
      if (l.unitsPerDose != null) med.unitsPerDose = toQty(l.unitsPerDose, 0.25, 20, med.unitsPerDose);
    }
    if (l.quantity != null) {
      // A new pack adds to what is left of the old one.
      const left = supplyLeft(med, s.doses, when) ?? 0;
      med.supply = left + toInt(l.quantity, 0, 10000, 0);
      med.supplyAt = when.toISOString();
      med.orderedAt = null;
    }
    if (l.repeats != null) med.repeatsLeft = toInt(l.repeats, 0, 20, null);
    done.add(l.scannedAt);
    changed = true;
  }
  if (!changed) return s;
  s.importedLabels = [...done].slice(-200);
  return save(s);
}
