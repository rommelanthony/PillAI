-- Cheer Squad (peer support) without Firebase.
--
-- Privacy rules this schema keeps:
--   * No accounts. A phone makes a random secret once and keeps it; the
--     database stores only its SHA-256, so a leaked table cannot be used to
--     act as anyone.
--   * The only personal detail is a nickname the person picks.
--   * No medicine names, doses, times or free text. A cheer is a kind plus a
--     preset message key; the words live in the app, in each language.
--   * Events are deleted after 30 days, invites after they expire, and a
--     person can delete themselves (and every link and event) at any time.
--
-- Older, empty cheer_links / cheer_events tables from an earlier Firebase-era
-- design exist in this database (auth.uid() based, with free-text messages).
-- Nothing uses them; these tables use different names so they can be dropped
-- separately.
--
-- Tables have RLS on and no policies, and anon/authenticated lose all table
-- rights: the only way in is the security-definer functions below, each of
-- which first turns the caller's secret into their member id.

create table if not exists public.cheer_members (
  id            uuid primary key default gen_random_uuid(),
  secret_hash   bytea not null unique,
  nickname      text  check (nickname is null or char_length(nickname) between 1 and 30),
  created_at    timestamptz not null default now(),
  last_seen_at  timestamptz not null default now(),
  failed_joins  smallint not null default 0,
  failed_since  timestamptz
);

create table if not exists public.cheer_invites (
  code         text primary key check (code ~ '^[A-HJ-NP-Z2-9]{6}$'),
  owner_id     uuid not null references public.cheer_members(id) on delete cascade,
  created_at   timestamptz not null default now(),
  expires_at   timestamptz not null
);
create index if not exists cheer_invites_owner on public.cheer_invites (owner_id);

-- One row per pair, smaller id first.
create table if not exists public.cheer_pairs (
  a           uuid not null references public.cheer_members(id) on delete cascade,
  b           uuid not null references public.cheer_members(id) on delete cascade,
  created_at  timestamptz not null default now(),
  primary key (a, b),
  check (a < b)
);
create index if not exists cheer_pairs_b on public.cheer_pairs (b);

create table if not exists public.cheer_messages (
  id          bigserial primary key,
  from_id     uuid not null references public.cheer_members(id) on delete cascade,
  to_id       uuid not null references public.cheer_members(id) on delete cascade,
  kind        text not null check (kind in ('CHEER','NUDGE','CHECKED','NUDGE_REQUEST','CHEER_REQUEST')),
  preset      text check (preset is null or preset ~ '^[a-z_]{1,24}$'),
  milestone   smallint check (milestone is null or milestone in (25, 50, 75, 100)),
  created_at  timestamptz not null default now(),
  read_at     timestamptz
);
create index if not exists cheer_messages_to on public.cheer_messages (to_id, created_at desc);
create index if not exists cheer_messages_from on public.cheer_messages (from_id, created_at desc);

alter table public.cheer_members enable row level security;
alter table public.cheer_invites enable row level security;
alter table public.cheer_pairs   enable row level security;
alter table public.cheer_messages  enable row level security;
revoke all on public.cheer_members, public.cheer_invites, public.cheer_pairs, public.cheer_messages from anon, authenticated;
revoke all on sequence public.cheer_messages_id_seq from anon, authenticated;

-- ---------------------------------------------------------------------------
-- Helpers (not callable by the app)

create or replace function public.cheer_me(p_secret text, p_create boolean default false)
returns uuid language plpgsql security definer set search_path = public, extensions as $$
declare
  h bytea;
  me uuid;
begin
  if p_secret is null or char_length(p_secret) < 32 or char_length(p_secret) > 128 then
    raise exception 'bad_secret' using errcode = '22023';
  end if;
  h := extensions.digest(p_secret, 'sha256');
  update cheer_members set last_seen_at = now() where secret_hash = h returning id into me;
  if me is null and p_create then
    insert into cheer_members (secret_hash) values (h) returning id into me;
  end if;
  if me is null then
    raise exception 'not_member' using errcode = '22023';
  end if;
  return me;
end $$;

create or replace function public.cheer_linked(x uuid, y uuid)
returns boolean language sql stable security definer set search_path = public as $$
  select exists (select 1 from cheer_pairs where a = least(x, y) and b = greatest(x, y));
$$;

-- Housekeeping, run on the way through: old events, expired invites, and
-- members with no links who have not opened the app in 180 days.
create or replace function public.cheer_tidy()
returns void language sql security definer set search_path = public as $$
  delete from cheer_messages  where created_at < now() - interval '30 days';
  delete from cheer_invites where expires_at < now();
  delete from cheer_members m
   where m.last_seen_at < now() - interval '180 days'
     and not exists (select 1 from cheer_pairs l where l.a = m.id or l.b = m.id);
