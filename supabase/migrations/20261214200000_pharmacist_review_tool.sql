-- Pharmacist review tool (public/review/). Applied to project tmwdtttwzwjeogtwaiht on 2026-12-14 (NZ), with Rommel's OK.
--
-- One signed-in pharmacist approves, edits, rejects or queries every item the
-- app can show: answers (CMI and data sheet), quiz questions, interaction
-- quotes (PR 6) and brand-switch explainers.
--
-- Security model
--   * Sign-in is Supabase Auth (magic link). Signing in proves an email only.
--   * Only emails in review.reviewers (active) can call anything below. The
--     check is done inside each function from the signed JWT, never from a
--     value the browser sends, and reviewed_by is set from that email.
--   * The functions are SECURITY DEFINER and granted to `authenticated` only;
--     `anon` cannot call them. The review schema is not exposed by the API.
--   * Nothing here loosens the public read rules: the app still only serves
--     rows with reviewed_at set and is_stale false.
--
-- Decisions (same words as pipeline/import_review.py)
--   OK      approve as shown            -> reviewed_at = now()
--   EDIT    approve with corrected text -> text saved, reviewed_at = now()
--   REJECT  wrong; never served         -> reviewed_at null
--   QUERY   needs discussion            -> reviewed_at null, note kept
--   RESET   undo a decision             -> back to the to-do list
-- Every decision is written to review_log with the text before and after.

create schema if not exists review;
revoke all on schema review from public, anon, authenticated;

-- ── who may review ──────────────────────────────────────────────────────────
create table if not exists review.reviewers (
  email         text primary key check (email = lower(email)),
  display_name  text not null,
  active        boolean not null default true,
  added_at      timestamptz not null default now()
);
revoke all on review.reviewers from public, anon, authenticated;

-- ── what to check first (from pill-ai-review-2026-12/pharmacist-queue.md) ───
-- A row matches one item (item_id) or every item of a medicine (medicine_id).
-- kind 'answer' covers data-sheet answers too.
create table if not exists review.priority (
  id           bigserial primary key,
  kind         text not null check (kind in ('answer', 'quiz', 'interaction', 'brand_switch')),
  item_id      bigint,
  medicine_id  bigint,
  priority     smallint not null check (priority between 1 and 9),
  reason       text not null,
  check ((item_id is null) <> (medicine_id is null))
);
revoke all on review.priority from public, anon, authenticated;

-- ── audit trail for every kind ──────────────────────────────────────────────
alter table public.review_log add column if not exists item_kind text not null default 'answer';
alter table public.review_log add column if not exists item_id bigint;
alter table public.review_log alter column answer_id drop not null;
update public.review_log set item_id = answer_id where item_id is null and item_kind = 'answer';
create index if not exists review_log_item on public.review_log (item_kind, item_id);

alter table public.brand_switches add column if not exists review_decision text;
alter table public.brand_switches add column if not exists review_note text;

-- ── helpers (private schema) ────────────────────────────────────────────────
create or replace function review.who() returns text
language plpgsql stable security definer set search_path = public, review as $$
declare
  e text := lower(coalesce(auth.jwt() ->> 'email', ''));
  r text;
begin
  select email into r from review.reviewers where email = e and active;
  if r is null then
    raise exception 'Not a reviewer' using errcode = '42501';
  end if;
  return r;
end $$;

create or replace function review.intent_rank(i text) returns int
language sql immutable as $$
  select coalesce(array_position(array['dose','stopping','missed_dose','side_effects','how_to_take',
                                       'alcohol','driving','first_week','used_for','storage_travel'], i), 99)
$$;

create or replace function review.prio(p_kind text, p_item bigint, p_med bigint, out priority int, out reason text)
language sql stable as $$
  select p.priority::int, string_agg(p.reason, ' ' order by p.priority, p.id)
  from review.priority p
  where p.kind = p_kind and (p.item_id = p_item or p.medicine_id = p_med)
  group by p.priority order by p.priority limit 1
$$;

-- Rows of one kind as (id, medicine, subtitle, tier, status, priority, reason, sort).
-- Interactions are read dynamically so this works before PR 6's table exists.
create or replace function review.rows(p_kind text)
returns table (id bigint, medicine text, subtitle text, tier int, status text,
               priority int, reason text, sort1 int, sort2 text)
