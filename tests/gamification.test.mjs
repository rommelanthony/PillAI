// XP, streak and badge rules in src/gamification/actions.js.
// actions.js imports avatar PNGs via schema.js, so bundle it with esbuild
// (already installed through Vite) and stub localStorage.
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

const entry = fileURLToPath(new URL('../src/gamification/actions.js', import.meta.url));
const out = await build({
  entryPoints: [entry], bundle: true, write: false, format: 'esm',
  platform: 'neutral', loader: { '.png': 'text' }, logLevel: 'silent',
});
const g = await import('data:text/javascript,' + encodeURIComponent(out.outputFiles[0].text));

const xp = () => JSON.parse(store.get('pillai:xp') || '0');
const setStats = (s) => store.set('pillai:stats', JSON.stringify(s));
const daysAgo = (n) => { const d = new Date(); d.setDate(d.getDate() - n); return g.dayKey(d); };

beforeEach(() => store.clear());

test('dose on time gives 2 XP once per dose', () => {
  g.recordDoseTaken('2026-12-13T08:00:00.000Z', 1);
  g.recordDoseTaken('2026-12-13T08:00:00.000Z', 1);
  assert.equal(xp(), 2);
});

test('last dose of the day adds daily_complete once', () => {
  g.recordDoseTaken('a', 0);
  g.recordDoseTaken('b', 0);
  assert.equal(xp(), 2 + 3 + 2);
});

test('streak counts back from today, or from yesterday if today is open', () => {
  setStats({ dailyCompleteSet: { [daysAgo(1)]: true, [daysAgo(2)]: true, [daysAgo(4)]: true } });
  assert.equal(g.streakDays(), 2);
});

test('completing day 7 awards the 7-day milestone and badge, once', () => {
  const done = {};
  for (let i = 1; i <= 6; i++) done[daysAgo(i)] = true;
  setStats({ dailyCompleteSet: done });
  g.recordDoseTaken('x', 0);
  assert.equal(xp(), 2 + 3 + 5);
  const { badges, streakDays } = g.earnedBadges();
  assert.equal(streakDays, 7);
  assert.deepEqual(badges.map((b) => b.id), ['streak_7']);
  assert.equal(g.recordEvent('streak_milestone', { milestone: 7 }).skipped, true);
});

test('quiz answers count toward quiz badges', () => {
  for (let i = 0; i < 10; i++) g.recordEvent('quiz_correct');
  assert.equal(xp(), 10);
  assert.deepEqual(g.earnedBadges().badges.map((b) => b.id), ['quiz_10']);
});

test('old stats without streakMilestones still load', () => {
  setStats({ quizCorrect: 1, dosesByDay: {}, dailyCompleteSet: {} });
  assert.equal(g.recordEvent('streak_milestone', { milestone: 7 }).skipped, false);
});
