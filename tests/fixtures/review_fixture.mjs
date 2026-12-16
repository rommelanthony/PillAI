// In-memory Postgres with a tiny Pill-AI schema and the review migration
// applied. Used by tests/review_db.test.mjs.
import { PGlite } from '@electric-sql/pglite';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';

export async function makeReviewDb() {
  const db = new PGlite();
  await db.exec(`create role anon; create role authenticated;
    create schema auth;
    create function auth.jwt() returns jsonb language sql stable as
      $$ select coalesce(nullif(current_setting('request.jwt.claims', true), ''), '{}')::jsonb $$;
    grant usage on schema auth to anon, authenticated;
    grant execute on function auth.jwt() to anon, authenticated;
    create table public.medicines (id bigint primary key, key text, generic_name text, is_active boolean default true, risk_tier smallint);
    create table public.cmi_documents (id bigint primary key, medicine_id bigint, source_url text, source_type text,
      cmi_version_date date, withdrawn_at timestamptz);
    create table public.cmi_sections (id bigserial primary key, document_id bigint, ordinal int, heading text, section_key text, body text);
    create table public.answers (id bigint primary key, medicine_id bigint, intent text, lang text default 'en', body text,
      source_url text, generated_by text, reviewed_by text, reviewed_at timestamptz, is_stale boolean default false,
      form_group text, review_decision text, review_note text, stale_reason text, source_sections text[]);
    create table public.quiz_questions (id bigint primary key, medicine_id bigint, question text, choices text[] check (array_length(choices,1)=4),
      correct_index smallint, explanation text, source_url text, source_sections text[], generated_by text,
      reviewed_at timestamptz, reviewed_by text, review_decision text, review_note text, is_stale boolean default false, stale_reason text);
    create table public.brand_switches (id bigint primary key, medicine_id bigint, old_brand text, new_brand text, product text,
      change_window text, notice_url text, notice_title text, notice_fetched_at timestamptz, explainer text, generated_by text,
      reviewed_at timestamptz, reviewed_by text);
    create table public.review_log (id bigserial primary key, answer_id bigint not null, decision text not null, note text,
      reviewer text, body_before text, body_after text, imported_at timestamptz not null default now());
    create table public.interaction_mentions (id bigserial primary key, leaflet_medicine_id bigint, other_medicine_id bigint,
      document_id bigint, source_url text, quote text, matched_term text, match_kind text, generated_by text,
      reviewed_at timestamptz, reviewed_by text, review_decision text check (review_decision in ('APPROVE','REJECT')),
      review_note text, is_stale boolean default false, stale_reason text);
    insert into medicines values (434,'methotrexate','Methotrexate',true,1),(734,'warfarin-sodium','Warfarin Sodium',true,1),
      (2,'ibuprofen','Ibuprofen',true,3),(9,'allopurinol','Allopurinol',true,3);
    insert into cmi_documents values (10,434,'u/chexate.pdf','cmi',null,null),(11,734,'u/marevan.pdf','cmi',null,null),
      (12,9,'u/DS_allo.pdf','datasheet',null,null);
    insert into cmi_sections (document_id, ordinal, heading, section_key, body) values
      (10,0,'Why am I taking Chexate?','used_for','For RA.'),(10,1,'How much to take','dose','Take ONCE A WEEK. 7.5 mg.'),
      (11,0,'Other medicines','warnings','Tell your doctor if you take ibuprofen.');
    insert into answers (id, medicine_id, intent, body, source_url, generated_by) values
      (1341,434,'dose','Take once a week.','u/chexate.pdf','gpt'),
      (1345,434,'used_for','For arthritis.','u/chexate.pdf','gpt'),
      (5,734,'dose','Warfarin dose.','u/marevan.pdf','gpt'),
      (6,734,'used_for','Raw text','u/marevan.pdf','raw-section'),
      (17951,9,'dose','Allopurinol dose.','u/DS_allo.pdf','gpt+datasheet');
    update answers set is_stale = true where id = 5;
    insert into quiz_questions values (1,434,'How often?',array['Daily','Weekly','Monthly','Never'],1,'Once a week.','u/chexate.pdf',
      array['dose'],'gpt',null,null,null,null,false,null);
    insert into brand_switches (id, medicine_id, old_brand, new_brand, explainer) values (1,734,'Coumadin','Marevan','Looks different.');
    insert into interaction_mentions (leaflet_medicine_id, other_medicine_id, document_id, source_url, quote, matched_term, match_kind, generated_by)
      values (734,2,11,'u/marevan.pdf','Tell your doctor if you take ibuprofen.','ibuprofen','name','t');`);
  await db.exec(fs.readFileSync(fileURLToPath(new URL('../../supabase/migrations/20261214200000_pharmacist_review_tool.sql', import.meta.url)), 'utf8'));
  await db.exec(`grant usage on schema public to anon, authenticated;
    insert into review.reviewers (email, display_name) values ('pharm@example.nz', 'Test Pharmacist');
    insert into review.reviewers (email, display_name, active) values ('old@example.nz', 'Former', false);`);
  return db;
}