language plpgsql stable security definer set search_path = public, review as $$
begin
  if p_kind in ('answer', 'datasheet') then
    return query
      select a.id, m.generic_name, a.intent || coalesce(' · ' || a.form_group, ''), m.risk_tier::int,
             case when a.is_stale then 'stale'
                  when a.reviewed_at is not null then 'done'
                  when a.review_decision = 'REJECT' then 'rejected'
                  when a.review_decision = 'QUERY' then 'query'
                  else 'todo' end,
             coalesce(pr.priority, 10 + coalesce(m.risk_tier, 3)), pr.reason,
             review.intent_rank(a.intent), m.generic_name
      from answers a
      join medicines m on m.id = a.medicine_id
      left join cmi_documents d on d.source_url = a.source_url
      left join lateral review.prio('answer', a.id, a.medicine_id) pr on true
      where a.generated_by is not null and a.generated_by <> 'raw-section'
        and (case when coalesce(d.source_type, '') = 'datasheet' then 'datasheet' else 'answer' end) = p_kind;
  elsif p_kind = 'quiz' then
    return query
      select q.id, m.generic_name, left(q.question, 140), m.risk_tier::int,
             case when q.is_stale then 'stale'
                  when q.reviewed_at is not null then 'done'
                  when q.review_decision = 'REJECT' then 'rejected'
                  when q.review_decision = 'QUERY' then 'query'
                  else 'todo' end,
             coalesce(pr.priority, 10 + coalesce(m.risk_tier, 3)), pr.reason, 0, m.generic_name
      from quiz_questions q
      join medicines m on m.id = q.medicine_id
      left join lateral review.prio('quiz', q.id, q.medicine_id) pr on true;
  elsif p_kind = 'brand_switch' then
    return query
      select b.id, m.generic_name, coalesce(b.old_brand, '?') || ' → ' || coalesce(b.new_brand, '?'), m.risk_tier::int,
             case when b.reviewed_at is not null then 'done'
                  when b.review_decision = 'REJECT' then 'rejected'
                  when b.review_decision = 'QUERY' then 'query'
                  else 'todo' end,
             coalesce(pr.priority, 10 + coalesce(m.risk_tier, 3)), pr.reason, 0, m.generic_name
      from brand_switches b
      join medicines m on m.id = b.medicine_id
      left join lateral review.prio('brand_switch', b.id, b.medicine_id) pr on true;
  elsif p_kind = 'interaction' then
    if to_regclass('public.interaction_mentions') is null then
      return;
    end if;
    return query execute $q$
      select i.id, m1.generic_name, 'mentions ' || m2.generic_name || ' (' || i.match_kind || ')',
             least(coalesce(m1.risk_tier, 3), coalesce(m2.risk_tier, 3))::int,
             case when i.is_stale then 'stale'
                  when i.reviewed_at is not null then 'done'
                  when i.review_decision = 'REJECT' then 'rejected'
                  when i.review_note like 'QUERY:%' then 'query'
                  else 'todo' end,
             coalesce(pr.priority, 10 + least(coalesce(m1.risk_tier, 3), coalesce(m2.risk_tier, 3))), pr.reason,
             case when i.match_kind = 'name' then 0 else 1 end, m1.generic_name || ' / ' || m2.generic_name
      from interaction_mentions i
      join medicines m1 on m1.id = i.leaflet_medicine_id
      join medicines m2 on m2.id = i.other_medicine_id
      left join lateral review.prio('interaction', i.id, i.leaflet_medicine_id) pr on true $q$;
  else
    raise exception 'Unknown kind %', p_kind using errcode = '22023';
  end if;
end $$;

revoke all on all functions in schema review from public, anon, authenticated;

-- ── API (public schema, signed-in reviewers only) ───────────────────────────
create or replace function public.review_me() returns json
language plpgsql stable security definer set search_path = public, review as $$
declare e text := review.who(); n text;
begin
  select display_name into n from review.reviewers where email = e;
  return json_build_object('email', e, 'name', n);
end $$;

