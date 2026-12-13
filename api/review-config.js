/* global process */
// GET /api/review-config -> { url, anonKey }
// The pharmacist review page (public/review/) needs the Supabase address and
// the publishable (anon) key to sign in and call the review_* functions.
// Both are public values (the app already ships them); what protects the data
// is the reviewer allowlist checked inside each database function.
export default function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  res.setHeader('X-Robots-Tag', 'noindex');
  if (req.method !== 'GET') return res.status(405).json({ error: 'GET only' });
  const url = process.env.SUPABASE_URL || process.env.VITE_SUPABASE_URL;
  const anonKey = process.env.SUPABASE_ANON_KEY || process.env.VITE_SUPABASE_ANON_KEY;
  if (!url || !anonKey) return res.status(500).json({ error: 'Review is not configured' });
  return res.status(200).json({ url: url.replace(/\/$/, ''), anonKey });
}
