-- 0010_patient_layer.sql  (12 Dec 2026)
-- Additive only. Nothing here makes any row servable: every new table uses the
-- same rule as answers -- readable only once a pharmacist has reviewed it.

-- 1. Seven patient questions as new answer intents.
alter table public.answers drop constraint if exists answers_intent_check;
alter table public.answers add constraint answers_intent_check check (intent in (
  'used_for','dose','side_effects',
  'missed_dose','how_to_take','first_week','alcohol','driving','stopping','storage_travel'));

-- Which leaflet sections a derived answer was built from, so a leaflet refresh
-- can mark it stale when any of them changes.
alter table public.answers add column if not exists source_sections text[];

-- 2. Review gate hardening: if a REVIEWED body is ever changed without a new
-- review in the same update, the sign-off is cleared. (Today 0 rows are reviewed.)
create or replace function public.answers_reset_review() returns trigger
language plpgsql as $$
begin
  if old.reviewed_at is not null
     and new.body is distinct from old.body
     and new.reviewed_at is not distinct from old.reviewed_at then
    new.reviewed_at := null;
    new.reviewed_by := null;
  end if;
  return new;
end $$;
drop trigger if exists answers_reset_review on public.answers;
create trigger answers_reset_review before update on public.answers
  for each row execute function public.answers_reset_review();

-- 3. Healthify: secondary, link-only (Healthify content is copyright; reuse
-- needs permission from Health Navigator Charitable Trust). Never an answer.
create table if not exists public.secondary_links (
  id           bigserial primary key,
  medicine_id  bigint not null references public.medicines(id) on delete cascade,
  source       text   not null check (source in ('healthify')),
  url          text   not null,
  title        text,
  label        text   not null default 'Extra tips from Healthify (not part of the Medsafe leaflet)',
  match_kind   text   not null,          -- exact | salt | prefix | combination
  http_status  int,
  verified_at  timestamptz,
  reviewed_at  timestamptz,
  reviewed_by  text,
  created_at   timestamptz not null default now(),
  unique (medicine_id, url)
);
alter table public.secondary_links enable row level security;
drop policy if exists "reviewed secondary links readable" on public.secondary_links;
create policy "reviewed secondary links readable" on public.secondary_links
  for select using (reviewed_at is not null);

-- 4. Brand-switch explainers, from Pharmac's public brand-change notices only.
create table if not exists public.brand_switches (
  id              bigserial primary key,
  medicine_id     bigint not null references public.medicines(id) on delete cascade,
  old_brand       text,
  new_brand       text,
  product         text,                  -- strength / form the notice covers
  change_window   text,                  -- as worded by Pharmac
  notice_url      text not null,
  notice_title    text not null,
  notice_fetched_at timestamptz not null,
  explainer       text not null,         -- "same medicine, new box" text
  generated_by    text not null,
  reviewed_at     timestamptz,
  reviewed_by     text,
  created_at      timestamptz not null default now(),
  unique (medicine_id, notice_url)
);
alter table public.brand_switches enable row level security;
drop policy if exists "reviewed brand switches readable" on public.brand_switches;
create policy "reviewed brand switches readable" on public.brand_switches
  for select using (reviewed_at is not null);