create or replace function public.review_stats() returns json
language plpgsql stable security definer set search_path = public, review as $$
declare k text; j jsonb := '{}'::jsonb; e text := review.who();
begin
  foreach k in array array['answer', 'datasheet', 'quiz', 'interaction', 'brand_switch'] loop
    j := j || jsonb_build_object(k, (
      select jsonb_build_object('total', count(*),
        'todo', count(*) filter (where status = 'todo'),
        'done', count(*) filter (where status = 'done'),
        'rejected', count(*) filter (where status = 'rejected'),
        'query', count(*) filter (where status = 'query'),
        'stale', count(*) filter (where status = 'stale'),
        'urgent_todo', count(*) filter (where status = 'todo' and priority < 10))
      from review.rows(k)));
  end loop;
  -- Decisions this reviewer made today (NZ time), all kinds together.
  j := j || jsonb_build_object('today', (select count(*) from review_log l where l.reviewer = e
          and l.imported_at >= (date_trunc('day', now() at time zone 'Pacific/Auckland') at time zone 'Pacific/Auckland')));
  return j::json;
end $$;

-- One page of the list. p_status: todo | query | rejected | done | stale | all
create or replace function public.review_queue(p_kind text, p_status text default 'todo',
    p_search text default null, p_tier int default null, p_offset int default 0, p_limit int default 50)
returns json
language plpgsql stable security definer set search_path = public, review as $$
declare res json;
begin
  perform review.who();
  select coalesce(json_agg(r), '[]'::json) into res from (
    select id, medicine, subtitle, tier, status, priority, reason
    from review.rows(p_kind)
    where (p_status = 'all' or status = p_status)
      and (p_tier is null or tier = p_tier)
      and (coalesce(p_search, '') = '' or medicine ilike '%' || p_search || '%' or subtitle ilike '%' || p_search || '%'
           or id::text = p_search)
    order by priority, tier nulls last, sort2, sort1, id
    offset greatest(p_offset, 0) limit least(greatest(p_limit, 1), 200)
  ) r;
  return res;
end $$;

-- Leaflet sections for a document, with the ones the item was built from first.
create or replace function review.sections(p_doc bigint, p_keys text[])
returns json language sql stable as $$
  select coalesce(json_agg(json_build_object('heading', s.heading, 'key', s.section_key, 'body', s.body,
                                              'used', s.section_key = any(coalesce(p_keys, '{}')))
                            order by (s.section_key = any(coalesce(p_keys, '{}'))) desc, s.ordinal), '[]'::json)
  from cmi_sections s where s.document_id = p_doc
$$;
revoke all on function review.sections(bigint, text[]) from public, anon, authenticated;

create or replace function review.intent_sections(i text) returns text[]
language sql immutable as $$
  select case i
    when 'used_for' then array['used_for']
    when 'dose' then array['dose']
    when 'missed_dose' then array['dose']
    when 'how_to_take' then array['dose']
    when 'side_effects' then array['side_effects']
    when 'storage_travel' then array['storage']
    when 'stopping' then array['dose', 'warnings']
    when 'first_week' then array['dose', 'side_effects', 'warnings']
    else array['warnings', 'side_effects'] end
$$;

