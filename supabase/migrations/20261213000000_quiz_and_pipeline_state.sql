-- Learn quiz: questions are generated offline from Medsafe leaflet sections and
-- served only once a pharmacist has reviewed them (same gate as answers).
create table if not exists public.quiz_questions (
  id               bigserial primary key,
  medicine_id      bigint not null references public.medicines(id) on delete cascade,
  question         text   not null,
  choices          text[] not null check (array_length(choices, 1) = 4),
  correct_index    smallint not null check (correct_index between 0 and 3),
  explanation      text   not null,
  source_url       text   not null,
  source_sections  text[] not null,
  source_hash      text,
  generated_by     text   not null,
  generated_at     timestamptz not null default now(),
  reviewed_at      timestamptz,
  reviewed_by      text,
  review_decision  text,
  review_note      text,
  is_stale         boolean not null default false,
  stale_reason     text,
  stale_at         timestamptz
);
create index if not exists quiz_questions_medicine on public.quiz_questions (medicine_id);
alter table public.quiz_questions enable row level security;
drop policy if exists "reviewed quiz questions readable" on public.quiz_questions;
create policy "reviewed quiz questions readable" on public.quiz_questions
  for select using (reviewed_at is not null and not is_stale);

-- Editing a reviewed question's wording clears its review.
create or replace function public.quiz_reset_review() returns trigger
language plpgsql set search_path = public as $$
begin
  if old.reviewed_at is not null
     and (new.question, new.choices, new.correct_index, new.explanation)
         is distinct from (old.question, old.choices, old.correct_index, old.explanation)
     and new.reviewed_at is not distinct from old.reviewed_at then
    new.reviewed_at := null;
    new.reviewed_by := null;
  end if;
  return new;
end $$;
drop trigger if exists quiz_reset_review on public.quiz_questions;
create trigger quiz_reset_review before update on public.quiz_questions
  for each row execute function public.quiz_reset_review();

-- Weekly refresh state (workbook, Medsafe index, leaflet hashes) kept between
-- GitHub Actions runs. Server-only: RLS on and no policies, so the anon and
-- authenticated roles can never read it.
create table if not exists public.pipeline_state (
  name        text primary key,
  body        bytea not null,
  sha256      text  not null,
  size_bytes  bigint not null,
  updated_at  timestamptz not null default now()
);
alter table public.pipeline_state enable row level security;
revoke all on public.pipeline_state from anon, authenticated;
