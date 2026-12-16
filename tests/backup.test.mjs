// Backup, restore and caregiver share for My medicines.
import test from 'node:test';
import assert from 'node:assert/strict';

globalThis.localStorage ??= (() => {
  const m = new Map();
  return {
    getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k),
    key: (i) => [...m.keys()][i] ?? null, get length() { return m.size; }, clear: () => m.clear(),
  };
})();

const H = await import('../src/health/store.js');
const B = await import('../src/health/backup.js');

function sample() {
  localStorage.clear();
  H.save(H.load());
  H.addPerson('Mum');
  let s = H.load();
  const mum = s.people.find((p) => p.name === 'Mum');
  H.addMed({ name: 'Metformin', dosesPerDay: 2, times: ['08:00', '20:00'], personId: 'me' });
  H.addMed({ name: 'Cilazapril', dosesPerDay: 1, times: ['08:00'], personId: mum.id });
  s = H.load();
  H.logDose(s.meds.find((m) => m.name === 'Cilazapril').id);
  H.addDiary({ personId: mum.id, feeling: 2, note: 'dizzy' });
  return { s: H.load(), mum };
}

test('full backup round-trips without a password', async () => {
  const { s } = sample();
  const text = await B.makeBackup(s);
  assert.equal(B.peekBackup(text).encrypted, false);
  const data = await B.readBackup(text);
  const back = B.applyBackup(H.load(), data);
  assert.deepEqual(back.meds, s.meds);
  assert.deepEqual(back.people, s.people);
});

test('encrypted backup needs the right password and hides the contents', async () => {
  const { s } = sample();
  const text = await B.makeBackup(s, { password: 'correct horse' });
  assert.ok(!text.includes('Metformin'), 'medicine names are not readable in the file');
  assert.equal(B.peekBackup(text).encrypted, true);
  await assert.rejects(B.readBackup(text), (e) => e.code === 'needs_password');
  await assert.rejects(B.readBackup(text, 'wrong one'), (e) => e.code === 'wrong_password');
  const data = await B.readBackup(text, 'correct horse');
  assert.equal(data.state.meds.length, 2);
});

test('one-person share adds a new person and never touches existing ones', async () => {
  const { s, mum } = sample();
  const text = await B.makeBackup(s, { personId: mum.id, password: 'secret1' });
  const data = await B.readBackup(text, 'secret1');
  assert.equal(data.scope, 'person');
  assert.equal(data.state.meds.length, 1);
  assert.equal(data.state.diary.length, 1);
  // Importing on a phone that already has a "Mum": named "Mum 2", fresh ids.
  const next = B.applyBackup(s, data);
  assert.equal(next.people.length, 3);
  const added = next.people.find((p) => p.id === next.activePersonId);
  assert.equal(added.name, 'Mum 2');
  assert.equal(added.self, false);
  const med = next.meds.find((m) => m.personId === added.id);
  assert.equal(med.name, 'Cilazapril');
  assert.notEqual(med.id, data.state.meds[0].id);
  assert.equal(next.doses.filter((d) => d.medId === med.id).length, 1);
  assert.deepEqual(next.meds.filter((m) => m.personId !== added.id), s.meds);
});

test("sharing 'Me' arrives as a named person, not as this phone's Me", async () => {
  const { s } = sample();
  const data = await B.readBackup(await B.makeBackup(s, { personId: 'me' }));
  const next = B.applyBackup({ ...s, people: [{ id: 'me', name: 'Me', self: true }], meds: [], doses: [], diary: [], questions: [] }, data, { name: 'Dad' });
  assert.deepEqual(next.people.map((p) => p.name), ['Me', 'Dad']);
  assert.equal(next.people.filter((p) => p.self).length, 1);
});

test('rejects other files and damaged backups', async () => {
  assert.throws(() => B.peekBackup('hello'), (e) => e.code === 'not_backup');
  assert.throws(() => B.peekBackup('{"format":"other"}'), (e) => e.code === 'not_backup');
  const bad = JSON.stringify({ format: 'pill-ai-backup', v: 1, encrypted: false, data: { scope: 'all', state: { people: 'x' } } });
  await assert.rejects(B.readBackup(bad), (e) => e.code === 'damaged');
});

test('delete-all finds every Pill-AI key and nothing else', () => {
  localStorage.clear();
  for (const k of ['pillai:health', 'pillai:reminders', 'pillai.language', 'doseSchedule', 'someOtherApp']) localStorage.setItem(k, '1');
  assert.deepEqual(B.pillAiKeys().sort(), ['doseSchedule', 'pillai.language', 'pillai:health', 'pillai:reminders']);
});
