# Chat language toggle

## What is translated now
- App and chat chrome: tabs, buttons, choice buttons (topic and form), source line, "checked by a pharmacist" line, Healthify label, notices. Strings live in `src/i18n/chat.js`.
- A note above each reply, in the chosen language, saying the answer is in English.
- Safety lines (disclaimer, "call 111", the error message) show in the chosen language **and** in English, so a weak translation can never hide them.

## What stays in English
- Every medicine answer and fixed template from `/api/ask`. These are pharmacist-reviewed English from Medsafe leaflets.
- Text-to-speech reads answers with an English voice for the same reason.

## Before release
- [ ] A native speaker checks the Te Reo Māori strings in `src/i18n/chat.js`, then set `CHAT_STRINGS_REVIEWED['Te Reo Māori'] = true`.
- [ ] Same for Samoan.
- [ ] Same for Mandarin (Simplified Chinese).

## Later: translated answers (not built)
Only with both checks per answer:
1. A translation of the reviewed English answer stored as its own row in `answers` with `lang` set (the engine already prefers a matching-language row and falls back to English).
2. A native-speaker check of the translation, then a pharmacist sign-off (`reviewed_at`) on that row. RLS already hides unreviewed rows.
Never translate answers on the fly with a model.
