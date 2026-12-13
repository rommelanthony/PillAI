-- Owner decision (13 Dec 2026): serve every Learn quiz question now, before
-- pharmacist review, labelled "not checked by our pharmacist yet". Review
-- records stay honest: reviewed_at is still only set by a pharmacist's
-- decision, and turning the switch off returns the quiz to reviewed-only.
-- Rejected and stale questions are never served.
create table if not exists public.app_settings (
  key         text primary key,
  value       boolean not null,
  note        text,
  updated_at  timestamptz not null default now()
);
alter table public.app_settings enable row level security;
revoke all on public.app_settings from anon, authenticated;

insert into public.app_settings (key, value, note)
values ('quiz_serve_unreviewed', true, 'Owner asked 13 Dec 2026 to make all quiz questions live, labelled unchecked')
on conflict (key) do update set value = excluded.value, note = excluded.note, updated_at = now();

create or replace function public.quiz_questions_for(med_ids bigint[])
returns table (id bigint, medicine_id bigint, question text, choices text[], correct_index smallint,
               explanation text, source_url text, checked boolean)
language sql stable security definer set search_path = public as $$
  select q.id, q.medicine_id, q.question, q.choices, q.correct_index, q.explanation, q.source_url,
         q.reviewed_at is not null as checked
  from quiz_questions q
  where q.medicine_id = any(med_ids)
    and not q.is_stale
    and coalesce(q.review_decision, '') <> 'REJECT'
    and (q.reviewed_at is not null
         or coalesce((select value from app_settings where key = 'quiz_serve_unreviewed'), false))
  order by q.id
$$;
revoke all on function public.quiz_questions_for(bigint[]) from public;
grant execute on function public.quiz_questions_for(bigint[]) to anon, authenticated;
