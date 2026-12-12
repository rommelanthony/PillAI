// src/firebase-notifications.js
import { getToken } from 'firebase/messaging';
import { messaging, firebaseEnabled } from './firebase-config';

const VAPID_KEY = import.meta.env.VITE_FIREBASE_VAPID_KEY;


export const requestPermissionAndGetToken = async () => {
  // No Firebase project yet, or no push support: don't ask for a permission
  // we cannot use.
  if (!firebaseEnabled || !messaging || !VAPID_KEY || typeof Notification === 'undefined') {
    return null;
  }
  try {
    console.log('[FCM] Requesting notification permission…');
    const permission = await Notification.requestPermission();
    if (permission !== 'granted') {
      console.warn('[FCM] Permission not granted');
      return null;
    }

// ✅ Use the already ACTIVE Service Worker (registered in main.jsx)
const registration =
  (typeof window !== 'undefined' && window.__PILLAI_SW_REG__) ||
  (await navigator.serviceWorker.ready);

console.log('✅ [FCM] Using active SW @ scope:', registration.scope);

    const token = await getToken(messaging, {
      vapidKey: VAPID_KEY,
      serviceWorkerRegistration: registration,
    });

    if (!token) {
      console.warn('[FCM] No push token available (getToken returned null/empty).');
      return null;
    }

    console.log('[FCM] Token acquired:', token.slice(0, 12) + '…');
    return token;
  } catch (err) {
    console.error('[FCM] Error while retrieving token:', err);
    console.error('[FCM] err.name:', err?.name, 'err.code:', err?.code, 'err.message:', err?.message);
// Helpful hints based on common desktop errors:
    if (String(err?.message || '').includes('public key')) {
      console.error('[Hint] This usually means the VAPID key is missing/mismatched. Check Firebase Console → Project settings → Cloud Messaging → Web configuration.');
    }
    if (err?.code === 'messaging/permission-blocked') {
      console.error('[Hint] Site notifications are blocked in the browser. Allow notifications for this site.');
    }
    return null;
  }
};