// src/firebase-config.js
import { getMessaging, getToken, onMessage } from 'firebase/messaging';
import { getFirestore } from 'firebase/firestore';
import { getAuth, signInAnonymously, onAuthStateChanged } from 'firebase/auth';
import { getApp, getApps, initializeApp } from 'firebase/app';

// Firebase web config comes from build-time env vars so the app can point at a
// different Firebase project without a code change. These values are NOT
// secrets — they ship in the client bundle by design, and access is controlled
// by firestore.rules and Firebase Auth, not by hiding them. See .env.example.
//
// The previous hard-coded values pointed at project `pill-ai-935d5`.
const firebaseConfig = {
  apiKey: import.meta.env.VITE_FIREBASE_API_KEY,
  authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN,
  projectId: import.meta.env.VITE_FIREBASE_PROJECT_ID,
  storageBucket: import.meta.env.VITE_FIREBASE_STORAGE_BUCKET,
  messagingSenderId: import.meta.env.VITE_FIREBASE_MESSAGING_SENDER_ID,
  appId: import.meta.env.VITE_FIREBASE_APP_ID,
  measurementId: import.meta.env.VITE_FIREBASE_MEASUREMENT_ID,
};

// Fail loudly at startup rather than mysteriously at the first Firestore call.
const missing = Object.entries(firebaseConfig)
  .filter(([key, value]) => !value && key !== 'measurementId')
  .map(([key]) => key);

if (missing.length) {
  console.error(
    `[firebase] Missing config: ${missing.join(', ')}. ` +
    'Set the VITE_FIREBASE_* variables (see .env.example) and rebuild — ' +
    'reminders, Cheer Squad and sign-in will not work without them.'
  );
}

const app = getApps().length ? getApp() : initializeApp(firebaseConfig);

// 🔔 Messaging
const messaging = getMessaging(app);

// 🔥 Firestore
const db = getFirestore(app);

// 👤 Auth
const auth = getAuth(app);
onAuthStateChanged(auth, () => {}); // Prime auth readiness

// 🚀 Anonymous sign-in (auto)
signInAnonymously(auth).catch((error) => {
  console.error('Anonymous sign-in error:', error);
});

export {
  messaging, getToken, onMessage,  // notifications
  db, auth                         // firestore + auth
};
