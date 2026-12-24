-- Chạy trên DB thử trống sau integrations/muse/agents.sql và douyin/sql/douyin_schema.sql.
-- Tự rollback để không lưu dữ liệu mẫu.
begin;

insert into auth.users (id)
select ('20000000-0000-0000-0000-00000000000' || n)::uuid from generate_series(1, 3) n;

insert into public.agents (id, code, channel, name, role) values
    ('20000000-0000-0000-0000-000000000001', 'M001', 'Threads', 'test-director', 'director'),
    ('20000000-0000-0000-0000-000000000002', 'M006', 'Douyin', 'test-douyin-worker', 'worker');

-- 1. Anon không được đọc
set local role anon;
do $$
begin
    perform 1 from public.douyin_videos;
    raise exception 'Anon can read douyin_videos';
exception when insufficient_privilege then null;
end;
$$;

-- 2. Worker đã đăng ký trong agents được ghi & cập nhật video + snapshot
set local role authenticated;
set local request.jwt.claims = '{"sub":"20000000-0000-0000-0000-000000000002"}';

insert into public.douyin_videos (
    aweme_id, short_code, niche, source_kind, author_name, author_followers,
    title, duration_seconds, share_url, latest_digg_count, latest_share_count
) values (
    '7450000000000000001', 'DY-AB12', 'knowledge', 'search', 'creator_cn', 5000,
    'Test viral clip', 42, 'https://www.douyin.com/video/7450000000000000001', 8000, 1200
);

insert into public.douyin_snapshots (
    aweme_id, digg_count, comment_count, collect_count, share_count, author_followers, weighted_engagement
) values (
    '7450000000000000001', 8000, 300, 900, 1200, 5000, 16700
);

insert into public.douyin_crawl_runs (run_kind, status, videos_seen, shortlisted_count)
values ('hourly', 'ok', 1, 1);

do $$
declare
    v public.douyin_videos;
begin
    update public.douyin_videos
       set status = 'approved', viral_score = 999.5
     where aweme_id = '7450000000000000001'
    returning * into strict v;

    if v.approved_at is null then
        raise exception 'approved_at was not stamped by trigger';
    end if;

    -- Không cho DELETE
    begin
        delete from public.douyin_videos;
        raise exception 'Worker was able to delete douyin_videos';
    exception when insufficient_privilege then null;
    end;

    -- User ngoài agents không được đọc hoặc ghi
    perform set_config('request.jwt.claims', '{"sub":"20000000-0000-0000-0000-000000000003"}', true);
    if exists (select 1 from public.douyin_videos) then
        raise exception 'Outsider can read douyin_videos';
    end if;
    if exists (select 1 from public.douyin_viral_board) then
        raise exception 'Outsider can read security_invoker view';
    end if;
end;
$$;

rollback;
