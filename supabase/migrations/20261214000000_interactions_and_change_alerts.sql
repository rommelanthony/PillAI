-- Applied to project tmwdtttwzwjeogtwaiht on 2026-12-14 (NZ), with Rommel's OK.
--
-- 1. Interaction checker: what one medicine's Medsafe leaflet says about
--    another medicine, quoted word for word. Found offline by
--    pipeline/gen_interactions.py (no model), and served only
--    after a pharmacist approves the quote. There is deliberately NO
--    "serve unreviewed" switch here (unlike the quiz): an unchecked pair is
--    shown as "not checked yet, ask your pharmacist", never with its text.
--
-- 2. Medicine change alerts: a public feed of leaflet updates and
--    withdrawals, written by the weekly Medsafe refresh. The phone downloads
--    the whole feed and matches it against its own medicines, so no medicine
--    name is ever sent to the server for this.

-- ── 1. interaction mentions ────────────────────────────────────────────────
create table if not exists public.interaction_mentions (
  id                  bigserial primary key,
  leaflet_medicine_id bigint not null references public.medicines(id) on delete cascade,  -- whose leaflet says it
  other_medicine_id   bigint not null references public.medicines(id) on delete cascade,  -- the medicine it names
  document_id         bigint references public.cmi_documents(id) on delete set null,
  source_url          text   not null,
  quote               text   not null,     -- verbatim leaflet text (lead-in + the line naming the medicine)
  quote_hash          text   not null,
  matched_term        text   not null,     -- the word(s) in the quote that matched
  match_kind          text   not null check (match_kind in ('name', 'class')),
  source_hash         text   not null,     -- hash of the leaflet text the quote came from
  generated_by        text   not null,
  generated_at        timestamptz not null default now(),
  reviewed_at         timestamptz,
  reviewed_by         text,
  review_decision     text check (review_decision in ('APPROVE', 'REJECT')),
  review_note         text,
  is_stale            boolean not null default false,
  stale_reason        text,
  stale_at            timestamptz,
  check (leaflet_medicine_id <> other_medicine_id),
  -- a new leaflet version gives new rows (to review again); old ones go stale
  unique (document_id, other_medicine_id, quote_hash, source_hash)
);
create index if not exists interaction_mentions_pair
  on public.interaction_mentions (leaflet_medicine_id, other_medicine_id);
create index if not exists interaction_mentions_other
  on public.interaction_mentions (other_medicine_id);

-- No select policy: the anon key can't read this table at all. The app goes
-- through interactions_for(), which only returns approved quotes.
alter table public.interaction_mentions enable row level security;
revoke all on public.interaction_mentions from anon, authenticated;

-- Editing an approved quote clears its approval.
create or replace function public.interaction_reset_review() returns trigger
language plpgsql set search_path = public as $$
begin
  if old.reviewed_at is not null
     and (new.quote, new.leaflet_medicine_id, new.other_medicine_id)
         is distinct from (old.quote, old.leaflet_medicine_id, old.other_medicine_id)
     and new.reviewed_at is not distinct from old.reviewed_at then
    new.reviewed_at := null;
    new.reviewed_by := null;
    new.review_decision := null;
  end if;
  return new;
end $$;
drop trigger if exists interaction_reset_review on public.interaction_mentions;
create trigger interaction_reset_review before update on public.interaction_mentions
  for each row execute function public.interaction_reset_review();

-- For a set of the person's medicine ids: every pair either side mentions.
--   checked = true   pharmacist-approved, not stale: quote and link returned
--   checked = false  found but not approved yet (or stale): NO quote, NO link
-- Rejected rows (a pharmacist said the match is wrong) are never returned.
create or replace function public.interactions_for(med_ids bigint[])
returns table (leaflet_medicine_id bigint, other_medicine_id bigint, checked boolean,
               quote text, source_url text, match_kind text)
language sql stable security definer set search_path = public as $$
  select i.leaflet_medicine_id, i.other_medicine_id,
         (i.reviewed_at is not null and not i.is_stale) as checked,
         case when i.reviewed_at is not null and not i.is_stale then i.quote end,
         case when i.reviewed_at is not null and not i.is_stale then i.source_url end,
         i.match_kind
  from interaction_mentions i
  where i.leaflet_medicine_id = any(med_ids)
    and i.other_medicine_id = any(med_ids)
    and coalesce(i.review_decision, '') <> 'REJECT'
  order by i.leaflet_medicine_id, i.other_medicine_id, i.id
  limit 400
$$;
revoke all on function public.interactions_for(bigint[]) from public;
grant execute on function public.interactions_for(bigint[]) to anon, authenticated;

-- ── 2. medicine change feed ────────────────────────────────────────────────
-- Brand changes are NOT stored here: the feed reads pharmacist-reviewed rows
-- of public.brand_switches directly.
create table if not exists public.medicine_changes (
  id           bigserial primary key,
  medicine_id  bigint not null references public.medicines(id) on delete cascade,
  kind         text   not null check (kind in ('leaflet_updated', 'leaflet_withdrawn')),
  document_id  bigint references public.cmi_documents(id) on delete set null,
  product      text,                 -- leaflet file name without .pdf, for display
  source_url   text,
  detected_on  date   not null,
  published    boolean not null default true,  -- set false to pull an alert
  created_at   timestamptz not null default now(),
  unique (document_id, kind, detected_on)
);
create index if not exists medicine_changes_created on public.medicine_changes (created_at);
alter table public.medicine_changes enable row level security;
drop policy if exists "published medicine changes readable" on public.medicine_changes;
create policy "published medicine changes readable" on public.medicine_changes
  for select using (published);
revoke all on public.medicine_changes from anon, authenticated;
grant select on public.medicine_changes to anon, authenticated;
