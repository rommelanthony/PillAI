// src/health/backup.js
//
// Backup, restore and caregiver hand-over for "My medicines", with no server.
//
// - Backup: the whole store, saved as a file the user keeps (Drive, email,
//   Files). Restore it on a new phone.
// - Share one person: a caregiver exports one person's medicines and imports
//   them on a second phone, where they are added as a new person.
//
// A password is optional but encouraged: with one, the file is encrypted on
// the phone (AES-GCM, key from PBKDF2-SHA256) and is unreadable without it.
// Nothing here talks to a network.

import * as H from './store.js';

const FORMAT = 'pill-ai-backup';
const VERSION = 1;
const ITERATIONS = 250_000;
const enc = new TextEncoder();
const dec = new TextDecoder();

const b64 = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf)));
const unb64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));

async function keyFrom(password, salt) {
  const base = await crypto.subtle.importKey('raw', enc.encode(password), 'PBKDF2', false, ['deriveKey']);
  return crypto.subtle.deriveKey(
    { name: 'PBKDF2', salt, iterations: ITERATIONS, hash: 'SHA-256' },
    base,
    { name: 'AES-GCM', length: 256 },
    false,
    ['encrypt', 'decrypt'],
  );
}

/** Pure: the part of the store to back up. personId = one person only (caregiver share). */
export function backupData(state, personId = null) {
  if (!personId) {
    const { v, activePersonId, people, meds, doses, diary, questions } = state;
    return { scope: 'all', state: { v, activePersonId, people, meds, doses, diary, questions } };
  }
  const mine = (x) => x.personId === personId;
  const person = state.people.find((p) => p.id === personId);
  if (!person) throw new Error('No such person');
  return {
    scope: 'person',
    state: {
      people: [person],
      meds: state.meds.filter(mine),
      doses: state.doses.filter(mine),
      diary: state.diary.filter(mine),
      questions: state.questions.filter(mine),
    },
  };
}

/** Make the file text. With a password, the data is encrypted. */
export async function makeBackup(state, { personId = null, password = '', now = new Date() } = {}) {
  const data = backupData(state, personId);
  const head = { format: FORMAT, v: VERSION, createdAt: now.toISOString(), scope: data.scope };
  if (!password) return JSON.stringify({ ...head, encrypted: false, data }, null, 1);
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const key = await keyFrom(password, salt);
  const ct = await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, key, enc.encode(JSON.stringify(data)));
  return JSON.stringify({ ...head, encrypted: true, kdf: { name: 'PBKDF2-SHA256', iterations: ITERATIONS, salt: b64(salt) }, iv: b64(iv), data: b64(ct) });
}

export class BackupError extends Error {
  constructor(code, message) { super(message); this.code = code; }
}

/** Is this file encrypted? Throws BackupError('not_backup') for other files. */
export function peekBackup(text) {
  let f;
  try { f = JSON.parse(text); } catch { throw new BackupError('not_backup', 'This is not a Pill-AI backup file.'); }
  if (!f || f.format !== FORMAT) throw new BackupError('not_backup', 'This is not a Pill-AI backup file.');
  if (f.v > VERSION) throw new BackupError('too_new', 'This backup is from a newer Pill-AI. Update the app first.');
  return { encrypted: !!f.encrypted, scope: f.scope, createdAt: f.createdAt };
}

const isArr = Array.isArray;
function validate(data) {
  const s = data?.state;
  const ok = s && isArr(s.people) && isArr(s.meds) && isArr(s.doses) && isArr(s.diary) && isArr(s.questions)
    && s.people.every((p) => p && typeof p.id === 'string' && typeof p.name === 'string')
    && s.meds.every((m) => m && typeof m.id === 'string' && typeof m.name === 'string');
  if (!ok || !['all', 'person'].includes(data.scope)) throw new BackupError('damaged', 'This backup file is damaged.');
  return data;
}

/** Read a backup file. Returns { scope, state }. */
export async function readBackup(text, password = '') {
  peekBackup(text);
  const f = JSON.parse(text);
  if (!f.encrypted) return validate(f.data);
  if (!password) throw new BackupError('needs_password', 'This backup has a password.');
  try {
    const key = await keyFrom(password, unb64(f.kdf.salt));
    const pt = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: unb64(f.iv) }, key, unb64(f.data));
    return validate(JSON.parse(dec.decode(pt)));
  } catch (e) {
    if (e instanceof BackupError) throw e;
    throw new BackupError('wrong_password', 'Wrong password, or the file is damaged.');
  }
}

/**
 * Pure: the store after importing. A full backup replaces everything. A
 * one-person file is added as new people with fresh ids, so it never
 * overwrites anyone already on this phone; "Me" on the other phone arrives as
 * a named person (e.g. "Mum"), never as this phone's "Me".
 */
export function applyBackup(current, data, { name } = {}) {
  if (data.scope === 'all') {
    const s = { ...current, ...data.state };
    if (!s.people.some((p) => p.id === s.activePersonId)) s.activePersonId = s.people[0]?.id || 'me';
    return s;
  }
  const s = { ...current, people: [...current.people], meds: [...current.meds], doses: [...current.doses], diary: [...current.diary], questions: [...current.questions] };
  const pid = new Map();
  const mid = new Map();
  for (const p of data.state.people) {
    const id = H.newId();
    pid.set(p.id, id);
    const base = (name || (p.self ? 'Shared' : p.name)).trim().slice(0, 40) || 'Shared';
    let label = base;
    for (let i = 2; s.people.some((x) => x.name.toLowerCase() === label.toLowerCase()); i++) label = `${base} ${i}`;
    s.people.push({ id, name: label, self: false });
  }
  for (const m of data.state.meds) {
    const id = H.newId();
    mid.set(m.id, id);
    s.meds.push({ ...m, id, personId: pid.get(m.personId) });
  }
  const remap = (x) => ({ ...x, id: H.newId(), personId: pid.get(x.personId), ...(x.medId ? { medId: mid.get(x.medId) || null } : {}) });
  s.doses.push(...data.state.doses.filter((d) => mid.has(d.medId)).map(remap));
  s.diary.push(...data.state.diary.map(remap));
  s.questions.push(...data.state.questions.map(remap));
  s.activePersonId = pid.values().next().value || s.activePersonId;
  return s;
}

export const backupFilename = (scope, name, now = new Date()) => {
  const day = now.toISOString().slice(0, 10);
  const who = scope === 'person' ? `-${String(name).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'person'}` : '';
  return `pill-ai-backup${who}-${day}.json`;
};

/** Every key Pill-AI keeps on this phone, for "Delete all my data". */
export function pillAiKeys(storage = localStorage) {
  const legacy = ['doseSchedule', 'nextDoseTime', 'activeReminder', 'takenTimestamps', 'medsTaken', 'overdueMap', 'lastCheerMilestone'];
  const keys = [];
  for (let i = 0; i < storage.length; i++) {
    const k = storage.key(i);
    if (k && (k.startsWith('pillai:') || k.startsWith('pillai.') || legacy.includes(k))) keys.push(k);
  }
  return keys;
}
