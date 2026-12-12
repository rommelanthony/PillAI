// src/gamification/actions.js
import { get, set } from '../lib/storage';
import { addXP } from './xp';
import { XP_ACTIONS, BADGES, BADGE_CATEGORIES } from './schema';

// Storage key "stats":
// {
//   quizCorrect: number,
//   dosesByDay: { 'YYYY-MM-DD': { [doseId]: true } },
//   dailyCompleteSet: { 'YYYY-MM-DD': true },
//   streakMilestones: { [days]: true },
// }
const STATS_KEY = 'stats';

// Streak lengths (in days) that award streak_milestone XP once each.
export const STREAK_MILESTONES = [7, 14, 30, 100, 365, 1825];

function dayKey(d = new Date()) {
  // local date, zero-pad
  const mm = String(d.getMonth() + 1).padStart(2, '0');
  const dd = String(d.getDate()).padStart(2, '0');
  return `${d.getFullYear()}-${mm}-${dd}`;
}

function getStats() {
  const s = get(STATS_KEY, null) || {};
  return {
    quizCorrect: s.quizCorrect || 0,
    dosesByDay: s.dosesByDay || {},
    dailyCompleteSet: s.dailyCompleteSet || {},
    streakMilestones: s.streakMilestones || {},
  };
}

function saveStats(next) {
  set(STATS_KEY, next);
  return next;
}

// Consecutive days with every dose taken, counting back from today. If today
// is not complete yet, the streak still counts up to yesterday.
export function streakDays(stats = getStats(), now = new Date()) {
  const done = stats.dailyCompleteSet || {};
  const d = new Date(now);
  if (!done[dayKey(d)]) d.setDate(d.getDate() - 1);
  let n = 0;
  while (done[dayKey(d)]) {
    n += 1;
    d.setDate(d.getDate() - 1);
  }
  return n;
}

/**
 * recordEvent(type, payload?)
 * Supported types:
 *  - 'quiz_correct'
 *  - 'dose_on_time'      (pass payload.doseId to avoid double credit)
 *  - 'daily_complete'    (awards once per calendar day)
 *  - 'streak_milestone'  (pass payload.milestone; awards once per milestone)
 *
 * Returns: { awardedXP, newXP, skipped, skipReason }
 */
export function recordEvent(type, payload = {}) {
  const action = XP_ACTIONS[type];
  if (!action) {
    return { awardedXP: 0, newXP: null, skipped: true, skipReason: `Unknown action: ${type}` };
  }

  const stats = getStats();
  const day = dayKey();
  stats.dosesByDay[day] ||= {};

  let canAward = true;
  let skipReason = '';

  switch (type) {
    case 'quiz_correct': {
      stats.quizCorrect += 1;
      break;
    }
    case 'dose_on_time': {
      const doseId = payload.doseId;
      if (doseId) {
        if (stats.dosesByDay[day][doseId]) {
          canAward = false;
          skipReason = 'Dose already credited';
        } else {
          stats.dosesByDay[day][doseId] = true;
        }
      }
      break;
    }
    case 'daily_complete': {
      if (stats.dailyCompleteSet[day]) {
        canAward = false;
        skipReason = 'Daily completion already credited today';
      } else {
        stats.dailyCompleteSet[day] = true;
      }
      break;
    }
    case 'streak_milestone': {
      const m = payload.milestone;
      if (!m || stats.streakMilestones[m]) {
        canAward = false;
        skipReason = m ? `Streak ${m} already credited` : 'No milestone given';
      } else {
        stats.streakMilestones[m] = true;
      }
      break;
    }
    default:
      break;
  }

  saveStats(stats);
  if (!canAward) {
    return { awardedXP: 0, newXP: null, skipped: true, skipReason };
  }

  const awardedXP = action.xp || 0;
  const newXP = addXP(awardedXP, type);
  return { awardedXP, newXP, skipped: false };
}

/**
 * Call after a dose is marked taken.
 *  - doseISO: the scheduled time of the dose just taken
 *  - remainingTodayCount: scheduled doses for today still not taken
 * Awards dose_on_time, then daily_complete when today is done, then any
 * streak milestone that completion reaches.
 */
export function recordDoseTaken(doseISO, remainingTodayCount) {
  const results = [recordEvent('dose_on_time', { doseId: doseISO })];
  if (remainingTodayCount === 0) {
    const daily = recordEvent('daily_complete');
    results.push(daily);
    if (!daily.skipped) {
      const streak = streakDays();
      for (const m of STREAK_MILESTONES) {
        if (streak >= m) results.push(recordEvent('streak_milestone', { milestone: m }));
      }
    }
  }
  return results;
}

// Highest badge earned in each category, for the Earn tab.
export function earnedBadges(stats = getStats()) {
  const metrics = { streakDays: streakDays(stats), quizCorrect: stats.quizCorrect || 0 };
  const out = [];
  for (const cat of Object.values(BADGE_CATEGORIES)) {
    const earned = BADGES
      .filter(b => b.category === cat && metrics[b.metric] >= b.threshold)
      .sort((a, b) => b.threshold - a.threshold)[0];
    if (earned) out.push(earned);
  }
  return { badges: out, ...metrics };
}

// Expose read-only stats getter for UI
export function readStats() {
  return getStats();
}

export { dayKey };
