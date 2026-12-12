// Where the app's /api calls go. On the web the API is on the same site, so a
// relative path works. The installed app (Capacitor) serves its files from the
// phone, so it must call the hosted API by full address.
import { Capacitor } from '@capacitor/core';

const HOSTED = import.meta.env.VITE_API_BASE || 'https://pill-ai-neon.vercel.app';

export function apiUrl(path) {
  return Capacitor.isNativePlatform() ? HOSTED.replace(/\/$/, '') + path : path;
}
