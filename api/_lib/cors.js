// The installed app (Capacitor) loads its pages from the phone, so its calls to
// /api come from these origins. Only they are allowed cross-origin; the
// website itself calls the API on its own origin and needs no CORS.
const APP_ORIGINS = new Set(['capacitor://localhost', 'https://localhost', 'http://localhost']);

// Sets the headers; returns true when the request was a preflight and is done.
export function cors(req, res) {
  const origin = req.headers?.origin;
  if (origin && APP_ORIGINS.has(origin)) {
    res.setHeader('Access-Control-Allow-Origin', origin);
    res.setHeader('Vary', 'Origin');
    res.setHeader('Access-Control-Allow-Methods', 'GET, POST, OPTIONS');
    res.setHeader('Access-Control-Allow-Headers', 'Content-Type');
    res.setHeader('Access-Control-Max-Age', '86400');
  }
  if (req.method === 'OPTIONS') { res.status(204).end(); return true; }
  return false;
}
