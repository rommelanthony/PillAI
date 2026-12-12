-- Applied to project tmwdtttwzwjeogtwaiht on 2026-12-12.
-- Pill-AI chat layer: lets the app see WHICH answers exist (medicine, intent,
-- language, form, reviewed?, stale?) without being able to read any body.
-- Bodies stay behind the "reviewed answers readable by anyone" RLS policy.
create or replace function public.answer_slots()
returns table (id bigint, medicine_id bigint, intent text, lang text, form_group text,
               reviewed boolean, is_stale boolean, source_url text)
language sql stable security definer set search_path = public as $$
  select a.id, a.medicine_id, a.intent, a.lang, a.form_group,
         a.reviewed_at is not null, a.is_stale, a.source_url
  from public.answers a
$$;
revoke all on function public.answer_slots() from public;
grant execute on function public.answer_slots() to anon, authenticated, service_role;
