// Make a one-time sign-in link for the pharmacist review page, without email.
//
//   SUPABASE_URL=... SUPABASE_SERVICE_ROLE_KEY=... node scripts/review-link.mjs pharmacist@example.nz
//
// Creates the Auth account if it doesn't exist (email confirmed, no password)
// and prints a magic link. Send it to the reviewer privately; it works once
// and expires (Supabase default: 1 hour). After that they stay signed in on
// that browser until they sign out.
//
// The account alone can't see anything: the email must also be in
// review.reviewers (see docs/pharmacist-review.md).
const [email] = process.argv.slice(2).map((s) => s.trim().toLowerCase());
const url = (process.env.SUPABASE_URL || '').replace(/\/$/, '');
const key = process.env.SUPABASE_SERVICE_ROLE_KEY;
const site = (process.env.REVIEW_SITE || 'https://pill-ai-neon.vercel.app').replace(/\/$/, '');
if (!email || !email.includes('@') || !url || !key) {
  console.error('Usage: SUPABASE_URL=... SUPABASE_SERVICE_ROLE_KEY=... node scripts/review-link.mjs <email>');
  process.exit(1);
}
const headers = { apikey: key, Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' };

const created = await fetch(`${url}/auth/v1/admin/users`, {
  method: 'POST', headers, body: JSON.stringify({ email, email_confirm: true }),
});
if (created.ok) console.log(`Created sign-in account for ${email}.`);
else if (![409, 422].includes(created.status)) {
  console.error(`Could not create the account: HTTP ${created.status} ${await created.text()}`);
  process.exit(1);
}

const r = await fetch(`${url}/auth/v1/admin/generate_link`, {
  method: 'POST', headers,
  body: JSON.stringify({ type: 'magiclink', email, redirect_to: `${site}/review/` }),
});
const j = await r.json().catch(() => ({}));
const link = j.action_link || j.properties?.action_link;
if (!r.ok || !link) {
  console.error(`Could not make a link: HTTP ${r.status} ${JSON.stringify(j)}`);
  process.exit(1);
}
console.log(`\nOne-time sign-in link for ${email} (send it privately):\n\n${link}\n`);
