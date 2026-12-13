# Pharmacist review tool

A private page at **`/review/`** (e.g. https://pill-ai-neon.vercel.app/review/) where the pharmacist
approves, edits, rejects or queries everything the app can show:

| Tab | What | Source shown beside it |
|---|---|---|
| Answers | CMI-based answers (~7,500) | Leaflet sections, the ones used to write it opened first |
| Data-sheet answers | Answers written from a Medsafe data sheet (no CMI) | Data-sheet sections |
| Quiz | Learn-tab questions (~2,000); edit question, choices, correct answer, explanation | Leaflet sections |
| Interactions | Leaflet lines naming another medicine (PR 6, ~4,400). Approve or "wrong match" only: quotes are word for word | Leaflet with the quote highlighted |
| Brand switches | Pharmac brand-change explainers | Pharmac notice link |

**Order:** flagged items from `pill-ai-review-2026-12/pharmacist-queue.md` first (priority 1, 2, 3, each
with a yellow "What to check" note), then tier 1, 2, 3. Within a medicine, dose and stopping come first.

**Checks on screen:** numbers in an answer that don't appear anywhere in the leaflet are highlighted red
(the commonest way a generated dose goes wrong). Stale items (leaflet changed since) can't be approved.

**Keys:** `A` approve · `E` edit (Ctrl+Enter saves and approves) · `R` reject · `Q` query (needs a note) ·
`J`/`K` next/previous · `/` search.

## What a decision does

Same words as `pipeline/import_review.py`, so the spreadsheet route still works:

| Decision | Effect |
|---|---|
| OK | `reviewed_at = now()`, `reviewed_by` = the signed-in email → the app serves it |
| EDIT | corrected text saved, then as OK |
| REJECT | not served; `review_decision = 'REJECT'` |
| QUERY | not served; note kept for discussion |
| RESET | undo: back to the to-do list |

Every decision is written to `review_log` (kind, id, decision, note, reviewer, text before and after).
Editing an approved item later clears its approval (existing triggers).

## Security

- Sign-in is Supabase Auth magic link. Signing in only proves an email address.
- Access is decided **in the database**: every `review_*` function checks the JWT email against
  `review.reviewers`. `anon` can't call them; other signed-in users get "Not a reviewer".
- `reviewed_by` comes from the JWT, never from the browser.
- The `review` schema isn't exposed by the API; the public read rules are unchanged
  (the app still only reads reviewed, non-stale rows).
- `/review/` is `noindex`, can't be framed, isn't cached, and isn't in the app's offline cache.
  All data is rendered as text (no HTML injection).
- A row changed by the weekly refresh after the page opened is refused ("changed since you opened it").

## Setup (once)

1. **Apply the migration** `supabase/migrations/20261214200000_pharmacist_review_tool.sql`.
2. **Add the reviewer** (Supabase SQL editor):
   ```sql
   insert into review.reviewers (email, display_name) values ('pharmacist@example.nz', 'Full Name, Pharmacist');
   ```
   Turn someone off with `update review.reviewers set active = false where email = '...';`
3. **Allow the redirect:** Supabase → Authentication → URL Configuration → Redirect URLs → add
   `https://pill-ai-neon.vercel.app/review/`.
4. **Send a sign-in link.** Supabase's built-in email only delivers to members of your Supabase team, so either:
   - **No email setup:** run on your PC
     `SUPABASE_URL=... SUPABASE_SERVICE_ROLE_KEY=... node scripts/review-link.mjs pharmacist@example.nz`
     and send the printed link privately. It works once and expires in an hour; after that the pharmacist
     stays signed in on that browser. Or
   - **Self-serve:** set up custom SMTP (Authentication → Emails → SMTP, e.g. Resend), then the pharmacist
     just types their email on the page.
5. Optional tidy-up: Authentication → Sign In / Providers → turn off "Allow new users to sign up".
   The allowlist already blocks strangers; this just stops stray accounts.

## Files

- `public/review/` page (plain JS, no build step), `checks.js` number/quote helpers
- `api/review-config.js` gives the page the Supabase URL and publishable key
- `scripts/review-link.mjs` one-time sign-in link without email
- Tests: `tests/review_db.test.mjs` (gate, decisions, audit), `tests/review_checks.test.mjs`
