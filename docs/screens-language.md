# Translated screens (My medicines, label scanning, medicine checker)

Same rules as the chat toggle (`docs/chat-language.md`):

- **UI text only.** Buttons, labels, hints, notices and lock-screen reminder text follow the chat language toggle.
- **Medicine content stays English.** Medicine names, leaflet quotes, interaction results, change-alert text from the server, and anything Medsafe or a pharmacist wrote are not translated.
- **What a clinician reads stays English.** The visit summary and the side-effect diary you share with a GP are English, with a note saying why.
- **Safety lines show twice.** Lines that tell someone to call 111, Healthline, their doctor or pharmacist (and the scan "check each detail" instruction) show in the chosen language and then in English (`src/i18n/Both.jsx`).

## Files
- `src/i18n/lang.js`: language list, `makeStrings()`, `currentLanguage()`.
- `src/i18n/useUiLanguage.js`: React hook; App fires `pillai:language` when the toggle changes.
- `src/i18n/health.js`: My medicines (PR #4). `src/i18n/scan.js`: label scanning (PR #5). `src/i18n/checker.js`: checker and change alerts (PR #6).
- Privacy policy lines for scanning and the checker are in `src/components/PrivacyPolicy.jsx`.
- `tests/screens-i18n.test.mjs` checks every language has every string, the same arguments, and keeps 111, Healthline, Pill-AI and medicine names.

## Before release
- [ ] A native speaker checks the Te Reo Māori strings in the three pack files and the privacy lines.
- [ ] Same for Samoan.
- [ ] Same for Mandarin (Simplified Chinese).
- [ ] Someone looks at each screen on a small phone in each language (Samoan and Māori strings run longer).