-- Everything the screen needs for one item. `version` is echoed back on
-- decide so a row changed by the weekly refresh in the meantime is refused.
create or replace function public.review_item(p_kind text, p_id bigint) returns json
language plpgsql stable security definer set search_path = public, review as $$
declare res json; doc record; pr record;
begin
  perform review.who();
  if p_kind in ('answer', 'datasheet') then
    select a.*, m.generic_name, m.risk_tier, m.key as med_key into strict doc
      from answers a join medicines m on m.id = a.medicine_id where a.id = p_id;
    select * into pr from review.prio('answer', p_id, doc.medicine_id);
    select json_build_object(
      'kind', p_kind, 'id', doc.id, 'medicine', doc.generic_name, 'tier', doc.risk_tier,
      'intent', doc.intent, 'form_group', doc.form_group, 'lang', doc.lang,
      'text', json_build_object('body', doc.body),
      'is_stale', doc.is_stale, 'stale_reason', doc.stale_reason,
      'reviewed_at', doc.reviewed_at, 'reviewed_by', doc.reviewed_by,
      'decision', doc.review_decision, 'note', doc.review_note,
      'priority', pr.priority, 'reason', pr.reason, 'generated_by', doc.generated_by,
      'source', (select json_build_object('url', d.source_url, 'type', d.source_type, 'date', d.cmi_version_date,
                                          'withdrawn', d.withdrawn_at is not null,
                                          'sections', review.sections(d.id, coalesce(doc.source_sections, review.intent_sections(doc.intent))))
                 from cmi_documents d where d.source_url = doc.source_url limit 1),
      'siblings', (select json_agg(json_build_object('id', s.id, 'intent', s.intent, 'form_group', s.form_group) order by review.intent_rank(s.intent))
                   from answers s where s.medicine_id = doc.medicine_id and s.id <> doc.id
                     and s.generated_by <> 'raw-section'),
      'version', md5(coalesce(doc.body, '')))
    into res;
  elsif p_kind = 'quiz' then
    select q.*, m.generic_name, m.risk_tier into strict doc
      from quiz_questions q join medicines m on m.id = q.medicine_id where q.id = p_id;
    select * into pr from review.prio('quiz', p_id, doc.medicine_id);
    select json_build_object(
      'kind', p_kind, 'id', doc.id, 'medicine', doc.generic_name, 'tier', doc.risk_tier,
      'text', json_build_object('question', doc.question, 'choices', doc.choices,
                                'correct_index', doc.correct_index, 'explanation', doc.explanation),
      'is_stale', doc.is_stale, 'stale_reason', doc.stale_reason,
      'reviewed_at', doc.reviewed_at, 'reviewed_by', doc.reviewed_by,
      'decision', doc.review_decision, 'note', doc.review_note,
      'priority', pr.priority, 'reason', pr.reason, 'generated_by', doc.generated_by,
      'source', (select json_build_object('url', d.source_url, 'type', d.source_type, 'date', d.cmi_version_date,
                                          'sections', review.sections(d.id, doc.source_sections))
                 from cmi_documents d where d.source_url = doc.source_url limit 1),
      'version', md5(concat_ws('|', doc.question, array_to_string(doc.choices, '|'), doc.correct_index, doc.explanation)))
    into res;
  elsif p_kind = 'brand_switch' then
    select b.*, m.generic_name, m.risk_tier into strict doc
      from brand_switches b join medicines m on m.id = b.medicine_id where b.id = p_id;
    select * into pr from review.prio('brand_switch', p_id, doc.medicine_id);
    select json_build_object(
      'kind', p_kind, 'id', doc.id, 'medicine', doc.generic_name, 'tier', doc.risk_tier,
      'old_brand', doc.old_brand, 'new_brand', doc.new_brand, 'product', doc.product,
      'change_window', doc.change_window,
      'text', json_build_object('explainer', doc.explainer),
      'is_stale', false, 'reviewed_at', doc.reviewed_at, 'reviewed_by', doc.reviewed_by,
      'decision', doc.review_decision, 'note', doc.review_note,
      'priority', pr.priority, 'reason', pr.reason, 'generated_by', doc.generated_by,
      'source', json_build_object('url', doc.notice_url, 'type', 'pharmac_notice', 'title', doc.notice_title,
                                  'date', doc.notice_fetched_at, 'sections', '[]'::json),
      'version', md5(coalesce(doc.explainer, '')))
    into res;
  elsif p_kind = 'interaction' then
    if to_regclass('public.interaction_mentions') is null then
      raise exception 'Interaction checker is not installed yet' using errcode = '22023';
    end if;
    execute $q$
      select json_build_object(
        'kind', 'interaction', 'id', i.id, 'medicine', m1.generic_name, 'other_medicine', m2.generic_name,
        'tier', least(coalesce(m1.risk_tier, 3), coalesce(m2.risk_tier, 3)),
        'matched_term', i.matched_term, 'match_kind', i.match_kind,
        'text', json_build_object('quote', i.quote),
        'is_stale', i.is_stale, 'stale_reason', i.stale_reason,
        'reviewed_at', i.reviewed_at, 'reviewed_by', i.reviewed_by,
        'decision', case when i.review_note like 'QUERY:%' and i.review_decision is null then 'QUERY' else i.review_decision end,
        'note', i.review_note,
        'priority', (review.prio('interaction', i.id, i.leaflet_medicine_id)).priority,
        'reason', (review.prio('interaction', i.id, i.leaflet_medicine_id)).reason,
        'generated_by', i.generated_by,
        'source', (select json_build_object('url', d.source_url, 'type', d.source_type, 'date', d.cmi_version_date,
                                            'sections', review.sections(d.id, array['warnings']))
                   from cmi_documents d where d.id = i.document_id),
        'version', md5(i.quote))
      from interaction_mentions i
      join medicines m1 on m1.id = i.leaflet_medicine_id
      join medicines m2 on m2.id = i.other_medicine_id
      where i.id = $1 $q$ into res using p_id;
    if res is null then raise exception 'Not found' using errcode = 'P0002'; end if;
  else
    raise exception 'Unknown kind %', p_kind using errcode = '22023';
  end if;
  return res;
