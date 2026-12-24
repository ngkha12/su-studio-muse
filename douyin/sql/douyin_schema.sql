-- Douyin Intelligence & Production Pipeline Schema (Tầng 2 trên Supabase)
-- Chạy SAU integrations/muse/agents.sql (tận dụng public.agents và muse_private.my_role()).
-- Tuân thủ chuẩn bảo mật Su Studio: bật RLS trên mọi bảng public, không cấp service_role cho Muse,
-- view dùng security_invoker = true, chỉ cấp quyền tối thiểu cho role authenticated.

begin;

-- 1. Trạng thái vòng đời của một video Douyin từ lúc quét -> duyệt -> pre-dub -> dubbing -> đăng TikTok
create type public.douyin_job_status as enum (
    'discovered',      -- Mới quét thấy từ hot/search/channel
    'shortlisted',     -- Lọt Top thuật toán, đang chờ tải/gửi duyệt
    'awaiting_review', -- Đã gửi list duyệt nhanh (kèm preview) lên Telegram
    'approved',        -- Chủ kênh đã duyệt -> Muse AI tự động chạy Tầng 4 & 5
    'rejected',        -- Chủ kênh bỏ qua
    'downloading',     -- Đang tải MP4 gốc không watermark (Tầng 3)
    'predub_ready',    -- Đã tách BGM + bóc thoại + dịch nén câu SRT xong (Tầng 4)
    'dubbing',         -- Muse AI đang biên tập dubbing round cuối (Tầng 5)
    'preview_sent',    -- Muse AI đã đẩy bản thành phẩm lên Telegram cho chủ kênh preview
    'published',       -- Đã đăng TikTok (khớp video_logs)
    'failed'           -- Lỗi kỹ thuật (xem error_message)
);

-- 2. Bảng danh mục video Douyin (một dòng duy nhất cho mỗi aweme_id)
create table public.douyin_videos (
    aweme_id text primary key check (aweme_id ~ '^[1-9][0-9]*$'),
    short_code text not null unique check (short_code ~ '^DY-[A-Z0-9]{4,8}$'),
    niche text not null default 'general' check (btrim(niche) <> ''),
    source_kind text not null default 'search' check (source_kind in ('hot_board', 'search', 'channel', 'manual')),
    source_query text,
    author_sec_uid text,
    author_name text,
    author_followers bigint not null default 0 check (author_followers >= 0),
    title text not null default '',
    hashtags text[] not null default '{}',
    music_title text,
    duration_seconds integer check (duration_seconds is null or duration_seconds > 0),
    published_at timestamptz,
    share_url text not null check (share_url ~ '^https?://[^[:space:]]+$'),
    cover_url text check (cover_url is null or cover_url ~ '^https?://[^[:space:]]+$'),
    download_url text check (download_url is null or download_url ~ '^https?://[^[:space:]]+$'),

    -- Chỉ số mới nhất (denormalized để query bảng xếp hạng siêu nhanh)
    latest_digg_count bigint not null default 0 check (latest_digg_count >= 0),
    latest_comment_count bigint not null default 0 check (latest_comment_count >= 0),
    latest_collect_count bigint not null default 0 check (latest_collect_count >= 0),
    latest_share_count bigint not null default 0 check (latest_share_count >= 0),
    latest_play_count bigint not null default 0 check (latest_play_count >= 0),

    -- Điểm chuẩn thuật toán Douyin (cập nhật bởi analyzer)
    weighted_engagement numeric(18, 2) not null default 0,
    velocity_1h numeric(18, 2) not null default 0,
    velocity_24h numeric(18, 2) not null default 0,
    velocity_7d numeric(18, 2) not null default 0,
    low_fan_ratio numeric(12, 4) not null default 0,
    deep_engage_ratio numeric(12, 4) not null default 0,
    viral_score numeric(18, 2) not null default 0,

    -- Vòng đời sản xuất (Muse AI là worker chính)
    status public.douyin_job_status not null default 'discovered',
    assigned_agent_id uuid references public.agents (id),
    summary_vi text,
    hook_vi text,
    local_dir text,
    telegram_message_id bigint,
    tiktok_video_id text check (tiktok_video_id is null or tiktok_video_id ~ '^[1-9][0-9]*$'),
    error_message text,

    first_seen_at timestamptz not null default now(),
    last_crawled_at timestamptz not null default now(),
    approved_at timestamptz,
    updated_at timestamptz not null default now()
);

