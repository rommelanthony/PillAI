// My medicines store: refill countdown, adherence/streaks, caregiver people,
// diary, visit summary, scanned label import, planned reminders.
import { test, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { build } from 'esbuild';
import { fileURLToPath } from 'node:url';

const store = new Map();
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
};

async function bundle(rel, stubs = {}) {
  const entry = fileURLToPath(new URL(rel, import.meta.url));
  const out = await build({
    entryPoints: [entry], bundle: true, write: false, format: 'esm', platform: 'neutral', logLevel: 'silent',
    plugins: [{
      name: 'stub',
      setup(b) {
        for (const [mod, code] of Object.entries(stubs)) {
          b.onResolve({ filter: new RegExp(mod.replace(/[/.]/g, '\\$&') + '$') }, () => ({ path: mod, namespace: 'stub' }));
          b.onLoad({ filter: /.*/, namespace: 'stub' }, (a) => ({ contents: stubs[a.path], loader: 'js' }));
        }
      },
    }],
  });
  return import('data:text/javascript,' + encodeURIComponent(out.outputFiles[0].text));
}

const H = await bundle('../src/health/store.js');
const R = await bundle('../src/health/reminders.js', {
  '../notifications/api': 'export const replaceReminders = async () => {}; export const syncReminders = async () => {}; export const scheduleReminder = async () => {};',
});

beforeEach(() => store.clear());

const at = (y, mo, d, h = 9, mi = 0) => new Date(y, mo - 1, d, h, mi);

test('starts with "Me" and no medicines', () => {
  const s = H.load();
  assert.equal(s.people.length, 1);
  assert.equal(s.people[0].name, 'Me');
  assert.equal(s.activePersonId, 'me');
});

test('refill: supply counts down with logged doses and nudges at lowDays', () => {
  const t0 = at(2026, 12, 1, 8);
  let s = H.addMed({ name: 'Metformin', dosesPerDay: 2, unitsPerDose: 1, supply: 30, lowDays: 7 }, t0);
  const med = s.meds[0];
  let r = H.refillStatus(med, s.doses, t0);
  assert.equal(r.left, 30);
  assert.equal(r.days, 15);
  assert.equal(r.low, false);
  assert.equal(r.runOutDate.getDate(), 16);
  assert.equal(r.nudgeAt.getDate(), 9); // 16 Dec minus 7 days, 9am
  assert.equal(r.nudgeAt.getHours(), 9);
  for (let d = 0; d < 9; d++) { H.logDose(med.id, at(2026, 12, 1 + d, 8)); H.logDose(med.id, at(2026, 12, 1 + d, 20)); }
  s = H.load();
  r = H.refillStatus(s.meds[0], s.doses, at(2026, 12, 9, 21));
  assert.equal(r.left, 12);
  assert.equal(r.days, 6);
  assert.equal(r.low, true);
  assert.equal(r.nudgeAt, null); // nudge time has passed; the banner shows instead
});

test('refill: ordered stops nudging; picked up adds the pack and uses a repeat', () => {
  const t0 = at(2026, 12, 1);
  let s = H.addMed({ name: 'Atorvastatin', dosesPerDay: 1, supply: 10, repeatsLeft: 2 }, t0);
  const id = s.meds[0].id;
  s = H.markOrdered(id, t0);
  assert.equal(H.refillStatus(s.meds[0], s.doses, t0).nudgeAt, null);
  H.logDose(id, at(2026, 12, 1, 20));
  s = H.addSupply(id, 30, at(2026, 12, 2));
  const m = s.meds[0];
  assert.equal(H.supplyLeft(m, s.doses, at(2026, 12, 2)), 39);
  assert.equal(m.repeatsLeft, 1);
  assert.equal(m.orderedAt, null);
});

test('refill: not tracked without a supply or for as-needed medicines', () => {
  let s = H.addMed({ name: 'Paracetamol', dosesPerDay: 0, supply: 20 });
  assert.equal(H.refillStatus(s.meds[0], s.doses).tracked, false);
  s = H.addMed({ name: 'Cetirizine', dosesPerDay: 1 });
  assert.equal(H.refillStatus(s.meds[1], s.doses).tracked, false);
});

