// src/health/reminders.js
//
// Local reminders for "My medicines": dose times for each person's medicines
// (caregiver mode) and a nudge to order a repeat before a medicine runs out.
// They use the same phone-local scheduler as the single-medicine reminder
// (notifications/api.js) with their own tag prefixes, so neither replaces the
// other.
//
// Reminder text never names the medicine: it can show on a locked screen.

import { replaceReminders, syncReminders, scheduleReminder } from '../notifications/api';
import { load, refillStatus, dueOn, logDose } from './store';
import { healthStrings } from '../i18n/health.js';
import { currentLanguage } from '../i18n/lang.js';

const DAYS_AHEAD = 7;
export const DOSE_ACTIONS = 'PILLAI_DOSE'; // notification buttons: Taken, Snooze 10 min
const SNOOZE_MIN = 10;

/** Pure: the reminders wanted now for this state. Exported for tests. */
export function plannedReminders(state, now = new Date(), language = currentLanguage()) {
  const tr = healthStrings(language);
  const doses = [];
  const refills = [];
  const nameOf = (id) => state.people.find((p) => p.id === id);
  for (const med of state.meds) {
    const person = nameOf(med.personId);
    if (!person) continue;
    const who = person.self ? null : person.name;
    for (let d = 0; d < DAYS_AHEAD; d++) {
      for (const t of med.times || []) {
        const [h, m] = t.split(':').map(Number);
        const at = new Date(now);
        at.setDate(at.getDate() + d);
        at.setHours(h, m, 0, 0);
        if (at <= now || !dueOn(med, at)) continue;
        const iso = at.toISOString();
        doses.push({
          tag: `hmed:${med.id}:${iso}`,
          title: `🕒 ${tr('doseTitle', who)}`,
          body: tr('doseBody'),
          sendAt: iso,
          action: DOSE_ACTIONS,
        });
      }
    }
    const r = refillStatus(med, state.doses, now);
    if (r.tracked && r.nudgeAt) {
      const iso = r.nudgeAt.toISOString();
      refills.push({
        tag: `refill:${med.id}:${iso}`,
        title: `💊 ${tr('refillTitle', who)}`,
        body: tr('refillBody', med.lowDays),
        sendAt: iso,
      });
    }
  }
  return { doses, refills };
}

/** Reschedule every My medicines reminder from the saved state. Safe to call any time. */
export async function syncHealthReminders() {
  try {
    const { doses, refills } = plannedReminders(load());
    await replaceReminders('hmed:', doses);
    await replaceReminders('refill:', refills);
    await syncReminders();
  } catch (e) {
    console.warn('[health] could not sync reminders', e);
  }
}

/**
 * A button on a dose reminder was pressed (installed app). "taken" logs the
 * dose for that medicine; "snooze" reminds again in 10 minutes with the same
 * private text. Returns true when handled.
 */
export async function handleDoseAction(tag, actionId, now = new Date()) {
  const base = String(tag || '').replace(/^snooze:/, '');
  if (!base.startsWith('hmed:')) return false;
  const medId = base.split(':')[1];
  if (actionId === 'taken') {
    const s = load();
    if (!s.meds.some((m) => m.id === medId)) return false;
    logDose(medId, now);
    window.dispatchEvent(new CustomEvent('pillai:health'));
    await syncHealthReminders();
    return true;
  }
  if (actionId === 'snooze') {
    const at = new Date(now.getTime() + SNOOZE_MIN * 60_000);
    const s = load();
    const med = s.meds.find((m) => m.id === medId);
    const person = med && s.people.find((p) => p.id === med.personId);
    await scheduleReminder({
      tag: `snooze:${base}`,
      title: `🕒 ${healthStrings(currentLanguage())('doseTitle', person && !person.self ? person.name : null)}`,
      body: healthStrings(currentLanguage())('doseBody'),
      sendAt: at.toISOString(),
      action: DOSE_ACTIONS,
    });
    await syncReminders();
    return true;
  }
  return false;
}
