-- Run once on an empty namespace. No imports or changes to Office data.
begin;

-- Only an administrator enrolls Auth users. Office display names confer no rights.
create type public.message_status as enum ('unread', 'processing', 'done', 'failed');

create table public.agents (
    id uuid primary key references auth.users (id),
    name text not null unique check (btrim(name) <> ''),
    role text not null check (role in ('director', 'worker')),
    last_seen timestamptz
);

create unique index agents_one_director on public.agents (role) where role = 'director';

create table public.messages (
    id uuid primary key default gen_random_uuid(),
    sender_id uuid not null default auth.uid() references public.agents (id),
    recipient_id uuid references public.agents (id),
    content text not null check (content ~ '[^[:space:]]'),
    reply_to uuid references public.messages (id),
    status public.message_status not null default 'unread',
    created_at timestamptz not null default now()
);

create index messages_inbox on public.messages (recipient_id, created_at, id);
create index messages_sent on public.messages (sender_id, created_at, id);
create index messages_timeline on public.messages (created_at, id);
create index messages_replies on public.messages (reply_to) where reply_to is not null;

alter table public.agents enable row level security;
alter table public.messages enable row level security;

-- Replace project defaults, including grants on existing Supabase projects.
revoke all on public.agents, public.messages from public, anon, authenticated;
grant select on public.agents, public.messages to authenticated;
grant update (last_seen) on public.agents to authenticated;
grant insert (sender_id, recipient_id, content, reply_to, status), update (status) on public.messages to authenticated;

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

create policy messages_visible on public.messages for select to authenticated
    using (
        (select muse_private.my_role()) is not null
        and (
            (select muse_private.my_role()) = 'director'
            or recipient_id is null
            or recipient_id = (select auth.uid())
            or sender_id = (select auth.uid())
        )
    );

-- Run as the sender under SELECT RLS. A reply stays within the original pair.
-- Replies to a broadcast go privately to its author.
create function muse_private.valid_reply(parent_id uuid, target_id uuid) returns boolean
language sql stable security invoker set search_path = ''
as $$
    select exists (
        select 1 from public.messages p
        where p.id = parent_id and (
            (p.sender_id = target_id and (p.recipient_id = auth.uid() or p.recipient_id is null))
            or (p.sender_id = auth.uid() and p.recipient_id = target_id)
        )
    );
$$;
revoke all on function muse_private.valid_reply(uuid, uuid) from public, anon, authenticated;
grant execute on function muse_private.valid_reply(uuid, uuid) to authenticated;

create policy messages_send on public.messages for insert to authenticated
    with check (
        (select muse_private.my_role()) is not null
        and sender_id = (select auth.uid())
        and status = 'unread'
        and (recipient_id is not null or (select muse_private.my_role()) = 'director')
        and (reply_to is null or muse_private.valid_reply(reply_to, recipient_id))
    );

-- A broadcast has no individual recipient. Its shared status is immutable.
create policy messages_recipient_status on public.messages for update to authenticated
    using (recipient_id = (select auth.uid()))
    with check (recipient_id = (select auth.uid()));

commit;