test('updateMed keeps the count when supply is unchanged and restarts it when changed', () => {
  const t0 = at(2026, 12, 1);
  let s = H.addMed({ name: 'Losec', dosesPerDay: 1, supply: 28 }, t0);
  const id = s.meds[0].id;
  H.logDose(id, at(2026, 12, 1, 9));
  H.logDose(id, at(2026, 12, 2, 9));
  s = H.updateMed(id, { supply: 26, lowDays: 5 }, at(2026, 12, 3));
  assert.equal(s.meds[0].supply, 28);
  assert.equal(s.meds[0].lowDays, 5);
  s = H.updateMed(id, { supply: 50 }, at(2026, 12, 3));
  assert.equal(H.supplyLeft(s.meds[0], s.doses, at(2026, 12, 3)), 50);
  s = H.updateMed(id, { supply: '' }, at(2026, 12, 3));
  assert.equal(s.meds[0].supply, null);
});

test('adherence: full, partial and missed days, streak and best streak', () => {
  const now = at(2026, 12, 10, 12);
  let s = H.addMed({ name: 'A', dosesPerDay: 2 }, at(2026, 12, 1, 7));
  const id = s.meds[0].id;
  // 1-4 full, 5 one dose, 6 none, 7-9 full, today (10) one dose so far
  for (const d of [1, 2, 3, 4, 7, 8, 9]) { H.logDose(id, at(2026, 12, d, 8)); H.logDose(id, at(2026, 12, d, 20)); }
  H.logDose(id, at(2026, 12, 5, 8));
  H.logDose(id, at(2026, 12, 10, 8));
  s = H.load();
  const a = H.adherence(s, 'me', 28, now);
  assert.equal(a.days.length, 28);
  assert.equal(a.trackedDays, 9);   // 1-9 (today is not counted until complete)
  assert.equal(a.fullDays, 7);
  assert.equal(a.missed, 3);
  assert.equal(a.streak, 3);
  assert.equal(a.bestStreak, 4);
  assert.equal(a.days.at(-1).status, 'today');
  assert.equal(a.days.find((d) => d.key === '2026-12-05').status, 'part');
  assert.equal(a.days.find((d) => d.key === '2026-12-06').status, 'none');
  assert.equal(a.days.find((d) => d.key === '2026-11-30').status, 'empty');
  // Completing today extends the streak.
  H.logDose(id, at(2026, 12, 10, 20));
  assert.equal(H.adherence(H.load(), 'me', 28, at(2026, 12, 10, 21)).streak, 4);
});

test('caregiver: each person has their own medicines; removing a person removes their data', () => {
  H.addMed({ name: 'Me med', dosesPerDay: 1 });
  let s = H.addPerson('Mum');
  const mum = s.people.find((p) => p.name === 'Mum');
  assert.equal(s.activePersonId, mum.id);
  s = H.addMed({ name: 'Warfarin', dosesPerDay: 1, supply: 30 });
  const w = s.meds.find((m) => m.name === 'Warfarin');
  assert.equal(w.personId, mum.id);
  H.logDose(w.id);
  H.addDiary({ personId: mum.id, feeling: 2, note: 'bruising' });
  H.addQuestion(mum.id, 'INR check?');
  s = H.load();
  assert.equal(H.adherence(s, 'me', 28).taken, 0);
  s = H.removePerson('me');
  assert.equal(s.people.length, 2, 'Me cannot be removed');
  s = H.removePerson(mum.id);
  assert.equal(s.people.length, 1);
  assert.equal(s.activePersonId, 'me');
  assert.deepEqual([s.meds.length, s.doses.length, s.diary.length, s.questions.length], [1, 0, 0, 0]);
});

test('Meds Taken button logs by name and creates the medicine for Me once', () => {
  H.logDoseByName('Amoxicillin', 3);
  H.logDoseByName('amoxicillin', 3);
  const s = H.load();
  assert.equal(s.meds.length, 1);
  assert.equal(s.meds[0].dosesPerDay, 3);
  assert.equal(s.doses.length, 2);
});

