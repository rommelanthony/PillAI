// Closed-beta helpers shared by /api/ask and /api/report.

const SESSION = /^[a-z0-9]{8,40}$/i;

// Random per-tab id made in the browser. Not linked to a person; anything
// that doesn't look like one is dropped.
export function sessionOf(body) {
  const s = String(body?.session || '');
  return SESSION.test(s) ? s : null;
}

export function appVersionOf(body) {
  const v = String(body?.app_version || '').slice(0, 40);
  return /^[\w.\-+]*$/.test(v) && v ? v : null;
}

// Wait for a promise, but never longer than ms. Resolves null on timeout or error.
export function within(promise, ms) {
  return Promise.race([
    promise.catch(() => null),
    new Promise((resolve) => setTimeout(() => resolve(null), ms)),
  ]);
}

export const REASONS = ['wrong_medicine', 'wrong_form', 'out_of_date', 'confusing', 'unsafe', 'missing_info', 'other'];
