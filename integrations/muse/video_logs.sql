-- Install after agents.sql. One row per published TikTok video, no backfill.
begin;

create type public.video_log_status as enum ('active', 'private', 'restricted', 'deleted', 'removed');

create table public.video_logs (
    id uuid primary key default gen_random_uuid(),
    agent_id uuid not null default auth.uid() references public.agents (id),
    tiktok_account text not null check (tiktok_account ~ '^[A-Za-z0-9_.]+$'),
    video_id text not null unique check (video_id ~ '^[1-9][0-9]*$'),
    video_url text generated always as (
        'https://www.tiktok.com/@' || tiktok_account || '/video/' || video_id
    ) stored,
    topic text not null check (topic ~ '[^[:space:]]'),
    caption text,
    content_type text not null check (content_type in (
        'threads', 'reddit', 'data_race', 'chess', 'trivia', 'other'
    )),
    source_url text check (source_url ~ '^https?://[^[:space:]]+$'),
    music_title text,
    duration_seconds integer check (duration_seconds > 0),
    status public.video_log_status not null default 'active',
    status_reason text,
    posted_at timestamptz not null check (isfinite(posted_at) and posted_at <= now()),
    updated_at timestamptz not null default now(),
    constraint video_logs_reason check (
        (status = 'active' and status_reason is null)
        or (status <> 'active' and status_reason is not null and status_reason ~ '[^[:space:]]')
    )
);

create index video_logs_agent_time on public.video_logs (agent_id, posted_at desc, id desc);
create index video_logs_time on public.video_logs (posted_at desc, id desc);

alter table public.video_logs enable row level security;
revoke all on public.video_logs from public, anon, authenticated;
grant select on public.video_logs to authenticated;
grant insert (agent_id, tiktok_account, video_id, topic, caption, content_type, source_url,
              music_title, duration_seconds, posted_at, status, status_reason)
    on public.video_logs to authenticated;
-- video_logs_update_own limits every editable column to its owner.
grant update (tiktok_account, video_id, topic, caption, content_type, source_url,
              music_title, duration_seconds, posted_at, status, status_reason)
    on public.video_logs to authenticated;

create policy video_logs_read on public.video_logs for select to authenticated
    using (agent_id = (select auth.uid()) or (select muse_private.my_role()) = 'director');

create policy video_logs_post on public.video_logs for insert to authenticated
    with check (agent_id = (select auth.uid()) and (select muse_private.my_role()) is not null);

create policy video_logs_update_own on public.video_logs for update to authenticated
    using (agent_id = (select auth.uid()))
    with check (agent_id = (select auth.uid()));

create function muse_private.stamp_video_log() returns trigger
language plpgsql security invoker set search_path = ''
as $$
begin
    new.updated_at := statement_timestamp();
    return new;
end;
$$;
revoke all on function muse_private.stamp_video_log() from public, anon, authenticated;
create trigger video_logs_stamp before update on public.video_logs
    for each row execute function muse_private.stamp_video_log();

commit;
