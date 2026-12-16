// src/notifications/api.js
//
// Medicine reminders that stay on the phone. Nothing about a reminder (the
// medicine, the times, a device token) is sent to any server.
//
// - Installed app (Capacitor, iOS/Android): the OS schedules each reminder with
//   the Local Notifications plugin, so it fires even when Pill-AI is closed or
//   offline.
// - Web / home-screen PWA: browsers cannot schedule a notification for later,
//   so reminders fire only while Pill-AI is open (a timer shows them through
//   the service worker). The Track tab says so.
//
// The full list of wanted reminders is kept in localStorage. iOS allows at most
// 64 pending local notifications per app, so only the next WINDOW are handed to
// the OS, and syncReminders() tops the window up whenever the app opens or a
// dose is marked taken.
//
// Previously this file posted to /api/scheduleReminder, which stored the
// medicine name, the dose time and the push token in Firestore and a cloud job
// sent the push.

import { Capacitor } from '@capacitor/core';
import { LocalNotifications } from '@capacitor/local-notifications';

const KEY = 'pillai:reminders';   // [{ tag, title, body, at }]
const WINDOW = 60;                 // under the iOS limit of 64, with room to spare

export const isNativeApp = () => Capacitor.isNativePlatform();

function load() {
  try { return JSON.parse(localStorage.getItem(KEY)) || []; } catch { return []; }
}
function save(list) {
  localStorage.setItem(KEY, JSON.stringify(list));
}

// Local notification ids must be 32-bit integers: derive one from the tag.
export function idForTag(tag) {
  let h = 0;
  for (let i = 0; i < tag.length; i++) h = (Math.imul(31, h) + tag.charCodeAt(i)) | 0;
  return Math.abs(h) || 1;
}

/** Ask for permission to show reminders. Returns true when allowed. */
export async function ensureReminderPermission() {
  if (isNativeApp()) {
    let p = await LocalNotifications.checkPermissions();
    if (p.display !== 'granted') p = await LocalNotifications.requestPermissions();
    return p.display === 'granted';
  }
  if (!('Notification' in window)) return false;
  if (Notification.permission === 'granted') return true;
  if (Notification.permission === 'denied') return false;
  return (await Notification.requestPermission()) === 'granted';
}

/** Add one reminder: { title, body, sendAt (ISO), tag }. Call syncReminders() after a batch. */
export async function scheduleReminder({ title, body, sendAt, tag, action }) {
  if (!tag || !sendAt) throw new Error('scheduleReminder needs tag and sendAt');
  const list = load().filter((r) => r.tag !== tag);
  list.push({ tag, title, body, at: new Date(sendAt).toISOString(), ...(action ? { action } : {}) });
  save(list);
  return { success: true, tag };
}

/** Cancel every reminder for one dose (main and nudge): tags "dose:<ISO>:*". */
export async function cancelReminder({ timestamp }) {
  const prefix = `dose:${new Date(timestamp).toISOString()}:`;
  const list = load();
  const gone = list.filter((r) => r.tag.startsWith(prefix));
  save(list.filter((r) => !r.tag.startsWith(prefix)));
  await cancelScheduled(gone.map((r) => r.tag));
  return { success: true, cancelled: gone.length };
}

/**
 * Replace every reminder whose tag starts with `prefix` by `reminders`
 * ([{ title, body, sendAt, tag }]). Used by My medicines (tags "hmed:" and
 * "refill:") so it never touches the single-medicine reminder's "dose:" tags.
 * Call syncReminders() afterwards.
 */
export async function replaceReminders(prefix, reminders) {
  const list = load();
  const keep = list.filter((r) => !r.tag.startsWith(prefix));
  const gone = list.filter((r) => r.tag.startsWith(prefix)).map((r) => r.tag);
  const next = reminders.map((r) => ({ tag: r.tag, title: r.title, body: r.body, at: new Date(r.sendAt).toISOString(), ...(r.action ? { action: r.action } : {}) }));
  const nextTags = new Set(next.map((r) => r.tag));
  save([...keep, ...next]);
  await cancelScheduled(gone.filter((t) => !nextTags.has(t)));
  return { success: true, scheduled: next.length };
}

/** Cancel only the reminders whose tag starts with `prefix`. */
export async function cancelRemindersByPrefix(prefix) {
  return replaceReminders(prefix, []);
}

