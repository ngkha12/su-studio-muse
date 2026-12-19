-- Run once on an empty namespace. No imports or changes to Office data.
begin;

-- Only an administrator enrolls Auth users. Office display names confer no rights.
create table public.agents (
    id uuid primary key references auth.users (id),
    name text not null unique check (btrim(name) <> ''),
    role text not null check (role in ('director', 'worker')),
    last_seen timestamptz,
    code text not null unique check (code ~ '^M[0-9]{3}$'),
    channel text not null
);

create unique index agents_one_director on public.agents (role) where role = 'director';

alter table public.agents enable row level security;

-- Replace project defaults, including grants on existing Supabase projects.
revoke all on public.agents from public, anon, authenticated;
grant select on public.agents to authenticated;
grant update (last_seen) on public.agents to authenticated;

-- A non-exposed helper avoids a recursive policy on the directory. No caller-supplied UID.
create schema muse_private;
revoke all on schema muse_private from public, anon, authenticated;
grant usage on schema muse_private to authenticated;

create function muse_private.my_role() returns text
language sql stable security definer set search_path = ''
as $$
    select role from public.agents where id = (select auth.uid());
$$;
revoke all on function muse_private.my_role() from public, anon, authenticated;
grant execute on function muse_private.my_role() to authenticated;

create policy agents_directory on public.agents for select to authenticated
    using ((select muse_private.my_role()) is not null);

create policy agents_heartbeat on public.agents for update to authenticated
    using (id = (select auth.uid()))
    with check (id = (select auth.uid()));

create function muse_private.stamp_last_seen() returns trigger
language plpgsql security invoker set search_path = ''
as $$
begin
    new.last_seen := statement_timestamp();
    return new;
end;
$$;
revoke all on function muse_private.stamp_last_seen() from public, anon, authenticated;
create trigger agents_stamp_last_seen before update of last_seen on public.agents
    for each row execute function muse_private.stamp_last_seen();

commit;
