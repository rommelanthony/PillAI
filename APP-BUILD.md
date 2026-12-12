# Building the Pill-AI phone app

The phone app is the same React site wrapped with Capacitor, so medicine
reminders can be scheduled on the phone with local notifications. Nothing
about a reminder leaves the phone.

## Android (Windows is fine)
1. Install Android Studio.
2. `npm run app:android` builds the site, copies it into `android/` and opens Android Studio.
3. Run on a phone or emulator. On Android 12+ the first reminder opens the
   "Alarms & reminders" setting so reminders fire on time.

## iPhone (needs a Mac with Xcode)
1. `npm install`, then `npm run app:ios`. (`cap sync ios` creates the Swift
   package links that Windows can't, so run it on the Mac.)
2. In Xcode set the signing team (Apple Developer account, US$99/year).

## Before the store builds
- App id is `nz.pillai.app` in `capacitor.config.json`: change it before the
  first store upload if you want another; it can't change after.
- The app calls the hosted API at `https://pill-ai-neon.vercel.app` (override
  with `VITE_API_BASE` at build time). Vercel SSO protection must be off for
  the app to reach it. `/api/ask` and `/api/quiz` allow the app's origins
  (`capacitor://localhost`, `https://localhost`).
- Web version: browsers can't schedule a notification for later, so on the
  web reminders only fire while Pill-AI is open. The app says so.