$$;

revoke all on function public.cheer_me(text, boolean), public.cheer_linked(uuid, uuid), public.cheer_tidy() from public, anon, authenticated;

-- ---------------------------------------------------------------------------
-- App-facing functions. All take the caller's secret first.

-- Set (or change) my nickname. Creates me on first use.
create or replace function public.cheer_set_nickname(p_secret text, p_nickname text)
returns jsonb language plpgsql security definer set search_path = public as $$
declare
  me uuid := cheer_me(p_secret, true);
  n text := btrim(regexp_replace(coalesce(p_nickname, ''), '\s+', ' ', 'g'));
begin
  if char_length(n) < 1 or char_length(n) > 30 then
    raise exception 'bad_nickname' using errcode = '22023';
  end if;
  update cheer_members set nickname = n where id = me;
  return jsonb_build_object('ok', true, 'nickname', n);
end $$;

-- Make a 6-character invite code, valid 48 hours, one use. A member holds at
-- most 3 live codes; asking again replaces the oldest.
create or replace function public.cheer_create_invite(p_secret text)
returns jsonb language plpgsql security definer set search_path = public as $$
declare
  me uuid := cheer_me(p_secret, false);
  alphabet constant text := 'ABCDEFGHJKMNPQRSTUVWXYZ23456789';
  c text;
  tries int := 0;
  exp timestamptz := now() + interval '48 hours';
begin
  if (select nickname from cheer_members where id = me) is null then
    raise exception 'no_nickname' using errcode = '22023';
  end if;
  perform cheer_tidy();
  delete from cheer_invites where code in (
    select code from cheer_invites where owner_id = me order by created_at desc offset 2);
  loop
    c := '';
    for i in 1..6 loop
      c := c || substr(alphabet, 1 + floor(random() * length(alphabet))::int, 1);
    end loop;
    begin
      insert into cheer_invites (code, owner_id, expires_at) values (c, me, exp);
      exit;
    exception when unique_violation then
      tries := tries + 1;
      if tries > 5 then raise; end if;
    end;
  end loop;
  return jsonb_build_object('code', c, 'expires_at', exp);
end $$;

-- Redeem a friend's code: links us both ways. Ten wrong codes in an hour
-- locks joining for the rest of that hour.
create or replace function public.cheer_join(p_secret text, p_code text)
returns jsonb language plpgsql security definer set search_path = public as $$
declare
  me uuid := cheer_me(p_secret, false);
  m cheer_members%rowtype;
  inv cheer_invites%rowtype;
begin
  select * into m from cheer_members where id = me for update;
  if m.nickname is null then
    raise exception 'no_nickname' using errcode = '22023';
  end if;
  if m.failed_since is not null and m.failed_since > now() - interval '1 hour' and m.failed_joins >= 10 then
    raise exception 'too_many_tries' using errcode = '22023';
  end if;

  select * into inv from cheer_invites
   where code = upper(btrim(coalesce(p_code, ''))) and expires_at > now()
   for update;
  if inv.code is null then
    update cheer_members
       set failed_joins = case when failed_since is null or failed_since < now() - interval '1 hour' then 1 else failed_joins + 1 end,
           failed_since = case when failed_since is null or failed_since < now() - interval '1 hour' then now() else failed_since end
     where id = me;
    return jsonb_build_object('ok', false, 'error', 'bad_code');
  end if;
  if inv.owner_id = me then
    return jsonb_build_object('ok', false, 'error', 'own_code');
  end if;

  insert into cheer_pairs (a, b) values (least(me, inv.owner_id), greatest(me, inv.owner_id))
    on conflict do nothing;
  delete from cheer_invites where code = inv.code;
  update cheer_members set failed_joins = 0, failed_since = null where id = me;
  return jsonb_build_object('ok', true, 'friend_id', inv.owner_id,
    'nickname', (select nickname from cheer_members where id = inv.owner_id));
end $$;

-- Everything the Cheer tab shows: me, my squad, my messages (last 30 days).
create or replace function public.cheer_state(p_secret text)
returns jsonb language plpgsql security definer set search_path = public as $$
declare
  me uuid;