exception when no_data_found then
  raise exception 'Not found' using errcode = 'P0002';
end $$;

-- Record a decision. p_text is only read for EDIT:
--   answer/datasheet {body}; quiz {question, choices[4], correct_index, explanation};
--   brand_switch {explainer}. Interaction quotes are verbatim leaflet text and
--   cannot be edited (approve or reject only).
create or replace function public.review_decide(p_kind text, p_id bigint, p_decision text,
    p_version text, p_note text default null, p_text jsonb default null) returns json
language plpgsql volatile security definer set search_path = public, review as $$
declare
  who text := review.who();
  dec text := upper(coalesce(p_decision, ''));
  note text := nullif(btrim(coalesce(p_note, '')), '');
  publish boolean;
  r record;
  before text; after text;
  cur_version text;
  ch text[];
begin
  if dec not in ('OK', 'EDIT', 'REJECT', 'QUERY', 'RESET') then
    raise exception 'Decision must be OK, EDIT, REJECT, QUERY or RESET' using errcode = '22023';
  end if;
  if dec = 'QUERY' and note is null then
    raise exception 'Add a note saying what needs checking' using errcode = '22023';
  end if;
  publish := dec in ('OK', 'EDIT');

  if p_kind in ('answer', 'datasheet') then
    select * into r from answers where id = p_id for update;
    if not found then raise exception 'Not found' using errcode = 'P0002'; end if;
    if r.generated_by is null or r.generated_by = 'raw-section' then
      raise exception 'This row is raw leaflet text, not an answer, and can never be published' using errcode = '22023';
    end if;
    cur_version := md5(coalesce(r.body, ''));
    before := r.body; after := r.body;
    if dec = 'EDIT' then
      after := btrim(coalesce(p_text ->> 'body', ''));
      if after = '' then raise exception 'EDIT needs the corrected text' using errcode = '22023'; end if;
    end if;
  elsif p_kind = 'quiz' then
    select * into r from quiz_questions where id = p_id for update;
    if not found then raise exception 'Not found' using errcode = 'P0002'; end if;
    cur_version := md5(concat_ws('|', r.question, array_to_string(r.choices, '|'), r.correct_index, r.explanation));
    before := json_build_object('question', r.question, 'choices', r.choices, 'correct_index', r.correct_index, 'explanation', r.explanation)::text;
    after := before;
    if dec = 'EDIT' then
      if p_text is null or jsonb_typeof(p_text -> 'choices') <> 'array' or jsonb_array_length(p_text -> 'choices') <> 4
         or coalesce(btrim(p_text ->> 'question'), '') = '' or coalesce(btrim(p_text ->> 'explanation'), '') = ''
         or (p_text ->> 'correct_index') is null or (p_text ->> 'correct_index')::int not between 0 and 3 then
        raise exception 'EDIT needs a question, 4 choices, the correct one and an explanation' using errcode = '22023';
      end if;
      select array_agg(btrim(c) order by o) into ch from jsonb_array_elements_text(p_text -> 'choices') with ordinality t(c, o);
      if exists (select 1 from unnest(ch) c where c = '') then
        raise exception 'All 4 choices need text' using errcode = '22023';
      end if;
      after := json_build_object('question', btrim(p_text ->> 'question'), 'choices', ch,
                                 'correct_index', (p_text ->> 'correct_index')::int,
                                 'explanation', btrim(p_text ->> 'explanation'))::text;
    end if;
  elsif p_kind = 'brand_switch' then
    select * into r from brand_switches where id = p_id for update;
    if not found then raise exception 'Not found' using errcode = 'P0002'; end if;
    cur_version := md5(coalesce(r.explainer, ''));
    before := r.explainer; after := r.explainer;
    if dec = 'EDIT' then
      after := btrim(coalesce(p_text ->> 'explainer', ''));
      if after = '' then raise exception 'EDIT needs the corrected text' using errcode = '22023'; end if;
    end if;
  elsif p_kind = 'interaction' then
    if to_regclass('public.interaction_mentions') is null then
      raise exception 'Interaction checker is not installed yet' using errcode = '22023';
    end if;
    if dec = 'EDIT' then
      raise exception 'Interaction quotes are word for word from the leaflet. Approve or reject them.' using errcode = '22023';
    end if;
    execute 'select id, quote, is_stale from public.interaction_mentions where id = $1 for update' into r using p_id;
    if r.id is null then raise exception 'Not found' using errcode = 'P0002'; end if;
    cur_version := md5(r.quote);
    before := r.quote; after := r.quote;
  else
    raise exception 'Unknown kind %', p_kind using errcode = '22023';
  end if;

  if p_version is distinct from cur_version then
    raise exception 'This item changed since you opened it. Reload it and check again.' using errcode = '40001';
  end if;
  if publish and p_kind <> 'brand_switch' then
    if r.is_stale then
      raise exception 'The leaflet changed after this was written, so it is stale and cannot be approved. Reject or query it.' using errcode = '22023';
    end if;
  end if;

  if p_kind in ('answer', 'datasheet') then
    update answers set
      body = after,
      review_decision = case when dec = 'RESET' then null else dec end,
      review_note = case when dec = 'RESET' then null else note end,
      reviewed_by = case when publish then who end,
      reviewed_at = case when publish then now() end
    where id = p_id;
  elsif p_kind = 'quiz' then
    update quiz_questions set
      question = (after::json ->> 'question'),
      choices = array(select json_array_elements_text(after::json -> 'choices')),
      correct_index = (after::json ->> 'correct_index')::smallint,
      explanation = (after::json ->> 'explanation'),
      review_decision = case when dec = 'RESET' then null else dec end,
      review_note = case when dec = 'RESET' then null else note end,
      reviewed_by = case when publish then who end,
      reviewed_at = case when publish then now() end
    where id = p_id;
  elsif p_kind = 'brand_switch' then
    update brand_switches set
      explainer = after,
      review_decision = case when dec = 'RESET' then null else dec end,
      review_note = case when dec = 'RESET' then null else note end,
      reviewed_by = case when publish then who end,
      reviewed_at = case when publish then now() end
    where id = p_id;
  else
    execute $q$
      update public.interaction_mentions set
        review_decision = case $1 when 'OK' then 'APPROVE' when 'REJECT' then 'REJECT' end,
        review_note = case when $1 = 'RESET' then null
                           when $1 = 'QUERY' then 'QUERY: ' || $2 else $2 end,
        reviewed_by = case when $1 = 'OK' then $3 end,
        reviewed_at = case when $1 = 'OK' then now() end
      where id = $4 $q$ using dec, note, who, p_id;
  end if;

  insert into review_log (answer_id, item_kind, item_id, decision, note, reviewer, body_before, body_after)
  values (case when p_kind in ('answer', 'datasheet') then p_id end,
          case when p_kind = 'datasheet' then 'answer' else p_kind end,
          p_id, dec, note, who, before, after);

  return json_build_object('ok', true, 'kind', p_kind, 'id', p_id, 'decision', dec);
