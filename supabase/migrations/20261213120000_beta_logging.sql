-- Closed beta: question logging, "Report a problem", kill switch, beta stats.
-- Privacy: no account ids, no IP, no device fingerprint, no question text.
-- (BETA-PLAN allowed scrubbed text for no_match; left out until the legal /
-- privacy review says yes. The launch privacy rule is "never store question text".)
-- The app writes only through the two security-definer functions below, with
-- the publishable key, so no service-role key is needed on Vercel.

-- 1. Question log: the shape of each question, never its words.
alter table public.question_log
  add column if not exists route text,
  add column if not exists answer_id bigint references public.answers(id) on delete set null,
  add column if not exists form_group text,
  add column if not exists match_score real,
  add column if not exists session_hash text,
  add column if not exists app_version text,
  add column if not exists is_eval boolean not null default false;

create index if not exists question_log_created_idx on public.question_log (created_at);

-- 2. Problem reports.
alter table public.feedback alter column message set default '';
alter table public.feedback
  add column if not exists answer_id bigint references public.answers(id) on delete set null,
  add column if not exists question_log_id bigint references public.question_log(id) on delete set null,
  add column if not exists route text,
  add column if not exists medicine_id bigint,
  add column if not exists session_hash text,
  add column if not exists reason text,
  add column if not exists triage_status text not null default 'new',
  add column if not exists triaged_at timestamptz,
  add column if not exists triage_note text;

do $$ begin
  alter table public.feedback add constraint feedback_reason_check check (reason is null or reason in
    ('wrong_medicine','wrong_form','out_of_date','confusing','unsafe','missing_info','other'));
exception when duplicate_object then null; end $$;
do $$ begin
  alter table public.feedback add constraint feedback_triage_check check (triage_status in
    ('new','confirmed','not_a_bug','fixed','pulled'));
exception when duplicate_object then null; end $$;

-- Writes go through report_problem() only; no direct inserts with the public key.
drop policy if exists "own feedback" on public.feedback;

-- 3. Writer functions (callable with the publishable key).
create or replace function public.log_question(
  p_route text, p_medicine_id bigint, p_intent text, p_form_group text,
  p_answer_id bigint, p_match_score real, p_lang text, p_latency_ms integer,
  p_session_hash text, p_app_version text, p_is_eval boolean default false)
returns bigint
language plpgsql security definer set search_path = public, pg_temp
as $$
declare new_id bigint;
begin
  if p_route is null or p_route !~ '^[a-z_]{2,20}$' then return null; end if;
  insert into public.question_log
    (path, route, medicine_id, intent, form_group, answer_id, match_score, lang,
     latency_ms, had_citation, session_hash, app_version, is_eval)
  values
    (p_route, p_route, p_medicine_id, left(p_intent, 30), left(p_form_group, 30),
     (select id from public.answers where id = p_answer_id), p_match_score, left(p_lang, 5),
     p_latency_ms, p_route = 'answer', left(p_session_hash, 40), left(p_app_version, 40),
     coalesce(p_is_eval, false))
  returning id into new_id;
  return new_id;
end $$;

create or replace function public.report_problem(
  p_reason text, p_comment text, p_answer_id bigint, p_question_log_id bigint,
  p_route text, p_medicine_id bigint, p_session_hash text, p_app_version text)
returns bigint
language plpgsql security definer set search_path = public, pg_temp
as $$
declare new_id bigint;
begin
  if p_reason not in ('wrong_medicine','wrong_form','out_of_date','confusing','unsafe','missing_info','other') then
    raise exception 'bad reason';
  end if;
  -- Light flood guard: at most 20 reports per session per hour.
  if (select count(*) from public.feedback
      where session_hash = p_session_hash and created_at > now() - interval '1 hour') >= 20 then
    raise exception 'too many reports';
  end if;
  insert into public.feedback
    (reason, message, answer_id, question_log_id, route, medicine_id, session_hash, app_version)
  values
    (p_reason, left(coalesce(p_comment, ''), 500),
     (select id from public.answers where id = p_answer_id),
     (select id from public.question_log where id = p_question_log_id),
     left(p_route, 20), p_medicine_id, left(p_session_hash, 40), left(p_app_version, 40))
  returning id into new_id;
  return new_id;
end $$;

revoke all on function public.log_question(text,bigint,text,text,bigint,real,text,integer,text,text,boolean) from public;
revoke all on function public.report_problem(text,text,bigint,bigint,text,bigint,text,text) from public;
grant execute on function public.log_question(text,bigint,text,text,bigint,real,text,integer,text,text,boolean) to anon, authenticated, service_role;
grant execute on function public.report_problem(text,text,bigint,bigint,text,bigint,text,text) to anon, authenticated, service_role;

-- 4. Kill switch (owner only: run in the SQL editor). RLS already refuses
--    is_stale rows and the app fetches each answer body live, so a pulled
--    answer stops being served on the next question.
--    select public.pull_answer(<answer_id>, <feedback_id or null>, 'why');
create or replace function public.pull_answer(p_answer_id bigint, p_feedback_id bigint default null, p_note text default null)
returns void
language plpgsql security definer set search_path = public, pg_temp
as $$
begin
  update public.answers
     set is_stale = true, stale_at = now(), stale_reason = 'pulled',
         review_note = concat_ws(' | ', review_note,
           'pulled ' || to_char(now(), 'YYYY-MM-DD') ||
           coalesce(': feedback #' || p_feedback_id, '') || coalesce(' ' || p_note, ''))
   where id = p_answer_id;
  if not found then raise exception 'answer % not found', p_answer_id; end if;
  if p_feedback_id is not null then
    update public.feedback set triage_status = 'pulled', triaged_at = now() where id = p_feedback_id;
  end if;
end $$;
revoke all on function public.pull_answer(bigint,bigint,text) from public, anon, authenticated;

-- 5. Weekly beta numbers (owner only). Eval traffic excluded.
create or replace view public.beta_weekly_stats with (security_invoker = true) as
with q as (
  select date_trunc('week', created_at)::date as week, * from public.question_log where not is_eval
), f as (
  select date_trunc('week', created_at)::date as week,
         count(*) as reports, count(*) filter (where answer_id is not null) as answer_reports
    from public.feedback group by 1
)
select q.week,
       count(*)                                                   as questions,
       count(distinct q.session_hash)                              as sessions,
       round(100.0 * count(*) filter (where q.route in ('answer','ask_form')) / nullif(count(*) filter (where q.medicine_id is not null or q.route in ('no_match','ask_medicine')), 0), 1) as matched_pct,
       round(100.0 * count(*) filter (where q.route = 'no_match') / nullif(count(*), 0), 1) as no_match_pct,
       count(*) filter (where q.route = 'emergency')               as emergency,
       count(*) filter (where q.route = 'unavailable')             as unavailable,
       percentile_cont(0.95) within group (order by q.latency_ms)  as p95_ms,
       coalesce(max(f.reports), 0)                                 as reports,
       round(100.0 * coalesce(max(f.answer_reports), 0) / nullif(count(*) filter (where q.route = 'answer'), 0), 2) as answers_reported_pct
  from q left join f on f.week = q.week
 group by q.week
 order by q.week desc;
revoke all on public.beta_weekly_stats from anon, authenticated;