test('diary text and visit summary', () => {
  const now = at(2026, 12, 13, 10);
  let s = H.addMed({ name: 'Sertraline', dosesPerDay: 1, supply: 20, repeatsLeft: 1 }, at(2026, 12, 1));
  const id = s.meds[0].id;
  H.addDiary({ medId: id, feeling: 2, note: 'Nausea in the morning' }, at(2026, 12, 12, 8));
  H.addQuestion('me', 'Should I take it with food?');
  s = H.load();
  const d = H.diaryText(s, 'me', 90, now);
  assert.match(d, /Not good \(Sertraline\)\. Nausea in the morning/);
  const v = H.visitSummaryText(s, 'me', now);
  assert.match(v, /Sertraline: 1 time a day/);
  assert.match(v, /Repeats left: 1/);
  assert.match(v, /1\. Should I take it with food\?/);
  assert.match(v, /not checked by a health professional/);
});

test('imports scanned pharmacy labels once', () => {
  store.set('pillai:labelSupply', JSON.stringify({
    metformin: { medicine: 'Metformin', quantity: 60, unitsPerDose: 1, timesPerDay: 2, repeats: 2, dispensedDate: '2026-12-10', scannedAt: '2026-12-10T01:00:00.000Z' },
  }));
  let s = H.importLabelSupply(at(2026, 12, 10, 15));
  assert.equal(s.meds.length, 1);
  assert.equal(s.meds[0].supply, 60);
  assert.equal(s.meds[0].dosesPerDay, 2);
  assert.equal(s.meds[0].repeatsLeft, 2);
  s = H.importLabelSupply(at(2026, 12, 11));
  assert.equal(s.meds[0].supply, 60, 'not imported twice');
});

test('planned reminders: no medicine names, carer name shown, refill nudge', () => {
  const now = at(2026, 12, 1, 7);
  H.addPerson('Dad');
  const s = H.addMed({ name: 'Digoxin', dosesPerDay: 1, times: ['08:00'], supply: 10, lowDays: 3 }, now);
  const { doses, refills } = R.plannedReminders(s, now);
  assert.equal(doses.length, 7);
  assert.equal(doses[0].title, '🕒 Medicine time for Dad');
  assert.equal(refills.length, 1);
  assert.equal(new Date(refills[0].sendAt).getDate(), 8); // runs out 11 Dec, 3 days before
  for (const r of [...doses, ...refills]) {
    assert.doesNotMatch(r.title + r.body, /digoxin/i);
    assert.match(r.tag, /^(hmed|refill):/);
  }
});

test('half tablets count down at half speed', () => {
  const t0 = at(2026, 12, 1, 7);
  let s = H.addMed({ name: 'Warfarin', dosesPerDay: 1, unitsPerDose: 0.5, supply: 30 }, t0);
  const id = s.meds[0].id;
  H.logDose(id, at(2026, 12, 1, 18));
  H.logDose(id, at(2026, 12, 2, 18));
  s = H.load();
  const r = H.refillStatus(s.meds[0], s.doses, at(2026, 12, 3));
  assert.equal(r.left, 29);
  assert.equal(r.days, 58);
  s = H.updateMed(id, { supply: 29 }, at(2026, 12, 3));
  assert.equal(s.meds[0].supply, 30, 'unchanged count is kept');
});

test('label with a half tablet keeps 0.5; label without tablets each time shows no countdown', () => {
  store.set('pillai:labelSupply', JSON.stringify({
    warfarin: { medicine: 'Warfarin', quantity: 50, unitsPerDose: 0.5, timesPerDay: 1, repeats: null, dispensedDate: null, scannedAt: '2026-12-10T01:00:00.000Z' },
    cilazapril: { medicine: 'Cilazapril', quantity: 90, unitsPerDose: null, timesPerDay: 1, repeats: 1, dispensedDate: null, scannedAt: '2026-12-10T01:05:00.000Z' },
  }));
  let s = H.importLabelSupply(at(2026, 12, 10, 15));
  const w = s.meds.find((m) => m.name === 'Warfarin');
  const c = s.meds.find((m) => m.name === 'Cilazapril');
  assert.equal(w.unitsPerDose, 0.5);
  assert.equal(H.refillStatus(w, s.doses, at(2026, 12, 10, 15)).days, 100);
  assert.equal(c.unitsPerDose, null);
  assert.equal(c.supply, 90);
  assert.equal(H.refillStatus(c, s.doses, at(2026, 12, 10, 15)).tracked, false);
  // Once the user enters it, the countdown starts.
  s = H.updateMed(c.id, { unitsPerDose: 1 }, at(2026, 12, 11));
  assert.equal(H.refillStatus(s.meds.find((m) => m.id === c.id), s.doses, at(2026, 12, 11)).days, 90);
});