create index douyin_videos_viral_idx
    on public.douyin_videos (viral_score desc, last_crawled_at desc);

create index douyin_videos_niche_published_idx
    on public.douyin_videos (niche, published_at desc);

create index douyin_videos_active_queue_idx
    on public.douyin_videos (status, viral_score desc)
    where status in ('shortlisted', 'awaiting_review', 'approved', 'downloading', 'predub_ready', 'dubbing');

create index douyin_videos_assigned_agent_idx
    on public.douyin_videos (assigned_agent_id)
    where assigned_agent_id is not null;

-- 3. Bảng snapshot theo chuỗi thời gian (1h / 24h / 7d) để tính Velocity chuẩn thuật toán
create table public.douyin_snapshots (
    id bigint generated always as identity primary key,
    aweme_id text not null references public.douyin_videos (aweme_id) on delete cascade,
    captured_at timestamptz not null default now(),
    digg_count bigint not null default 0 check (digg_count >= 0),
    comment_count bigint not null default 0 check (comment_count >= 0),
    collect_count bigint not null default 0 check (collect_count >= 0),
    share_count bigint not null default 0 check (share_count >= 0),
    play_count bigint not null default 0 check (play_count >= 0),
    author_followers bigint not null default 0 check (author_followers >= 0),
    weighted_engagement numeric(18, 2) not null default 0
);

create index douyin_snapshots_video_time_idx
    on public.douyin_snapshots (aweme_id, captured_at desc);

create index douyin_snapshots_captured_brin_idx
    on public.douyin_snapshots using brin (captured_at);

-- 4. Bảng lưu lịch sử Hot Search / Chủ đề nóng theo giờ
create table public.douyin_hot_terms (
    id bigint generated always as identity primary key,
    captured_at timestamptz not null default now(),
    board text not null default 'hot' check (btrim(board) <> ''),
    rank_pos integer not null check (rank_pos > 0),
    word text not null check (btrim(word) <> ''),
    hot_value bigint not null default 0 check (hot_value >= 0),
    label text,
    sentence_id text
);

create index douyin_hot_terms_board_time_idx
    on public.douyin_hot_terms (board, captured_at desc, rank_pos asc);

-- 5. Bảng nhật ký chu kỳ chạy (1h / 24h / 7d) & trạng thái Cookie VM
create table public.douyin_crawl_runs (
    id uuid primary key default gen_random_uuid(),
    agent_id uuid not null default auth.uid() references public.agents (id),
    run_kind text not null check (run_kind in ('hourly', 'daily', 'weekly', 'manual', 'cookie_check')),
    status text not null check (status in ('ok', 'cookie_expired', 'partial', 'error')),
    videos_seen integer not null default 0 check (videos_seen >= 0),
    shortlisted_count integer not null default 0 check (shortlisted_count >= 0),
    notes text,
    started_at timestamptz not null default now(),
    finished_at timestamptz
);

create index douyin_crawl_runs_time_idx
    on public.douyin_crawl_runs (started_at desc);

create index douyin_crawl_runs_agent_idx
    on public.douyin_crawl_runs (agent_id, started_at desc);

-- 6. View đọc nhanh bảng xếp hạng chuẩn thuật toán (security_invoker = true để tuân thủ RLS)
create view public.douyin_viral_board
with (security_invoker = true) as
select
    aweme_id,
    short_code,
    niche,
    author_name,
    author_followers,
    title,
    hashtags,
    duration_seconds,
    published_at,
    share_url,
    latest_digg_count,
    latest_comment_count,
    latest_collect_count,
    latest_share_count,
    velocity_1h,
    velocity_24h,
    velocity_7d,
    low_fan_ratio,
    deep_engage_ratio,
    viral_score,
    status,
    summary_vi,
    hook_vi,
    local_dir,
    last_crawled_at