/** Cancel everything Pill-AI has scheduled. */
export async function cancelAllReminders() {
  const list = load();
  save([]);
  await cancelScheduled(list.map((r) => r.tag));
  if (isNativeApp()) {
    // Also anything left from an earlier list.
    const { notifications } = await LocalNotifications.getPending();
    if (notifications.length) await LocalNotifications.cancel({ notifications: notifications.map((n) => ({ id: n.id })) });
  }
  return { success: true, cancelled: list.length };
}

async function cancelScheduled(tags) {
  clearWebTimers(tags);
  if (isNativeApp() && tags.length) {
    await LocalNotifications.cancel({ notifications: tags.map((t) => ({ id: idForTag(t) })) });
  }
}

/**
 * Hand the next WINDOW reminders to the OS (installed app), or set timers for
 * the ones due while the page is open (web). Safe to call any time.
 */
export async function syncReminders() {
  const now = Date.now();
  const list = load().filter((r) => new Date(r.at).getTime() > now - 60_000);
  save(list); // past reminders drop off
  const next = [...list].sort((a, b) => new Date(a.at) - new Date(b.at)).slice(0, WINDOW);

  if (isNativeApp()) {
    const allowed = (await LocalNotifications.checkPermissions()).display === 'granted';
    if (!allowed) return { scheduled: 0, permission: false };
    const wanted = new Set(next.map((r) => idForTag(r.tag)));
    const { notifications: pending } = await LocalNotifications.getPending();
    const pendingIds = new Set(pending.map((n) => n.id));
    const stale = pending.filter((n) => !wanted.has(n.id));
    if (stale.length) await LocalNotifications.cancel({ notifications: stale.map((n) => ({ id: n.id })) });
    const add = next.filter((r) => !pendingIds.has(idForTag(r.tag)) && new Date(r.at).getTime() > now);
    if (add.length) {
      await LocalNotifications.schedule({
        notifications: add.map((r) => ({
          id: idForTag(r.tag),
          title: r.title,
          body: r.body,
          schedule: { at: new Date(r.at), allowWhileIdle: true },
          extra: { tag: r.tag },
          ...(r.action ? { actionTypeId: r.action } : {}),
        })),
      });
    }
    return { scheduled: next.length, permission: true };
  }

  // Web: only what is due in the next 24 h, while this page stays open.
  for (const r of next) {
    const ms = new Date(r.at).getTime() - now;
    if (ms > 0 && ms < 24 * 3600 * 1000 && !webTimers.has(r.tag)) {
      webTimers.set(r.tag, setTimeout(() => showWebNotification(r), ms));
    }
  }
  return { scheduled: next.length, permission: typeof Notification !== 'undefined' && Notification.permission === 'granted' };
}

const webTimers = new Map();
function clearWebTimers(tags) {
  for (const t of tags) {
    clearTimeout(webTimers.get(t));
    webTimers.delete(t);
  }
}

async function showWebNotification(r) {
  webTimers.delete(r.tag);
  try {
    if (typeof Notification !== 'undefined' && Notification.permission === 'granted') {
      const reg = await navigator.serviceWorker?.getRegistration();
      if (reg) await reg.showNotification(r.title, { body: r.body, tag: r.tag, data: { tag: r.tag } });
      else new Notification(r.title, { body: r.body, tag: r.tag });
    }
  } catch (e) {
    console.warn('[reminders] could not show notification', e);
  }
  // Also tell the page, so it shows its in-app toast (even without permission).
  window.dispatchEvent(new CustomEvent('pillai:reminder', { detail: r }));
}

/**
 * Buttons on dose reminders (installed app): "Taken" and "Snooze 10 min".
 * The labels never name the medicine. Safe to call more than once.
 */
export async function registerReminderActions(typeId) {
  if (!isNativeApp()) return;
  try {
    await LocalNotifications.registerActionTypes({
      types: [{ id: typeId, actions: [{ id: 'taken', title: '✅ Taken' }, { id: 'snooze', title: 'Snooze 10 min' }] }],
    });
  } catch (e) {
    console.warn('[reminders] could not add reminder buttons', e);
  }
}

/**
 * Run cb(tag, actionId) when the user taps a reminder in the installed app.
 * actionId is 'tap' for the reminder itself, or a button id. Returns an unsubscribe.
 */
export function onReminderTap(cb) {
  if (!isNativeApp()) return () => {};
  const h = LocalNotifications.addListener('localNotificationActionPerformed', (a) => cb(a?.notification?.extra?.tag, a?.actionId));
  return () => { h.then((x) => x.remove()).catch(() => {}); };
}
