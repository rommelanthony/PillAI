// src/sw.js — the ONE service worker for Pill-AI.
//
// Built by vite-plugin-pwa with strategies: 'injectManifest'.
//
// This replaces the previous arrangement, where TWO service workers were
// registered at scope '/' and fought each other:
//   1. main.jsx registered /firebase-messaging-sw.js directly
//   2. VitePWA (generateSW + autoUpdate) registered /sw.js
//   3. sw-extra.js then importScripts'd (1) into (2)
// Because firebase-messaging-sw.js called skipWaiting() unconditionally on
// install, the new worker activated while the old page was still open,
// cleanupOutdatedCaches purged the previous precache, and the live page's
// hashed chunks 404'd from both cache and origin — the blank page after deploy.
//
// Now: one worker, precache managed by Workbox, activation gated on an explicit
// message from the page (see registerSW in main.jsx).

import { precacheAndRoute, cleanupOutdatedCaches } from 'workbox-precaching';

precacheAndRoute(self.__WB_MANIFEST);
cleanupOutdatedCaches();

// Activate only when the page tells us to, after the user accepts the update.
self.addEventListener('message', (event) => {
  if (event?.data?.type === 'SKIP_WAITING') self.skipWaiting();
});

self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));

/* ------------------------------------------------------------------ */
/* Push handling — lifted verbatim from public/firebase-messaging-sw.js */
/* ------------------------------------------------------------------ */

const POSITIVE_LINES = [
  "You've got this! 🙌",
  'Small steps add up. ✨',
  'Consistency matters. 💪',
  'Your health is worth it. 💚',
  'Nice work staying on track! ✅',
  'Tiny pill, big progress. 🌱',
  'Strong tomorrow starts now. 🔆',
  'One minute for your future. ⏳',
  'Keep the streak going! 🔥',
  "You're worth the effort. 🌟",
  'Small step, huge impact. 🚀',
  'Your health, your win. 🏆',
];
const pickLine = () => POSITIVE_LINES[Math.floor(Math.random() * POSITIVE_LINES.length)];

self.addEventListener('push', (event) => {
  event.waitUntil((async () => {
    let payload = {};
    try {
      payload = event.data ? event.data.json() : {};
    } catch (_) {}

    const data = payload.data || payload;

    const title = data.title || 'Pill-AI Reminder';
    const baseBody = data.body || "It's time for your medication.";
    const encouragement = data.encouragement || pickLine();
    const body = `${baseBody} ${encouragement}`.trim();

    const tag = data.tag || `pillai:${Date.now()}`;
    const kind = data.kind || ''; // t0 | od1 | n2

    // If any tab is visible, forward to the page and don't show an OS banner.
    const clientsList = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    const visibleClient = clientsList.find((c) => c.visibilityState === 'visible');

    if (visibleClient) {
      visibleClient.postMessage({ type: 'REMINDER', payload: { title, body, tag, kind } });
      return;
    }

    await self.registration.showNotification(title, {
      body,
      tag,
      data: { tag, kind },
      icon: '/icons/maskable-192.png',
      requireInteraction: false,
    });
  })());
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  event.waitUntil((async () => {
    const all = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    for (const c of all) {
      if ('focus' in c) {
        await c.focus();
        c.postMessage({ type: 'REMINDER_CLICK', tag: (event.notification.data || {}).tag });
        return;
      }
    }
    await self.clients.openWindow('/');
  })());
});
