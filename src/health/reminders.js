// src/health/reminders.js
//
// Local reminders for "My medicines": dose times for each person's medicines
// (caregiver mode) and a nudge to order a repeat before a medicine runs out.
// They use the same phone-local scheduler as the single-medicine reminder
// (notifications/api.js) with their own tag prefixes, so neither replaces the
// other.
//
// Reminder text never names the medicine: it can show on a locked screen.

import { replaceReminders, syncReminders } from '../notifications/api';
import { load, refillStatus } from './store';

const DAYS_AHEAD = 7;

/** Pure: the reminders wanted now for this state. Exported for tests. */
export function plannedReminders(state, now = new Date()) {
  const doses = [];
  const refills = [];
  const nameOf = (id) => state.people.find((p) => p.id === id);
  for (const med of state.meds) {
    const person = nameOf(med.personId);
    if (!person) continue;
    const who = person.self ? '' : ` for ${person.name}`;
    for (let d = 0; d < DAYS_AHEAD; d++) {
      for (const t of med.times || []) {
        const [h, m] = t.split(':').map(Number);
        const at = new Date(now);
        at.setDate(at.getDate() + d);
        at.setHours(h, m, 0, 0);
        if (at <= now) continue;
        const iso = at.toISOString();
        doses.push({
          tag: `hmed:${med.id}:${iso}`,
          title: `🕒 Medicine time${who}`,
          body: 'Open Pill-AI to see which medicine, and tick it off when taken.',
          sendAt: iso,
        });
      }
    }
    const r = refillStatus(med, state.doses, now);
    if (r.tracked && r.nudgeAt) {
      const iso = r.nudgeAt.toISOString();
      refills.push({
        tag: `refill:${med.id}:${iso}`,
        title: `💊 Time to order a repeat${who}`,
        body: `A medicine has about ${med.lowDays} days left. Open Pill-AI to see which one.`,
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