from public.douyin_videos
where status not in ('rejected', 'failed')
order by viral_score desc, last_crawled_at desc;

-- 7. Trigger tự động đóng dấu updated_at (security invoker, search_path cố định)
create function muse_private.stamp_douyin_video() returns trigger
language plpgsql security invoker set search_path = ''
as $$
begin
    new.updated_at := statement_timestamp();
    if new.status = 'approved' and old.status is distinct from 'approved' and new.approved_at is null then
        new.approved_at := statement_timestamp();
    end if;
    return new;
end;
$$;

revoke all on function muse_private.stamp_douyin_video() from public, anon, authenticated;

create trigger douyin_videos_stamp
    before update on public.douyin_videos
    for each row execute function muse_private.stamp_douyin_video();

-- 8. Row Level Security (RLS) & phân quyền tối thiểu
alter table public.douyin_videos enable row level security;
alter table public.douyin_snapshots enable row level security;
alter table public.douyin_hot_terms enable row level security;
alter table public.douyin_crawl_runs enable row level security;

revoke all on public.douyin_videos from public, anon, authenticated;
revoke all on public.douyin_snapshots from public, anon, authenticated;
revoke all on public.douyin_hot_terms from public, anon, authenticated;
revoke all on public.douyin_crawl_runs from public, anon, authenticated;
revoke all on public.douyin_viral_board from public, anon, authenticated;

-- Chỉ các Muse đã đăng ký trong public.agents (muse_private.my_role() is not null) được truy cập
grant select, insert, update on public.douyin_videos to authenticated;
grant select, insert on public.douyin_snapshots to authenticated;
grant select, insert on public.douyin_hot_terms to authenticated;
grant select, insert, update on public.douyin_crawl_runs to authenticated;
grant select on public.douyin_viral_board to authenticated;
grant usage, select on sequence public.douyin_snapshots_id_seq to authenticated;
grant usage, select on sequence public.douyin_hot_terms_id_seq to authenticated;

-- Policies: douyin_videos (đội Muse cùng đọc/cập nhật bảng hàng đợi Douyin; không cho DELETE)
create policy douyin_videos_read on public.douyin_videos
    for select to authenticated
    using ((select muse_private.my_role()) is not null);

create policy douyin_videos_insert on public.douyin_videos
    for insert to authenticated
    with check ((select muse_private.my_role()) is not null);

create policy douyin_videos_update on public.douyin_videos
    for update to authenticated
    using ((select muse_private.my_role()) is not null)
    with check ((select muse_private.my_role()) is not null);

-- Policies: douyin_snapshots (append-only chuỗi thời gian)
create policy douyin_snapshots_read on public.douyin_snapshots
    for select to authenticated
    using ((select muse_private.my_role()) is not null);

create policy douyin_snapshots_insert on public.douyin_snapshots
    for insert to authenticated
    with check ((select muse_private.my_role()) is not null);

-- Policies: douyin_hot_terms (append-only lịch sử hot search)
create policy douyin_hot_terms_read on public.douyin_hot_terms
    for select to authenticated
    using ((select muse_private.my_role()) is not null);

create policy douyin_hot_terms_insert on public.douyin_hot_terms
    for insert to authenticated
    with check ((select muse_private.my_role()) is not null);

-- Policies: douyin_crawl_runs (mỗi Muse ghi & cập nhật run của chính mình, Director đọc tất cả)
create policy douyin_crawl_runs_read on public.douyin_crawl_runs
    for select to authenticated
    using (agent_id = (select auth.uid()) or (select muse_private.my_role()) = 'director');

create policy douyin_crawl_runs_insert on public.douyin_crawl_runs
    for insert to authenticated
    with check (agent_id = (select auth.uid()) and (select muse_private.my_role()) is not null);

create policy douyin_crawl_runs_update_own on public.douyin_crawl_runs
    for update to authenticated
    using (agent_id = (select auth.uid()))
    with check (agent_id = (select auth.uid()));

commit;
