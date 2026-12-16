import React from 'react';
import ReactDOM from 'react-dom/client';
import { registerSW } from 'virtual:pwa-register';
import { Capacitor } from '@capacitor/core';
import App from './App';
import ErrorBoundary from './components/ErrorBoundary.jsx';
import './index.css';
import { applyTextSize } from './ui/textSize';

applyTextSize(); // before first paint, so the saved size doesn't jump

/* ------------------------------------------------------------------ */
/* Service worker                                                      */
/* ------------------------------------------------------------------ */
// ONE worker (src/sw.js, built to /sw.js). Previously main.jsx registered
// /firebase-messaging-sw.js while VitePWA registered /sw.js — two workers at
// scope '/', which is what caused the blank page after every deploy.

// Clean up the old registration on machines that already have it, otherwise it
// lingers and can still claim clients.
async function unregisterLegacyWorker() {
  if (!('serviceWorker' in navigator)) return;
  try {
    const regs = await navigator.serviceWorker.getRegistrations();
    for (const reg of regs) {
      const url =
        reg.active?.scriptURL || reg.waiting?.scriptURL || reg.installing?.scriptURL || '';
      if (url.includes('firebase-messaging-sw.js')) {
        await reg.unregister();
        console.log('🧹 Removed legacy firebase-messaging-sw registration');
      }
    }
  } catch (err) {
    console.warn('Legacy SW cleanup skipped:', err);
  }
}

// Minimal, dependency-free update prompt. registerType is 'prompt', so the new
// worker waits rather than swapping assets under a page that is already open.
function showUpdatePrompt(onAccept) {
  if (document.getElementById('pillai-update-bar')) return;

  const bar = document.createElement('div');
  bar.id = 'pillai-update-bar';
  bar.setAttribute('role', 'status');
  bar.style.cssText = [
    'position:fixed', 'left:12px', 'right:12px', 'bottom:12px', 'z-index:9999',
    'display:flex', 'gap:12px', 'align-items:center', 'justify-content:space-between',
    'padding:12px 16px', 'border-radius:10px', 'background:#1f2937', 'color:#fff',
    'font-size:0.95rem', 'box-shadow:0 8px 24px rgba(0,0,0,0.25)',
    'max-width:520px', 'margin:0 auto',
  ].join(';');

  const text = document.createElement('span');
  text.textContent = 'A new version of Pill-AI is ready.';

  const button = document.createElement('button');
  button.type = 'button';
  button.textContent = 'Reload';
  button.style.cssText = [
    'flex:0 0 auto', 'min-height:36px', 'padding:0 14px', 'border:0',
    'border-radius:8px', 'background:#c24a00', 'color:#fff',
    'font-size:0.95rem', 'cursor:pointer', 'white-space:nowrap',
  ].join(';');
  button.addEventListener('click', () => {
    button.disabled = true;
    button.textContent = 'Updating…';
    onAccept();
  });

  bar.append(text, button);
  document.body.appendChild(bar);
  button.focus();
}

// The installed app ships its files inside the app and schedules reminders
// natively, so it needs no service worker.
if ('serviceWorker' in navigator && !Capacitor.isNativePlatform()) {
  unregisterLegacyWorker();

  const updateSW = registerSW({
    immediate: true,
    onNeedRefresh() {
      showUpdatePrompt(() => updateSW(true));
    },
    onRegisteredSW(swUrl, registration) {
      console.log('✅ SW registered:', swUrl);
    },
    onRegisterError(err) {
      console.error('SW registration failed:', err);
    },
  });
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </React.StrictMode>
);
