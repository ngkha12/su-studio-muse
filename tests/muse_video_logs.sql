-- Run on a test database after agents.sql and video_logs.sql. No rows persist.
begin;
insert into auth.users (id)
select ('10000000-0000-0000-0000-00000000000' || n)::uuid from generate_series(1, 4) n;
insert into public.agents (id, code, channel, name, role) values
    ('10000000-0000-0000-0000-000000000001', 'M001', 'Threads', 'test-director', 'director'),
    ('10000000-0000-0000-0000-000000000002', 'M002', 'Chess', 'test-worker-a', 'worker'),
    ('10000000-0000-0000-0000-000000000003', 'M003', 'Trivia', 'test-worker-b', 'worker');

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
    original_id uuid;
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
    update public.video_logs set source_url='https://example.org/source', music_title='Theme', duration_seconds=38
        where video_id=item.video_id returning * into strict item;
    if item.duration_seconds is distinct from 38 or item.music_title is distinct from 'Theme'
       or item.source_url is distinct from 'https://example.org/source' or item.status <> 'active'
       then raise exception 'Own metadata update'; end if;
    begin
        update public.video_logs set duration_seconds=0;
        raise exception 'Invalid duration accepted';
    exception when check_violation then null;
    end;
    begin
        update public.video_logs set agent_id=auth.uid();
        raise exception 'Owner writable';
    exception when insufficient_privilege then null;
    end;
    original_id := item.id;
    update public.video_logs set tiktok_account='correct.channel', video_id='123456789',
        topic='Corrected', caption='#fixed', content_type='other', posted_at=now()-interval '1 hour'
        where id=original_id returning * into strict item;
    if item.id <> original_id or item.agent_id <> auth.uid()
       or item.video_url <> 'https://www.tiktok.com/@correct.channel/video/123456789'
       or item.caption is distinct from '#fixed' or item.topic <> 'Corrected'
       or item.content_type <> 'other' or item.posted_at <> now()-interval '1 hour'
       then raise exception 'Incorrect corrected post'; end if;
    begin
        update public.video_logs set id=gen_random_uuid();
        raise exception 'Log UUID writable';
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
    update public.video_logs set music_title='Wrong owner';
    if found then raise exception 'Worker changed metadata of another worker'; end if;
    update public.video_logs set status='active',status_reason=null;
    if found then raise exception 'Changed another worker log'; end if;

    perform set_config('request.jwt.claims','{"sub":"10000000-0000-0000-0000-000000000001"}',true);
    if not exists (select from public.video_logs where status='deleted') then raise exception 'Director view'; end if;
    update public.video_logs set status='active',status_reason=null;
    if found then raise exception 'Director edited a worker log'; end if;

    update public.video_logs set duration_seconds=20;
    if found then raise exception 'Director changed worker metadata'; end if;
    insert into public.video_logs (tiktok_account, video_id, topic, content_type, posted_at)
        values ('director','25','Own post','threads',now());
    update public.video_logs set duration_seconds=20 where video_id='25';
    if not found then raise exception 'Director cannot edit own metadata'; end if;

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
