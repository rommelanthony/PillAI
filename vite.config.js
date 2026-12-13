// vite.config.js
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { VitePWA } from 'vite-plugin-pwa';

export default defineConfig({
  base: '/', // leave this as-is
  // Build version, logged with each question in the closed beta.
  define: {
    __APP_VERSION__: JSON.stringify((process.env.VERCEL_GIT_COMMIT_SHA || 'dev').slice(0, 7)),
  },
  root: '.',
  build: {
    outDir: 'dist'
  },
  // Local development: `npm run dev:ask` (scripts/dev-ask-server.mjs) serves
  // /api/ask on :3001; this forwards the app's calls to it.
  server: {
    proxy: { '/api/ask': 'http://localhost:3001' },
  },
  plugins: [
    react(),
    VitePWA({
      // ONE service worker, written by hand at src/sw.js, with Workbox
      // injecting the precache manifest into it.
      //
      // Was: strategies 'generateSW' + registerType 'autoUpdate' +
      // workbox.importScripts(['sw-extra.js']), which pulled the separately
      // registered firebase-messaging-sw.js into the Workbox worker and
      // inherited its unconditional install-time skipWaiting(). That activated
      // the new worker under a live page, purged the old precache, and 404'd
      // the chunks the page was still loading — the blank page after deploy.
      strategies: 'injectManifest',
      srcDir: 'src',
      filename: 'sw.js',

      // 'prompt' means the new worker waits until the page tells it to take
      // over (see main.jsx). Assets never swap under a page that is open.
      registerType: 'prompt',

      // We register explicitly in main.jsx — don't inject a second registration.
      injectRegister: null,

      injectManifest: {
        globPatterns: ['**/*.{js,css,html,ico,svg,woff2}', 'icon-*.png', 'icons/*.png'],
        // The five avatar PNGs in assets/ are ~900KB EACH (3.7MB total) and are
        // only shown on the Earn tab. Precaching them would make every install
        // a 6.2MB download on mobile data. They load from the network instead.
        // These files badly need re-encoding — 900KB for an avatar is ~50x too
        // big — after which they can come back into the precache.
        globIgnores: ['**/assets/*.png', 'review/**'],
      },

      // Single source of truth for the manifest. public/manifest.webmanifest
      // has been deleted; index.html's <link rel="manifest"> now resolves to
      // the file generated here. Values match index.html's theme-color.
      manifest: {
        name: 'Pill-AI',
        short_name: 'PillAI',
        description: 'Trusted New Zealand medicine information, reminders and support.',
        start_url: '/',
        scope: '/',
        display: 'standalone',
        background_color: '#ffffff',
        theme_color: '#ff6600',
        icons: [
          { src: '/icon-192x192.png', sizes: '192x192', type: 'image/png' },
          { src: '/icon-512x512.png', sizes: '512x512', type: 'image/png' },
          { src: '/icons/maskable-192.png', sizes: '192x192', type: 'image/png', purpose: 'maskable' }
        ]
      }
    })
  ]
});