end $$;

-- Recent decisions by this reviewer, newest first (the "history" panel).
create or replace function public.review_history(p_limit int default 50) returns json
language plpgsql stable security definer set search_path = public, review as $$
declare e text := review.who(); res json;
begin
  select coalesce(json_agg(r), '[]'::json) into res from (
    select l.item_kind as kind, coalesce(l.item_id, l.answer_id) as id, l.decision, l.note, l.imported_at as at
    from review_log l where l.reviewer = e
    order by l.imported_at desc, l.id desc limit least(greatest(p_limit, 1), 200)) r;
  return res;
end $$;

revoke all on function public.review_me(), public.review_stats(),
  public.review_queue(text, text, text, int, int, int), public.review_item(text, bigint),
  public.review_decide(text, bigint, text, text, text, jsonb), public.review_history(int)
  from public, anon;
grant execute on function public.review_me(), public.review_stats(),
  public.review_queue(text, text, text, int, int, int), public.review_item(text, bigint),
  public.review_decide(text, bigint, text, text, text, jsonb), public.review_history(int)
  to authenticated;

-- ── seed the risk queue ─────────────────────────────────────────────────────
-- Only rows that exist are added, so re-running is harmless (it replaces them).
delete from review.priority;

insert into review.priority (kind, item_id, priority, reason)
select 'answer', a.id, v.p, v.reason
from (values
  (1341::bigint, 1, 'Methotrexate: "once a week" safety text was added from the CMI. Confirm the wording.'),
  (515, 1, 'Codeine: under-12 and post-tonsillectomy contraindication was restored after regeneration. Confirm.'),
  (1466, 1, 'Buprenorphine with naloxone: 32 mg maximum and under-the-tongue text were added. Confirm.'),
  (1268, 1, 'Lorazepam: dose figure was added from the CMI. Confirm.'),
  (476, 1, 'Clonazepam: oral dosing text sat in the injection slot before. Check the form is right.'),
  (1253, 2, 'Lithium: no dehydration or NSAID warning. Add if missing.'),
  (1254, 2, 'Lithium: no dehydration or NSAID warning. Add if missing.'),
  (1325, 2, 'Metformin: no sick-day rule. Add if missing.'),
  (1326, 2, 'Metformin: no sick-day rule. Add if missing.'),
  (1010, 2, 'Gliclazide: no hypo action. Add if missing.'),
  (262, 2, 'Humulin: no unconscious-hypo advice. Add if missing.'),
  (1647, 2, 'Paracetamol with codeine: no warning about other paracetamol products.'),
  (2007, 2, 'Tacrolimus: no dose and no "stay on the same brand".'),
  (130, 2, 'Apixaban: says "no antidote". Check against the current Eliquis data sheet.'),
  (2088, 2, 'Theophylline: two conflicting child regimens. Choose one.'),
  (1899, 2, 'Salbutamol: no "call 111" for a severe attack.'),
  (1896, 2, 'Salbutamol: no "call 111" for a severe attack.'),
  (1345, 2, 'Methotrexate used for: leaves out RA and IBD.'),
  (237, 3, 'Could not be regenerated. Rewrite by hand (EDIT) or reject.'),
  (342, 3, 'Could not be regenerated. Rewrite by hand (EDIT) or reject.'),
  (467, 3, 'Could not be regenerated. Rewrite by hand (EDIT) or reject.'),
  (1732, 3, 'Could not be regenerated (Noxafil removed from Medsafe). Rewrite by hand or reject.')
) v(id, p, reason)
join answers a on a.id = v.id;

insert into review.priority (kind, medicine_id, priority, reason)
select k.kind, m.id, v.p, v.reason
from (values
  ('^warfarin', 1, 'Warfarin: check each answer uses one brand (Coumadin or Marevan) and that INR, interactions and major-bleeding advice are there.'),
  ('^(insulin|biosynthetic-human-insulin)', 1, 'Insulin was split into separate medicines: check dose and side effects come from the same insulin.'),
  ('^(carboprost|dinoprostone|dactinomycin|oxytocin|insulin-detemir|buprenorphine-with-naloxone|carbamazepine|ibuprofen-with-codeine)$', 1, 'Re-tiered to tier 1 (was tier 3 because of naming). Review as tier 1.'),
  ('^(methadone|morphine|oxycodone)', 2, 'Opioid: check overdose signs and the alcohol / benzodiazepine warning are there.')
) v(pat, p, reason)
cross join (values ('answer'), ('quiz'), ('interaction')) k(kind)
join medicines m on m.key ~ v.pat;
