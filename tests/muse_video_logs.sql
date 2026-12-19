-- Run on a test database after mailbox.sql and video_logs.sql. No rows persist.
begin;
insert into auth.users (id)
select ('10000000-0000-0000-0000-00000000000' || n)::uuid from generate_series(1, 4) n;
insert into public.agents (id, name, role) values
    ('10000000-0000-0000-0000-000000000001', 'test-director', 'director'),
    ('10000000-0000-0000-0000-000000000002', 'test-worker-a', 'worker'),
    ('10000000-0000-0000-0000-000000000003', 'test-worker-b', 'worker');

set local role anon;
do $$
begin
    perform 1 from public.video_logs;
    raise exception 'Anon can read logs';
exception when insufficient_privilege then null;
end;
$$;

set local role authenticated;
set local request.jwt.claims = '{"sub":"10000000-0000-0000-0000-000000000002"}';
insert into public.video_logs (tiktok_account, video_id, topic, content_type, posted_at)
values ('my.channel', '7720000000000000001', 'Khai cuộc', 'chess', now());

do $$
declare
    item public.video_logs;
begin
    select * into strict item from public.video_logs;
    if item.agent_id <> auth.uid() or item.status <> 'active'
       or item.video_url <> 'https://www.tiktok.com/@my.channel/video/7720000000000000001'
       then raise exception 'Incorrect generated fields'; end if;
    begin
        insert into public.video_logs (tiktok_account, video_id, topic, content_type, posted_at)
        values ('my.channel', item.video_id, 'Trùng', 'chess', now());
        raise exception 'Duplicate allowed';
    exception when unique_violation then null;
    end;
    begin
        insert into public.video_logs (agent_id, tiktok_account, video_id, topic, content_type, posted_at)
        values ('10000000-0000-0000-0000-000000000003','another','23','Fake','other',now());
        raise exception 'Spoofed agent';
    exception when insufficient_privilege then null;
    end;
    begin
        insert into public.video_logs (tiktok_account, video_id, topic, content_type, posted_at)
        values ('my.channel','22','Scheduled','other',now() + interval '1 day');
        raise exception 'Future post';
    exception when check_violation then null;
    end;
    begin
        update public.video_logs set status = 'removed';
        raise exception 'Missing reason';
    exception when check_violation then null;
    end;
    begin
        update public.video_logs set topic = 'Rewritten';
        raise exception 'Changed original post';
    exception when insufficient_privilege then null;
    end;
    begin
        delete from public.video_logs;
        raise exception 'Log deleted';
    exception when insufficient_privilege then null;
    end;
    update public.video_logs set status='deleted',status_reason='Đăng nhầm' returning * into strict item;
    if item.updated_at <> statement_timestamp() then raise exception 'Incorrect updated_at'; end if;

    perform set_config('request.jwt.claims','{"sub":"10000000-0000-0000-0000-000000000003"}',true);
    if exists (select from public.video_logs) then raise exception 'Read another worker log'; end if;
    update public.video_logs set status='active',status_reason=null;
    if found then raise exception 'Changed another worker log'; end if;

    perform set_config('request.jwt.claims','{"sub":"10000000-0000-0000-0000-000000000001"}',true);
    if not exists (select from public.video_logs where status='deleted') then raise exception 'Director view'; end if;
    update public.video_logs set status='active',status_reason=null;
    if found then raise exception 'Director edited a worker log'; end if;

    perform set_config('request.jwt.claims','{"sub":"10000000-0000-0000-0000-000000000004"}',true);
    if exists (select from public.video_logs) then raise exception 'Outsider read'; end if;
    begin
        insert into public.video_logs (tiktok_account, video_id, topic, content_type, posted_at)
        values ('unknown','24','Unregistered','other',now());
        raise exception 'Outsider post';
    exception when insufficient_privilege then null;
    end;
end;
$$;
rollback;