test('weekly schedule: only due days count, refill stretches, reminders skip other days', () => {
  // Tue 1 Dec 2026. Methotrexate-style: once a week on Tuesday.
  const t0 = at(2026, 12, 1, 7);
  let s = H.addMed({ name: 'Weekly', dosesPerDay: 1, unitsPerDose: 1, times: ['08:00'], days: [2], supply: 4 }, t0);
  const med = s.meds[0];
  assert.deepEqual(med.days, [2]);
  assert.equal(H.dueOn(med, at(2026, 12, 1)), true);
  assert.equal(H.dueOn(med, at(2026, 12, 2)), false);
  // 4 tablets at 1 a week = about 28 days, not 4.
  assert.equal(H.refillStatus(med, s.doses, t0).days, 28);
  const reminders = R.plannedReminders(s, t0).doses;
  assert.equal(reminders.length, 1, 'one Tuesday in the next 7 days');
  assert.equal(reminders[0].action, R.DOSE_ACTIONS);
  // Every day picked = null (every day); none picked also = every day.
  s = H.updateMed(med.id, { days: [0, 1, 2, 3, 4, 5, 6] }, t0);
  assert.equal(s.meds[0].days, null);
});

test('today plan: slots by time, taken first, due/overdue/later, as-needed apart', () => {
  const now = at(2026, 12, 1, 13, 0);
  H.addMed({ name: 'Metformin', dosesPerDay: 2, times: ['20:00', '08:00'] }, at(2026, 11, 1));
  H.addMed({ name: 'Cilazapril', dosesPerDay: 1, times: ['12:45'] }, at(2026, 11, 1));
  H.addMed({ name: 'Paracetamol', dosesPerDay: 0 }, at(2026, 11, 1));
  H.addMed({ name: 'Weekly', dosesPerDay: 1, times: ['09:00'], days: [5] }, at(2026, 11, 1)); // Friday only
  let s = H.load();
  const met = s.meds.find((m) => m.name === 'Metformin');
  s = H.logDose(met.id, at(2026, 12, 1, 8, 5));
  const p = H.todayPlan(s, 'me', now);
  assert.deepEqual(p.slots.map((x) => [x.time, x.med.name, x.status]), [
    ['08:00', 'Metformin', 'taken'],
    ['12:45', 'Cilazapril', 'due'],
    ['20:00', 'Metformin', 'later'],
  ]);
  assert.equal(p.next.med.name, 'Cilazapril');
  assert.deepEqual(p.asNeeded.map((x) => x.med.name), ['Paracetamol']);
  const late = H.todayPlan(s, 'me', at(2026, 12, 1, 14, 0));
  assert.equal(late.slots[1].status, 'overdue');
});

test('pharmacy link: https only, phone digits only, clears when empty', () => {
  assert.deepEqual(H.cleanPharmacy({ name: ' Unichem ', phone: '09-123 4567<b>', url: 'javascript:alert(1)' }), { name: 'Unichem', phone: '09123 4567', url: '' });
  assert.equal(H.cleanPharmacy({ url: 'managemyhealth.co.nz/' }).url, 'https://managemyhealth.co.nz/');
  assert.equal(H.cleanPharmacy({ url: 'http://example.com' }), null, 'plain http is dropped');
  assert.equal(H.cleanPharmacy({ name: '', phone: '', url: '' }), null);
  const s = H.setPharmacy('me', { name: 'Life Pharmacy', phone: '0800 000 000' });
  assert.equal(s.people[0].pharmacy.name, 'Life Pharmacy');
});