begin
  -- A phone that has never set a nickname has no member row yet.
  begin
    me := cheer_me(p_secret, false);
  exception when others then
    if sqlerrm = 'not_member' then
      return jsonb_build_object('me', null, 'squad', '[]'::jsonb, 'events', '[]'::jsonb, 'invites', '[]'::jsonb);
    end if;
    raise;
  end;
  return jsonb_build_object(
    'me', (select jsonb_build_object('id', id, 'nickname', nickname) from cheer_members where id = me),
    'squad', coalesce((
      select jsonb_agg(jsonb_build_object('id', o.id, 'nickname', o.nickname, 'since', l.created_at) order by o.nickname)
        from cheer_pairs l
        join cheer_members o on o.id = case when l.a = me then l.b else l.a end
       where l.a = me or l.b = me), '[]'::jsonb),
    'events', coalesce((
      select jsonb_agg(jsonb_build_object('id', e.id, 'from_id', e.from_id, 'from', f.nickname, 'kind', e.kind,
                                          'preset', e.preset, 'milestone', e.milestone,
                                          'at', e.created_at, 'read', e.read_at is not null)
                       order by e.created_at desc)
        from (select * from cheer_messages where to_id = me and created_at > now() - interval '30 days'
               order by created_at desc limit 50) e
        join cheer_members f on f.id = e.from_id), '[]'::jsonb),
    'invites', coalesce((
      select jsonb_agg(jsonb_build_object('code', code, 'expires_at', expires_at) order by created_at desc)
        from cheer_invites where owner_id = me and expires_at > now()), '[]'::jsonb)
  );
end $$;

-- Send a cheer, nudge or check-in to one squad mate. p_to null = everyone in
-- my squad (used for NUDGE_REQUEST / CHEER_REQUEST). 30 sends an hour max.
create or replace function public.cheer_send(p_secret text, p_kind text, p_to uuid default null,
                                             p_preset text default null, p_milestone smallint default null)
returns jsonb language plpgsql security definer set search_path = public as $$
declare
  me uuid := cheer_me(p_secret, false);
  sent int;
begin
  if p_kind not in ('CHEER','NUDGE','CHECKED','NUDGE_REQUEST','CHEER_REQUEST') then
    raise exception 'bad_kind' using errcode = '22023';
  end if;
  if (select count(*) from cheer_messages where from_id = me and created_at > now() - interval '1 hour') >= 30 then
    return jsonb_build_object('ok', false, 'error', 'slow_down');
  end if;
  if p_to is not null then
    if not cheer_linked(me, p_to) then
      return jsonb_build_object('ok', false, 'error', 'not_in_squad');
    end if;
    insert into cheer_messages (from_id, to_id, kind, preset, milestone)
      values (me, p_to, p_kind, p_preset, p_milestone);
    sent := 1;
  else
    if p_kind not in ('NUDGE_REQUEST','CHEER_REQUEST') then
      raise exception 'needs_recipient' using errcode = '22023';
    end if;
    insert into cheer_messages (from_id, to_id, kind, preset, milestone)
      select me, case when l.a = me then l.b else l.a end, p_kind, p_preset, p_milestone
        from cheer_pairs l where l.a = me or l.b = me;
    get diagnostics sent = row_count;
  end if;
  return jsonb_build_object('ok', true, 'sent', sent);
end $$;

create or replace function public.cheer_mark_read(p_secret text)
returns jsonb language plpgsql security definer set search_path = public as $$
declare me uuid := cheer_me(p_secret, false);
begin
  update cheer_messages set read_at = now() where to_id = me and read_at is null;
  return jsonb_build_object('ok', true);
end $$;

-- Unlink a squad mate (both directions; their messages to me go too).
create or replace function public.cheer_remove(p_secret text, p_other uuid)
returns jsonb language plpgsql security definer set search_path = public as $$
declare me uuid := cheer_me(p_secret, false);
begin
  delete from cheer_pairs where a = least(me, p_other) and b = greatest(me, p_other);
  delete from cheer_messages where (from_id = me and to_id = p_other) or (from_id = p_other and to_id = me);
  return jsonb_build_object('ok', true);
end $$;

-- Delete me: nickname, links, invites and every message to or from me.
create or replace function public.cheer_delete_me(p_secret text)
returns jsonb language plpgsql security definer set search_path = public, extensions as $$
begin
  delete from cheer_members where secret_hash = extensions.digest(p_secret, 'sha256');
  return jsonb_build_object('ok', true);
end $$;

revoke all on function
  public.cheer_set_nickname(text, text), public.cheer_create_invite(text), public.cheer_join(text, text),
  public.cheer_state(text), public.cheer_send(text, text, uuid, text, smallint), public.cheer_mark_read(text),
  public.cheer_remove(text, uuid), public.cheer_delete_me(text)
  from public;
grant execute on function
  public.cheer_set_nickname(text, text), public.cheer_create_invite(text), public.cheer_join(text, text),
  public.cheer_state(text), public.cheer_send(text, text, uuid, text, smallint), public.cheer_mark_read(text),
  public.cheer_remove(text, uuid), public.cheer_delete_me(text)
  to anon, authenticated;
