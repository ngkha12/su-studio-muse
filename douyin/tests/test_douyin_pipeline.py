"""Kiểm thử tự động cho toàn bộ pipeline Douyin (TikHub-first, không cần gọi mạng thật)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from douyin.src.analyzer import (
    compute_weighted_engagement,
    generate_period_report,
    recompute_scores_and_shortlist,
    score_video,
)
from douyin.src.config import DouyinSettings, parse_window_hours
from douyin.src.douyin_client import BudgetExceededError, RequestBudgetGuard, normalize_aweme_item
from douyin.src.predub import format_srt_timestamp, write_srt
from douyin.src.supabase_store import SQLiteDouyinStore, make_short_code
from douyin.src.telegram_approval import (
    format_quick_review_message,
    format_video_review_caption,
    parse_approval_text,
    parse_callback_data,
)


class DouyinPipelineTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.settings = DouyinSettings(
            workspace_dir=self.tmp_dir / "workspace",
            state_dir=self.tmp_dir / "state",
            sqlite_path=self.tmp_dir / "state" / "test.sqlite3",
            store_backend="sqlite",
            gemini_api_key="",  # tắt gọi mạng thật trong unit test
        )
        self.settings.ensure_dirs()
        self.store = SQLiteDouyinStore(self.settings.sqlite_path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_normalize_both_aweme_and_billboard_payloads(self) -> None:
        # Dạng 1: Aweme chuẩn
        raw_aweme = {
            "aweme_id": "7451234567890123456",
            "desc": "Mẹo AI cực đỉnh #AI工具 #干货分享",
            "create_time": 1735000000,
            "author": {"sec_uid": "MS4wLjABAAAA_test", "nickname": "TechCN", "follower_count": 3200},
            "statistics": {"digg_count": 4800, "comment_count": 210, "collect_count": 850, "share_count": 620},
            "video": {
                "duration": 38000,
                "play_addr": {"url_list": ["https://v26.douyinvod.com/playwm/abc.mp4"]},
                "cover": {"url_list": ["https://p3.douyinpic.com/cover.jpg"]},
            },
        }
        norm = normalize_aweme_item(raw_aweme, niche="all", source_kind="hot_board")
        assert norm is not None
        self.assertEqual(norm["duration_seconds"], 38)
        self.assertNotIn("playwm", norm["download_url"])
        self.assertEqual(norm["hashtags"], ["AI工具", "干货分享"])

        # Dạng 2: Billboard rút gọn (item_id, like_cnt, fans_cnt)
        raw_bb = {
            "item_id": "7459999999999999999",
            "item_title": "Clip dài phân tích sâu #深度解读",
            "nick_name": "DeepCN",
            "fans_cnt": 1500,
            "like_cnt": 9500,
            "comment_cnt": 420,
            "share_cnt": 1100,
            "collect_cnt": 1800,
            "duration": 420,
            "item_cover_url": "https://p3.douyinpic.com/bb_cover.jpg",
        }
        norm2 = normalize_aweme_item(raw_bb, niche="all", source_kind="hot_board")
        assert norm2 is not None
        self.assertEqual(norm2["aweme_id"], "7459999999999999999")
        self.assertEqual(norm2["author_followers"], 1500)
        self.assertEqual(norm2["latest_digg_count"], 9500)
        self.assertEqual(norm2["duration_seconds"], 420)
        self.assertEqual(norm2["cover_url"], "https://p3.douyinpic.com/bb_cover.jpg")

        # Dạng 3: Billboard trả link CDN MP4 trong item_url -> PHẢI tách vào download_url, share_url phải là link Douyin chuẩn!
        raw_bb_cdn = {
            "item_id": "7722753922654252389",
            "item_title": "摆摊卖卤味第3天",
            "item_url": "https://v26-web.douyinvod.com/abc123/video/tos/cn/xyz.mp4?expires=1700000000",
            "item_cover_url": "https://p3.douyinpic.com/c.jpg",
            "duration": 67,
            "like_cnt": 27600,
        }
        norm3 = normalize_aweme_item(raw_bb_cdn, niche="food_stall_vlog", source_kind="hot_board")
        assert norm3 is not None
        self.assertEqual(norm3["share_url"], "https://www.douyin.com/video/7722753922654252389")
        self.assertIn("douyinvod.com", norm3["download_url"])

    def test_budget_guard_enforces_daily_cap(self) -> None:
        guard = RequestBudgetGuard(self.tmp_dir / "state" / "budget.json", daily_max=2)
        self.assertEqual(guard.status()["remaining"], 2)
        guard.ensure_available(1)
        guard.record("/api/v1/douyin/billboard/fetch_hot_total_low_fan_list")
        guard.ensure_available(1)
        guard.record("/api/v1/douyin/billboard/fetch_hot_rise_list")
        self.assertEqual(guard.status()["remaining"], 0)
        with self.assertRaises(BudgetExceededError):
            guard.ensure_available(1)

    def test_unbounded_max_duration_and_breakout_resurface(self) -> None:
        now = datetime.now(timezone.utc)
        aweme_id = "7450000000000000099"
        # Video dài 7 phút (420s) phải ĐƯỢC CHẤP NHẬN vì max_duration_sec mặc định là null
        video = {
            "aweme_id": aweme_id,
            "short_code": make_short_code(aweme_id),
            "niche": "all",
            "source_kind": "hot_board",
            "author_name": "SmallCreator",
            "author_followers": 2000,
            "title": "Phân tích dài 7 phút #干货分享",
            "hashtags": ["干货分享"],
            "duration_seconds": 420,
            "published_at": (now - timedelta(hours=20)).isoformat(),
            "share_url": f"https://www.douyin.com/video/{aweme_id}",
            "latest_digg_count": 9000,
            "latest_comment_count": 400,
            "latest_collect_count": 1500,
            "latest_share_count": 1200,
            "status": "awaiting_review",  # Giả lập từng gửi hôm qua nhưng chưa xem
        }
        self.store.upsert_video(video)

        weights = self.settings.scoring_cfg["weights"]
        e_old = compute_weighted_engagement(1200, 40, 150, 100, weights)
        e_now = compute_weighted_engagement(9000, 400, 1500, 1200, weights)
        self.store.insert_snapshot(
            {
                "aweme_id": aweme_id,
                "captured_at": (now - timedelta(hours=18)).isoformat(),
                "digg_count": 1200,
                "comment_count": 40,
                "collect_count": 150,
                "share_count": 100,
                "author_followers": 2000,
                "weighted_engagement": e_old,
            }
        )
        self.store.insert_snapshot(
            {
                "aweme_id": aweme_id,
                "captured_at": now.isoformat(),
                "digg_count": 9000,
                "comment_count": 400,
                "collect_count": 1500,
                "share_count": 1200,
                "author_followers": 2000,
                "weighted_engagement": e_now,
            }
        )

        snaps = self.store.get_snapshots_since(aweme_id, (now - timedelta(days=7)).isoformat())
        scored = score_video(video, snaps, self.settings.scoring_cfg, now=now)
        self.assertTrue(scored["eligible"])
        self.assertTrue(scored["breakout"])
        self.assertIn("🚀 Bùng nổ lại", scored["badges"])
        self.assertIn("🔥 Kênh nhỏ nổ view", scored["badges"])

        # Phải tự nổi lại thành shortlisted vì bùng nổ >= 2.5x!
        shortlisted = recompute_scores_and_shortlist(self.store, self.settings, shortlist_limit=5)
        self.assertEqual(len(shortlisted), 1)
        self.assertEqual(shortlisted[0]["status"], "shortlisted")
        self.assertTrue(shortlisted[0]["_breakout"])

        report = generate_period_report(self.store, self.settings, window="daily")
        self.assertEqual(report["total_tracked_videos"], 1)
        self.assertTrue(Path(report["markdown_path"]).exists())

    def test_json_overrides_and_window_parsing(self) -> None:
        self.assertEqual(parse_window_hours("1h"), 1)
        self.assertEqual(parse_window_hours("daily"), 24)
        self.assertEqual(parse_window_hours("72h"), 72)
        self.assertEqual(parse_window_hours("weekly"), 168)

        self.settings.apply_json_overrides(
            {
                "top_n": 10,
                "page_size": 30,
                "max_duration_sec": None,
                "min_digg_count": 1500,
                "preview_mode": "card",
                "daily_max_requests": 40,
                "weights": {"share": 6.0},
            }
        )
        self.assertEqual(self.settings.scoring_cfg["shortlist"]["top_n"], 10)
        self.assertEqual(self.settings.keywords_cfg["tikhub"]["page_size"], 30)
        self.assertIsNone(self.settings.scoring_cfg["thresholds"]["max_duration_sec"])
        self.assertEqual(self.settings.scoring_cfg["thresholds"]["min_digg_count"], 1500)
        self.assertEqual(self.settings.scoring_cfg["shortlist"]["preview_mode"], "card")
        self.assertEqual(self.settings.daily_max_requests, 40)
        self.assertEqual(self.settings.scoring_cfg["weights"]["share"], 6.0)

    def test_telegram_inline_callbacks_and_captions(self) -> None:
        self.assertEqual(parse_callback_data("approve:DY-99ABCD"), ("approve", "DY-99ABCD"))
        self.assertEqual(parse_callback_data("reject:DY-99ABCD"), ("reject", "DY-99ABCD"))
        self.assertEqual(parse_callback_data("noop"), (None, None))
        self.assertEqual(parse_approval_text("/ok DY-AB12CD DY-EF34GH"), ("approve", ["DY-AB12CD", "DY-EF34GH"]))
        self.assertEqual(parse_approval_text("/skip DY-AB12CD"), ("reject", ["DY-AB12CD"]))

        sample = {
            "aweme_id": "7450000000000000099",
            "short_code": "DY-99ABCD",
            "summary_vi": "Mẹo dựng video <cực cuốn>",
            "author_name": "CreatorA",
            "published_at": "2026-12-26T09:00:00+07:00",
            "duration_seconds": 95,
            "share_url": "https://www.douyin.com/video/7450000000000000099",
        }
        cap = format_video_review_caption(sample, index=1, total=5)
        self.assertIn("DY-99ABCD", cap)
        self.assertIn("CreatorA", cap)
        self.assertIn("26/12/2026", cap)
        self.assertIn("1:35", cap)
        self.assertNotIn("LFR", cap)
        self.assertNotIn("Điểm", cap)
        self.assertNotIn("<cực cuốn>", cap)

        msg = format_quick_review_message([sample], window="morning")
        self.assertIn("DOUYIN · 1 video mới", msg)
        self.assertIn("26/12/2026", msg)
        self.assertIn("/ok DY-99ABCD", msg)

    def test_srt_writer_and_timestamps(self) -> None:
        self.assertEqual(format_srt_timestamp(0.0), "00:00:00,000")
        self.assertEqual(format_srt_timestamp(65.432), "00:01:05,432")
        srt_path = self.tmp_dir / "sample.srt"
        write_srt(
            [{"start": 0.0, "end": 2.4, "text_vi": "Đừng bỏ qua mẹo này!"}],
            srt_path,
            text_key="text_vi",
        )
        content = srt_path.read_text(encoding="utf-8")
        self.assertIn("00:00:00,000 --> 00:00:02,400", content)

    def test_cli_json_override_and_budget_smoke(self) -> None:
        env = dict(**__import__("os").environ)
        env["DOUYIN_STORE"] = "sqlite"
        env["DOUYIN_SQLITE_PATH"] = str(self.settings.sqlite_path)
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "douyin.src.cli",
                "--config-json",
                '{"daily_max_requests":35,"top_n":10,"max_duration_sec":null}',
                "budget",
            ],
            capture_output=True,
            text=True,
            env=env,
            timeout=20,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["daily_max"], 35)

    def test_no_200_score_cap_and_30s_floor_and_tag_matching(self) -> None:
        from douyin.src.douyin_client import match_content_tags

        now = datetime.now(timezone.utc)
        # Hai video mới (chưa có velocity, share/comment=0) với LFR khác nhau KHÔNG ĐƯỢC hòa điểm 200!
        v_low = {
            "aweme_id": "7450000000000000101",
            "title": "Dọn nhà siêu bẩn tập 1",
            "author_followers": 1000,
            "duration_seconds": 45,
            "published_at": (now - timedelta(hours=10)).isoformat(),
            "latest_digg_count": 15000,
            "latest_comment_count": 0,
            "latest_collect_count": 0,
            "latest_share_count": 0,
        }
        v_high = {
            "aweme_id": "7450000000000000102",
            "title": "Cải tạo phòng trọ 10m2 cực đỉnh",
            "author_followers": 1000,
            "duration_seconds": 75,
            "published_at": (now - timedelta(hours=10)).isoformat(),
            "latest_digg_count": 90000,
            "latest_comment_count": 0,
            "latest_collect_count": 0,
            "latest_share_count": 0,
        }
        v_short_junk = {
            "aweme_id": "7450000000000000103",
            "author_followers": 1000,
            "duration_seconds": 15,
            "published_at": (now - timedelta(hours=5)).isoformat(),
            "latest_digg_count": 50000,
        }
        s_low = score_video(v_low, [], self.settings.scoring_cfg, now=now)
        s_high = score_video(v_high, [], self.settings.scoring_cfg, now=now)
        s_short = score_video(v_short_junk, [], self.settings.scoring_cfg, now=now)

        self.assertTrue(s_low["eligible"])
        self.assertTrue(s_high["eligible"])
        self.assertFalse(s_short["eligible"])  # Bị chặn vì < 30s!
        self.assertGreater(s_high["viral_score"], s_low["viral_score"])
        self.assertNotEqual(s_low["viral_score"], 200.0)

        # Kiểm tra tự ánh xạ tag từ danh sách tên mẫu
        fake_catalog = [
            {"value": 101, "label": "生活", "children": [{"value": 10101, "label": "家居好物"}]},
            {"value": 202, "label": "舞蹈", "children": [{"value": 20201, "label": "街舞"}]},
            {"value": 303, "label": "科技数码", "children": [{"value": 30301, "label": "数码测评"}]},
            {"value": 404, "label": "美妆", "children": [{"value": 40401, "label": "护肤"}]},
        ]
        matched = match_content_tags(fake_catalog, ["家居好物", "科技数码", "美妆"])
        matched_ids = [m["value"] for m in matched]
        self.assertIn(101, matched_ids)
        self.assertIn(303, matched_ids)
        self.assertIn(404, matched_ids)
        self.assertNotIn(202, matched_ids)

    def test_blocklist_require_duration_batch_isolation_and_presets(self) -> None:
        now = datetime.now(timezone.utc)

        # 1. Thiếu duration -> phải bị chặn khi require_duration=True
        v_no_dur = {
            "aweme_id": "7450000000000000201",
            "author_followers": 1000,
            "title": "Dọn nhà siêu sạch",
            "duration_seconds": None,
            "published_at": (now - timedelta(hours=4)).isoformat(),
            "latest_digg_count": 20000,
        }
        self.assertFalse(score_video(v_no_dur, [], self.settings.scoring_cfg, now=now)["eligible"])

        # 2. Chứa từ khóa cấm bảo hiểm (社保) -> phải bị chặn cứng
        v_insurance = {
            "aweme_id": "7450000000000000202",
            "author_followers": 1000,
            "title": "2026年最新社保政策变化必看",
            "duration_seconds": 60,
            "published_at": (now - timedelta(hours=4)).isoformat(),
            "latest_digg_count": 50000,
        }
        self.assertFalse(score_video(v_insurance, [], self.settings.scoring_cfg, now=now)["eligible"])

        # 3. Cô lập theo mẻ hiện tại (only_current_batch=True): video cũ từ đợt trước không trồi lên
        old_id = "7450000000000000203"
        new_id = "7450000000000000204"
        for aid, digg in ((old_id, 90000), (new_id, 15000)):
            self.store.upsert_video(
                {
                    "aweme_id": aid,
                    "short_code": make_short_code(aid),
                    "niche": "home_clean_makeover",
                    "source_kind": "hot_board",
                    "author_name": "Cleaner",
                    "author_followers": 2000,
                    "title": "深度保洁极限清理",
                    "duration_seconds": 80,
                    "published_at": (now - timedelta(hours=5)).isoformat(),
                    "share_url": f"https://www.douyin.com/video/{aid}",
                    "latest_digg_count": digg,
                }
            )
        picked = recompute_scores_and_shortlist(
            self.store,
            self.settings,
            shortlist_limit=3,
            batch_aweme_ids={new_id},
        )
        self.assertEqual([p["aweme_id"] for p in picked], [new_id])

        # 3b. Khi mẻ mới trả 0 video (set rỗng), TUYỆT ĐỐI không được lôi video cũ lên!
        picked_empty = recompute_scores_and_shortlist(
            self.store,
            self.settings,
            shortlist_limit=3,
            batch_aweme_ids=set(),
        )
        self.assertEqual(picked_empty, [])

        # 3c. Video trống tiêu đề phải bị chặn
        v_empty_title = {
            "aweme_id": "7450000000000000205",
            "author_followers": 1000,
            "title": "   ",
            "duration_seconds": 60,
            "published_at": (now - timedelta(hours=4)).isoformat(),
            "latest_digg_count": 50000,
        }
        self.assertFalse(score_video(v_empty_title, [], self.settings.scoring_cfg, now=now)["eligible"])

        # 4. Kiểm tra lịch mặc định đã chuyển hoàn toàn sang Channel-First (không săn từ khóa loãng)
        slots = self.settings.keywords_cfg["slots"]
        self.assertEqual(slots["morning"]["billboards"], ["channels"])
        self.assertEqual(slots["noon"]["billboards"], ["channels"])
        self.assertEqual(slots["afternoon"]["billboards"], ["channels"])
        self.assertEqual(slots["morning"]["channel_slot"], "morning")

        # 5. Unwrap dạng business_data -> data.aweme_info của Douyin Search v1/v2
        nested_search_item = {
            "data": {
                "aweme_info": {
                    "aweme_id": "7450000000000000999",
                    "desc": "摆摊第12天！今天去镇上卖卤味 #摆摊",
                    "author": {"nickname": "StallVlog", "follower_count": 8000},
                    "statistics": {"digg_count": 32000, "comment_count": 1200, "collect_count": 4500, "share_count": 2100},
                    "video": {"duration": 185000, "play_addr": {"url_list": ["https://v26.douyinvod.com/play/x.mp4"]}},
                }
            }
        }
        norm_s = normalize_aweme_item(nested_search_item, source_kind="search")
        assert norm_s is not None
        self.assertEqual(norm_s["aweme_id"], "7450000000000000999")
        self.assertEqual(norm_s["duration_seconds"], 185)
        self.assertEqual(norm_s["latest_share_count"], 2100)

    def test_auto_split_at_sentence_boundaries_and_srt_shift(self) -> None:
        from douyin.src.predub import plan_auto_split_ranges, slice_segments_for_window

        segs = [
            {"id": 1, "start": 0.0, "end": 22.0, "text_zh": "一", "text_vi": "Mở đầu phần 1."},
            {"id": 2, "start": 22.0, "end": 54.0, "text_zh": "二", "text_vi": "Nội dung chính phần 1."},
            {"id": 3, "start": 54.0, "end": 88.0, "text_zh": "三", "text_vi": "Sang phần 2 rõ ràng."},
            {"id": 4, "start": 88.0, "end": 116.0, "text_zh": "四", "text_vi": "Kết phần 2."},
        ]
        plan = plan_auto_split_ranges(segs, total_duration=116.0, target_sec=60.0, min_part_sec=20.0)
        self.assertEqual(len(plan), 2)
        self.assertEqual(plan[0]["start"], 0.0)
        self.assertEqual(plan[0]["end"], 54.0)   # Cắt đúng ranh giới hết câu 2!
        self.assertEqual(plan[1]["start"], 54.0)
        self.assertEqual(plan[1]["end"], 116.0)

        p2_segs = slice_segments_for_window(segs, 54.0, 116.0)
        self.assertEqual(len(p2_segs), 2)
        self.assertEqual(p2_segs[0]["id"], 1)
        self.assertEqual(p2_segs[0]["start"], 0.0)   # Đã dời mốc về 00:00:00!
        self.assertEqual(p2_segs[0]["end"], 34.0)
        self.assertEqual(p2_segs[0]["text_vi"], "Sang phần 2 rõ ràng.")

    def test_ocr_safe_cover_box_and_zone_clustering_and_13_channels(self) -> None:
        from douyin.src.ocr_mask import (
            DEFAULT_TEXTBOX_STYLE,
            cluster_burned_text_zones,
            compute_per_cue_boxes,
            compute_tight_cover_box,
            filter_ui_noise_boxes,
            merge_textbox_style,
        )

        # 1. Mặc định style: bo tròn nền vàng #F9DD4A (RGB 249,221,74) chữ đen thuần #000000, sát vách chữ
        self.assertEqual(DEFAULT_TEXTBOX_STYLE["bg_color"], "#F9DD4A")
        self.assertEqual(DEFAULT_TEXTBOX_STYLE["text_color"], "#000000")
        self.assertGreater(DEFAULT_TEXTBOX_STYLE["border_radius_px"], 0)
        custom = merge_textbox_style({"bg_color": "#000000", "text_color": "#FACC15", "pad_x": 4})
        self.assertEqual(custom["bg_color"], "#000000")
        self.assertEqual(custom["pad_x"], 4)

        # 2. Khung che ôm SÁT VÁCH khung đỏ OCR (không phình rộng ra toàn màn hình), vẫn cam kết area >= raw_text
        raw_boxes = [
            {"x1": 280.0, "y1": 1440.0, "x2": 780.0, "y2": 1500.0},
        ]
        tight = compute_tight_cover_box(raw_boxes, frame_w=1080, frame_h=1920, pad_x=8, pad_y=6)
        assert tight is not None
        self.assertEqual(tight["x"], 272)
        self.assertEqual(tight["x2"], 788)
        self.assertEqual(tight["y"], 1434)
        self.assertEqual(tight["y2"], 1506)
        self.assertGreaterEqual(tight["box_area_px"], tight["raw_text_bbox"]["area_px"])

        # 3. Loại sạch chữ giao diện điện thoại nhỏ (< 2.2% chiều cao ~42px) & thanh đáy > 90%
        mixed = [
            {"x1": 240, "y1": 1450, "x2": 840, "y2": 1515, "text": "今天去摆摊"},  # 65px -> GIỮ
            {"x1": 60, "y1": 1760, "x2": 220, "y2": 1785, "text": "评论区"},      # 25px + đáy 92% -> LOẠI
            {"x1": 920, "y1": 1200, "x2": 1040, "y2": 1250, "text": "1.2w"},      # mép phải icon -> LOẠI
        ]
        cleaned = filter_ui_noise_boxes(mixed, frame_w=1080, frame_h=1920)
        self.assertEqual(len(cleaned), 1)
        self.assertEqual(cleaned[0]["text"], "今天去摆摊")

        # 4. Tách đúng dải phụ đề chính (không gộp lan tỏa 2 dải cách xa nhau thành nửa màn hình!)
        detections = [
            {"ts": 1.0, "boxes": [
                {"x1": 220, "y1": 1450, "x2": 860, "y2": 1515},
                {"x1": 300, "y1": 1060, "x2": 700, "y2": 1110},  # Chữ lạc ở giữa màn hình chỉ 1 frame
            ]},
            {"ts": 2.0, "boxes": [{"x1": 210, "y1": 1448, "x2": 870, "y2": 1518}]},
            {"ts": 3.0, "boxes": [{"x1": 230, "y1": 1452, "x2": 850, "y2": 1514}]},
        ]
        zones = cluster_burned_text_zones(detections, frame_w=1080, frame_h=1920, min_frame_hits=2)
        sub = zones["subtitle_zone_box"]
        assert sub is not None
        self.assertLess(sub["h"], 120)  # Gọn sát 1 dòng phụ đề (~80px), KHÔNG phình nửa màn hình!
        self.assertIsNone(zones["header_zone_box"])

        cues = compute_per_cue_boxes(
            zones["filtered_detections"],
            [
                {"id": 1, "start": 0.5, "end": 2.2, "text_vi": "Câu có chữ cháy"},
                {"id": 2, "start": 10.0, "end": 12.0, "text_vi": "Đoạn trống"},
            ],
            frame_w=1080,
            frame_h=1920,
            reference_band=sub,
        )
        self.assertIsNotNone(cues[0]["cover_box"])
        self.assertIsNone(cues[1]["cover_box"])

        # 5. Kiểm tra vẽ ảnh preview 1-1 bám sát khung đỏ (không khung xanh) + bắt được cả chữ giữa khung (cy ~ 0.45)
        from PIL import Image
        from douyin.src.ocr_mask import _draw_preview_image

        mid_zones = cluster_burned_text_zones(
            [
                {"ts": 1.0, "boxes": [{"x1": 200, "y1": 830, "x2": 880, "y2": 895}]},
                {"ts": 2.0, "boxes": [{"x1": 210, "y1": 832, "x2": 870, "y2": 896}]},
            ],
            frame_w=1080,
            frame_h=1920,
            min_frame_hits=2,
        )
        self.assertIsNotNone(mid_zones["subtitle_zone_box"])

        sample_img = Path(self._tmp.name) / "sample_frame.jpg"
        preview_out = Path(self._tmp.name) / "preview_out.jpg"
        Image.new("RGB", (1080, 1920), (30, 30, 30)).save(sample_img)
        _, red_covers = _draw_preview_image(
            sample_img,
            [{"x1": 240, "y1": 1450, "x2": 840, "y2": 1515, "text": "今天去摆摊"}],
            {**DEFAULT_TEXTBOX_STYLE, "translate_preview": False},
            preview_out,
        )
        self.assertTrue(preview_out.exists())
        self.assertEqual(len(red_covers), 1)
        self.assertEqual(red_covers[0]["x"], 240 - DEFAULT_TEXTBOX_STYLE["pad_x"])
        self.assertEqual(red_covers[0]["x2"], 840 + DEFAULT_TEXTBOX_STYLE["pad_x"])

    def test_ocr_overlap_resolution_spatial_temporal_and_wrapping(self) -> None:
        from PIL import Image
        from douyin.src.ocr_mask import (
            DEFAULT_TEXTBOX_STYLE,
            _draw_rounded_textbox_on_image,
            resolve_box_overlaps,
            resolve_temporal_overlaps,
        )

        # 1. OCR nhận trùng/lồng nhau + tách 2 mảnh trên cùng 1 dòng -> gộp sạch thành 1 hộp duy nhất
        same_line_and_dup = [
            {"x1": 200, "y1": 1440, "x2": 500, "y2": 1500, "text": "今天"},
            {"x1": 210, "y1": 1444, "x2": 490, "y2": 1496, "text": "今天"},  # trùng lồng bên trong
            {"x1": 520, "y1": 1442, "x2": 820, "y2": 1502, "text": "去摆摊"},  # mảnh phải cùng dòng
        ]
        r1 = resolve_box_overlaps(same_line_and_dup, frame_w=1080, frame_h=1920, pad_x=8, pad_y=6, min_gap_px=4)
        self.assertEqual(len(r1), 1)
        self.assertEqual(r1[0]["merged_count"], 3)
        self.assertEqual(r1[0]["x"], 192)
        self.assertEqual(r1[0]["x2"], 828)

        # 2. Hai dòng xếp gần nhau (raw gap = 8px, nếu cộng pad_y=6 sẽ chồng 4px) -> gọt lề giữ khe hở >= 4px, KHÔNG đè nhau!
        stacked_close = [
            {"x1": 220, "y1": 1400, "x2": 860, "y2": 1455, "text": "Dòng trên"},
            {"x1": 240, "y1": 1463, "x2": 840, "y2": 1518, "text": "Dòng dưới"},
        ]
        r2 = resolve_box_overlaps(stacked_close, frame_w=1080, frame_h=1920, pad_x=8, pad_y=6, min_gap_px=4)
        self.assertEqual(len(r2), 2)
        self.assertLessEqual(r2[0]["y2"] + 4, r2[1]["y"])  # Khe hở thực tế >= 4px, 0px chồng lấn!
        self.assertGreaterEqual(r2[0]["y2"], 1455)         # Vẫn che kín 100% chữ gốc dòng trên
        self.assertLessEqual(r2[1]["y"], 1463)             # Vẫn che kín 100% chữ gốc dòng dưới

        # 3. Chế độ mặc định ROW-BY-ROW: 4 dòng xếp sát (gồm dòng 4 ngắn bên trái) GIỮ NGUYÊN 4 HỘP RIÊNG bám đúng độ rộng từng dòng, 0px chồng lấn!
        four_rows = [
            {"x1": 100, "y1": 1260, "x2": 700, "y2": 1310, "text": "第一行内容很长"},
            {"x1": 100, "y1": 1311, "x2": 700, "y2": 1361, "text": "第二行内容很长"},
            {"x1": 100, "y1": 1360, "x2": 700, "y2": 1410, "text": "第三行 hơi cọ nhẹ 1px"},
            {"x1": 100, "y1": 1411, "x2": 280, "y2": 1461, "text": "第四行短"},
        ]
        r_rows = resolve_box_overlaps(four_rows, frame_w=1080, frame_h=1920, pad_x=8, pad_y=4, min_gap_px=2)
        self.assertEqual(len(r_rows), 4)
        for k in range(3):
            self.assertLessEqual(r_rows[k]["y2"], r_rows[k + 1]["y"])  # 0px chồng lấn giữa mọi cặp dòng liên tiếp!
        self.assertLess(r_rows[3]["w"], r_rows[0]["w"] // 2)           # Dòng 4 giữ nguyên hộp ngắn, KHÔNG phình rộng theo dòng 1!

        # Chế độ block (tùy chọn khi biên tập chủ động truyền layout_mode="block") vẫn gộp thành 1 khối đa dòng
        r_block = resolve_box_overlaps(
            four_rows, frame_w=1080, frame_h=1920, pad_x=8, pad_y=6, min_gap_px=4, layout_mode="block"
        )
        self.assertEqual(len(r_block), 1)
        self.assertEqual(r_block[0]["line_count"], 4)

        # 4. Chia câu tiếng Việt sang nhiều dòng row-by-row theo đúng tỷ lệ chiều rộng hộp
        from douyin.src.ocr_mask import _build_proportional_placeholder, _split_text_across_rows

        split_lines = _split_text_across_rows(
            "Chú mèo hôm nay nhìn hài quá đi mất thôi mọi người ơi",
            [r_rows[0], r_rows[3]],  # dòng 1 rộng ~616px, dòng 2 ngắn ~196px
        )
        self.assertEqual(len(split_lines), 2)
        self.assertGreater(len(split_lines[0]), len(split_lines[1]))
        self.assertTrue(all(ln.strip() for ln in split_lines))

        # 5. Chống chồng lấn thời gian giữa 2 câu SRT chạm/đè mốc giây
        cues = [
            {"id": 1, "start": 0.0, "end": 2.5, "text_vi": "Câu 1"},
            {"id": 2, "start": 2.3, "end": 5.0, "text_vi": "Câu 2 đè mốc"},
            {"id": 3, "start": 5.0, "end": 7.0, "text_vi": "Câu 3 chạm mốc"},
        ]
        clean_cues = resolve_temporal_overlaps(cues, min_gap_sec=0.02)
        self.assertEqual(len(clean_cues), 3)
        self.assertLess(clean_cues[0]["end"], clean_cues[1]["start"])
        self.assertLess(clean_cues[1]["end"], clean_cues[2]["start"])

        # 6. Hộp cố định kích thước (auto_expand_width=False) giữ gọn 1 dòng bên trong khung, KHÔNG tràn pixel;
        # còn hộp mặc định (auto_expand_width=True, font_size=36) tự mở rộng ngang giữ cố định cỡ chữ!
        tiny_box = {
            "x": 240, "y": 1540, "x2": 360, "y2": 1585, "w": 120, "h": 45,
            "line_count": 1, "auto_expand_width": False, "font_size": None,
        }
        self.assertEqual(_build_proportional_placeholder(tiny_box, 2), "Nhãn")
        tiny_rendered = _draw_rounded_textbox_on_image(
            Image.new("RGBA", (1080, 1920), (0, 0, 0, 255)),
            tiny_box,
            "Chữ tiếng Việt",
            DEFAULT_TEXTBOX_STYLE,
        )
        self.assertEqual(tiny_rendered.getpixel((280, 1538))[:3], (0, 0, 0))
        self.assertEqual(tiny_rendered.getpixel((280, 1587))[:3], (0, 0, 0))

    def test_recursive_user_search_parser_and_18_channel_manifest(self) -> None:
        from douyin.src.douyin_client import TikHubClient

        # 1. Đủ 15 kênh sạch trong manifest (chia đều 5/5/5, ghim sẵn 4 sec_user_id đã verify)
        names = [c["name"] for c in self.settings.channels_cfg["channels"]]
        self.assertEqual(len(names), 15)
        for new_ch in (
            "小李26号早上9点家乡红薯粉条年货节",
            "小罗下班再挣二百元",
            "邻家雨妹子",
            "乡野小狗狗",
            "金子闪电大明叔",
            "酸奶味的团子",
            "八爪鱼先生",
            "周大签",
        ):
            self.assertIn(new_ch, names)
        for dropped in ("李想要理想", "洁事帮", "蜂鸟快洁", "大漠叔叔", "阿星探店"):
            self.assertNotIn(dropped, names)

        # 2. Parse được mọi cấu trúc lồng sâu của TikHub fetch_user_search (business_data, data[].user_list, JSON string)
        client = TikHubClient(self.settings)

        p_business = {
            "code": 200,
            "data": {
                "business_data": [
                    {
                        "type": 4,
                        "data": {
                            "user_list": [
                                {
                                    "user_info": {
                                        "sec_uid": "MS4wLjABAAAA_TEST_DOG_123",
                                        "nickname": "乡野小狗狗",
                                        "unique_id": "dog999",
                                        "follower_count": 450000,
                                    }
                                }
                            ]
                        },
                    }
                ]
            },
        }
        hits1 = client._parse_users_from_payload(p_business, "乡野小狗狗", "/fetch_user_search")
        self.assertEqual(len(hits1), 1)
        self.assertEqual(hits1[0]["sec_user_id"], "MS4wLjABAAAA_TEST_DOG_123")
        self.assertEqual(hits1[0]["follower_count"], 450000)

        p_nested_str = {
            "code": 200,
            "data": {
                "data": [
                    {
                        "raw_data": json.dumps(
                            {
                                "user_info": {
                                    "sec_uid": "MS4wLjABAAAA_TEST_OCTO_456",
                                    "nickname": "八爪鱼先生",
                                    "follower_count": 880000,
                                }
                            },
                            ensure_ascii=False,
                        )
                    }
                ]
            },
        }
        hits2 = client._parse_users_from_payload(p_nested_str, "八爪鱼先生", "/fetch_user_search")
        self.assertEqual(len(hits2), 1)
        self.assertEqual(hits2[0]["sec_user_id"], "MS4wLjABAAAA_TEST_OCTO_456")

        # 3. Khóa trần run_max_requests=1 chặn tuyệt đối request thứ 2
        client.run_max_requests = 1
        client.run_requests_used = 1
        with self.assertRaises(BudgetExceededError):
            client._request_json("GET", "/api/v1/douyin/billboard/fetch_content_tag", billable=True)

        # 4. Đủ 15 kênh tủ active trong seed_channels.yaml (5 sáng / 5 trưa / 5 chiều) và 15/15 đã ghim sec_user_id!
        active_channels = [c for c in (self.settings.channels_cfg.get("channels") or []) if c.get("active")]
        self.assertEqual(len(active_channels), 15)
        self.assertTrue(all(str(c.get("sec_user_id") or "").startswith("MS4wLjABAAAA") for c in active_channels))

        # 5. Video từ kênh chỉ định (`source_kind="channel"`) BỎ lọc chấm điểm gắt — ngắn 12s, 0 tim, 60 ngày vẫn eligible=True!
        ch_vid = {
            "aweme_id": "7999000000000000001",
            "source_kind": "channel",
            "title": "",
            "duration_seconds": 12,
            "published_at": (datetime.now(timezone.utc) - timedelta(days=60)).isoformat(),
            "latest_digg_count": 0,
        }
        self.assertTrue(score_video(ch_vid, [], self.settings.scoring_cfg)["eligible"])

        # 6. Trích max_cursor & has_more để đào video cũ hơn (`--older`)
        cur, hm = client._extract_cursor_meta(
            {"code": 200, "data": {"max_cursor": 1734512000000, "has_more": 1, "aweme_list": []}}
        )
        self.assertEqual(cur, "1734512000000")
        self.assertTrue(hm)

    def test_studio_editor_catalog_voices_and_real_ffmpeg_render(self) -> None:
        import subprocess
        from douyin.src.studio_editor import (
            STUDIO_VOICE_PERSONAS,
            assemble_pcm_timeline,
            build_default_edit_spec,
            get_studio_catalog,
            normalize_studio_voice,
            render_studio_video,
        )

        # 1. Catalog có đủ 6 giọng Threads + mix_rule + no_tts, cùng font & BGM & SFX của Su Studio
        cat = get_studio_catalog()
        self.assertEqual(len(STUDIO_VOICE_PERSONAS), 6)
        self.assertEqual(normalize_studio_voice("Thanh Niên Hóng Biến"), "nam_hong_bien")
        self.assertEqual(normalize_studio_voice("Chị Google"), "chi_google_speed")
        self.assertEqual(normalize_studio_voice("Khứa tấu hài"), "khua_tau_hai")
        self.assertIn("BeVietnamPro-ExtraBold", cat["fonts"])
        self.assertGreater(len(cat["bgm_tracks"]), 0)
        self.assertGreater(len(cat["sfx_list"]), 0)

        # 2. Tạo 1 clip giả 2 giây (720x1280 + audio) bằng ffmpeg và render thật trọn phòng Studio Edit (no_tts để test offline 100%)
        bundle_dir = Path(self._tmp.name) / "studio_bundle"
        bundle_dir.mkdir(parents=True, exist_ok=True)
        src_mp4 = bundle_dir / "source.mp4"
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", "color=c=0x223344:s=720x1280:d=2:r=30",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                str(src_mp4),
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )

        spec = build_default_edit_spec(
            bundle_dir=bundle_dir,
            video_path=src_mp4,
            target_label="DY-STUDIO1",
            overrides={
                "voice": {"mode": "no_tts"},
                "ocr_mask": {
                    "enabled": True,
                    "mode": "custom",
                    "static_boxes": [
                        {
                            "x": 100, "y": 900, "x2": 620, "y2": 960, "w": 520, "h": 60,
                            "line_count": 1, "text_vi": "Hộp che chữ cháy sát vách",
                        }
                    ],
                },
                "header_banner": {"enabled": True, "title": "Cơm bò kho thị trấn", "badge": "PHẦN 1"},
                "cues": [
                    {
                        "id": 1,
                        "start": 0.2,
                        "end": 1.8,
                        "text_vi": "Phụ đề tiếng Việt kiểm thử phòng dựng 1 dòng cố định",
                        "box": {
                            "enabled": True,
                            "coord_space": "output",
                            "x": 120,
                            "y": 1440,
                            "w": 840,
                            "h": 72,
                            "font_size": 36,
                            "wrap": False,
                            "auto_expand_width": True,
                        },
                    },
                ],
            },
        )
        out_mp4 = bundle_dir / "DY-STUDIO1_final.mp4"
        manifest = render_studio_video(spec, out_mp4=out_mp4, work_dir=bundle_dir)

        self.assertEqual(manifest["status"], "ok")
        self.assertTrue(out_mp4.exists())
        self.assertEqual(manifest["video"]["width"], 1080)
        self.assertEqual(manifest["video"]["height"], 1920)
        self.assertGreater(manifest["video"]["duration_seconds"], 1.5)
        self.assertTrue(Path(manifest["manifest_path"]).exists())
        self.assertTrue(manifest["preview_jpg"] and Path(manifest["preview_jpg"]).exists())

        # 3. Kiểm tra nén mạnh preview gửi Telegram GIỮ NGUYÊN CHUẨN RATIO 9:16 (540x960)!
        from douyin.src.telegram_approval import _prepare_telegram_mp4

        up_path, tmp_tg, trimmed, up_w, up_h, up_dur = _prepare_telegram_mp4(out_mp4, force_compress_preview=True)
        try:
            self.assertFalse(trimmed)
            self.assertEqual(up_w, 540)
            self.assertEqual(up_h, 960)
            self.assertAlmostEqual(up_w / up_h, 9.0 / 16.0, places=3)
            self.assertGreater(up_dur, 1.5)
        finally:
            if tmp_tg and tmp_tg.exists():
                tmp_tg.unlink(missing_ok=True)

        # 4. Kiểm tra SSLContext cho Edge-TTS (nạp CA hệ thống, giữ TLS verification) + assemble_pcm_timeline
        import ssl
        from douyin.src.studio_editor import _build_edge_tts_ssl_context

        ctx = _build_edge_tts_ssl_context()
        self.assertIsInstance(ctx, ssl.SSLContext)
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)

        pcm_out = bundle_dir / "pcm_test.wav"
        assemble_pcm_timeline([], total_duration=1.5, out_wav=pcm_out)
        self.assertTrue(pcm_out.exists())
        self.assertGreater(pcm_out.stat().st_size, 100000)

    def test_director_mode_pick_and_douyin_dashboard_payload(self) -> None:
        import argparse
        from unittest.mock import patch
        from backend.dashboard.douyin import build_douyin_dashboard_payload
        from douyin.src.cli import cmd_pick

        # 1. Toàn bộ 15 kênh trong seed_channels.yaml có đủ sec_user_id, name_vi, content_summary_vi, cluster hợp lệ
        channels = self.settings.channels_cfg.get("channels") or []
        self.assertEqual(len(channels), 15)
        self.assertFalse(bool((self.settings.scoring_cfg.get("shortlist") or {}).get("send_telegram_on_crawl", True)))
        for ch in channels:
            self.assertTrue(str(ch.get("sec_user_id") or "").startswith("MS4wLjABAAAA"))
            self.assertTrue(str(ch.get("name_vi") or "").strip())
            self.assertTrue(str(ch.get("content_summary_vi") or "").strip())
            self.assertIn(ch.get("cluster"), ("food", "life_aff", "pets"))

        # 2. Nạp 3 video mẫu ở 3 trạng thái: inbox (discovered), rendered (preview_sent), rejected (nhãn trong kho)
        self.store.upsert_video(
            {
                "aweme_id": "7999000000000000101",
                "short_code": "DY-FOOD01",
                "author_name": "小李26号早上9点家乡红薯粉条年货节",
                "title": "500元做66份牛肉饭赶大集",
                "summary_vi": "Bỏ 500 tệ nấu 66 hộp cơm bò kho ra chợ phiên",
                "share_url": "https://www.douyin.com/video/7999000000000000101",
                "source_kind": "channel",
                "status": "discovered",
                "duration_seconds": 180,
                "latest_digg_count": 12000,
                "published_at": "2026-12-25T10:00:00+00:00",
            }
        )
        self.store.upsert_video(
            {
                "aweme_id": "7999000000000000102",
                "short_code": "DY-LIFE01",
                "author_name": "马俐管家·成都总部",
                "title": "深度保洁重度脏乱房",
                "summary_vi": "Giải cứu căn nhà rác ngập trần",
                "share_url": "https://www.douyin.com/video/7999000000000000102",
                "source_kind": "channel",
                "status": "preview_sent",
                "duration_seconds": 240,
                "latest_digg_count": 34000,
                "published_at": "2026-12-24T10:00:00+00:00",
            }
        )
        self.store.upsert_video(
            {
                "aweme_id": "7999000000000000103",
                "short_code": "DY-PETS01",
                "author_name": "乡野小狗狗",
                "title": "村口小狗今天偷吃玉米",
                "summary_vi": "Chó quê đi ăn trộm bắp ngoài ruộng",
                "share_url": "https://www.douyin.com/video/7999000000000000103",
                "source_kind": "channel",
                "status": "rejected",
                "duration_seconds": 95,
                "latest_digg_count": 5000,
                "published_at": "2026-12-23T10:00:00+00:00",
            }
        )
        self.store.log_crawl_run(
            run_kind="daily",
            status="ok",
            videos_seen=20,
            shortlisted_count=5,
            notes="slot=all; req=15; windows=[24]; hot=0; dl=0; mode=card",
        )

        # 3. Kiểm tra lệnh `pick` theo cluster, theo tên tiếng Việt & include_rejected + `mark-rendered`
        from douyin.src.cli import cmd_mark_rendered
        with patch("douyin.src.cli.build_store", return_value=self.store):
            res_mr = cmd_mark_rendered(argparse.Namespace(target="DY-FOOD01"), self.settings, {})
            self.assertEqual(res_mr["status"], "preview_sent")
            self.store.update_video_fields("7999000000000000101", {"status": "discovered"})

            res_food = cmd_pick(
                argparse.Namespace(cluster="food", channel=None, limit=2, include_rejected=False, approve=False),
                self.settings,
                {},
            )
            self.assertEqual(res_food["picked_count"], 1)
            self.assertEqual(res_food["videos"][0]["short_code"], "DY-FOOD01")

            res_pets_default = cmd_pick(
                argparse.Namespace(cluster="pets", channel=None, limit=2, include_rejected=False, approve=False),
                self.settings,
                {},
            )
            self.assertEqual(res_pets_default["picked_count"], 0)

            res_pets_rej = cmd_pick(
                argparse.Namespace(cluster="pets", channel="Cún Con Đồng Quê", limit=2, include_rejected=True, approve=True),
                self.settings,
                {},
            )
            self.assertEqual(res_pets_rej["picked_count"], 1)
            self.assertEqual(res_pets_rej["videos"][0]["status"], "approved")
            # Trả lại rejected để test payload dashboard bên dưới
            self.store.update_video_fields("7999000000000000103", {"status": "rejected"})

        # 4. Kiểm tra payload Tab 4 Douyin Dashboard (4 KPI, 3 cụm expand 15 kênh, 3 nhóm kho + link gốc + chi phí)
        fake_videos = self.store.list_videos(limit=100)
        fake_runs = [{"started_at": "2026-12-26T08:00:00+00:00", "notes": "slot=all; req=15; mode=card"}]
        with patch("backend.dashboard.douyin._fetch_from_supabase", return_value=(fake_videos, fake_runs, "supabase")):
            payload = build_douyin_dashboard_payload()
        self.assertEqual(payload["kpis"]["total_channels"], 15)
        self.assertEqual(payload["kpis"]["total_clusters"], 3)
        self.assertEqual(payload["kpis"]["rendered_videos"], 1)
        self.assertEqual(payload["kpis"]["inbox_videos"], 1)
        self.assertEqual(payload["kpis"]["rejected_videos"], 1)
        self.assertGreaterEqual(payload["kpis"]["requests_total"], 15)
        self.assertGreater(payload["kpis"]["estimated_cost_usd"], 0.0)
        self.assertEqual(len(payload["clusters"]), 3)
        self.assertEqual(sum(len(c["channels"]) for c in payload["clusters"]), 15)
        buckets = {v["short_code"]: v["bucket"] for v in payload["videos"]}
        self.assertEqual(buckets["DY-FOOD01"], "inbox")
        self.assertEqual(buckets["DY-LIFE01"], "rendered")
        self.assertEqual(buckets["DY-PETS01"], "rejected")
        self.assertTrue(payload["videos"][0]["share_url"].startswith("https://www.douyin.com/video/"))
        # Kiểm tra Proposed Posts: ưu tiên cụm ít render nhất (food=0 trước life_aff=1), đủ 3 cụm & sub-nội dung
        prop = payload["proposed_posts"]
        self.assertEqual(len(prop["by_cluster"]), 3)
        self.assertEqual(prop["balanced"][0]["short_code"], "DY-FOOD01")
        self.assertEqual(prop["balanced"][0]["sub_niche"], "stall")
        self.assertTrue(any(len(c["sub_niches"]) >= 2 for c in prop["by_cluster"]))
        self.assertEqual(len(payload["tikhub_runs"]), 1)
        self.assertEqual(payload["tikhub_runs"][0]["requests"], 15)

    def test_studio_tts_cache_hit_and_invalidation(self) -> None:
        import subprocess
        from unittest.mock import patch
        from douyin.src.studio_editor import _synthesize_cue_to_wav, tts_cache_key

        cache_dir = Path(self._tmp.name) / "tts_cache"
        calls: list[tuple[str, str]] = []

        def fake_edge(text: str, out_mp3: Path, *, voice: str, rate: str = "+0%", pitch: str = "+0Hz") -> Path:
            calls.append((text, voice))
            subprocess.run(
                ["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=520:duration=0.6", "-c:a", "libmp3lame", str(out_mp3)],
                check=True,
                capture_output=True,
                timeout=20,
            )
            return out_mp3

        # Khóa cache thay đổi khi đổi chữ, đổi giọng hoặc đổi tốc độ
        self.assertNotEqual(
            tts_cache_key("Câu một", "nam_hong_bien", 1.15),
            tts_cache_key("Câu hai", "nam_hong_bien", 1.15),
        )
        self.assertNotEqual(
            tts_cache_key("Câu một", "nam_hong_bien", 1.15),
            tts_cache_key("Câu một", "nu_ke_chuyen", 1.15),
        )

        with patch("douyin.src.studio_editor.run_edge_tts_to_file", side_effect=fake_edge):
            out1 = Path(self._tmp.name) / "c1.wav"
            _, hit1 = _synthesize_cue_to_wav("Xin chào cả nhà hôm nay bán bò kho", "nam_hong_bien", out1, cache_dir=cache_dir)
            self.assertFalse(hit1)
            self.assertEqual(len(calls), 1)
            self.assertTrue(out1.exists())

            # Lần 2 y hệt (ví dụ chỉ sửa textbox rồi studio-render lại) -> CACHE HIT 100%, 0 gọi TTS!
            out2 = Path(self._tmp.name) / "c2.wav"
            _, hit2 = _synthesize_cue_to_wav("Xin chào cả nhà hôm nay bán bò kho", "nam_hong_bien", out2, cache_dir=cache_dir)
            self.assertTrue(hit2)
            self.assertEqual(len(calls), 1)
            self.assertTrue(out2.exists())

            # Đổi giọng -> gọi lại TTS riêng cho giọng mới
            out3 = Path(self._tmp.name) / "c3.wav"
            _, hit3 = _synthesize_cue_to_wav("Xin chào cả nhà hôm nay bán bò kho", "nu_ke_chuyen", out3, cache_dir=cache_dir)
            self.assertFalse(hit3)
            self.assertEqual(len(calls), 2)

            # Ép làm mới (force_refresh=True) -> bỏ qua cache
            out4 = Path(self._tmp.name) / "c4.wav"
            _, hit4 = _synthesize_cue_to_wav(
                "Xin chào cả nhà hôm nay bán bò kho",
                "nam_hong_bien",
                out4,
                cache_dir=cache_dir,
                force_refresh=True,
            )
            self.assertFalse(hit4)
            self.assertEqual(len(calls), 3)

    def test_studio_cue_box_disable_and_single_uniform_box(self) -> None:
        import subprocess
        from douyin.src.studio_editor import build_default_edit_spec, render_studio_video

        bundle_dir = Path(self._tmp.name) / "textbox_bugfix_bundle"
        bundle_dir.mkdir(parents=True, exist_ok=True)
        src_mp4 = bundle_dir / "source.mp4"
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", "color=c=0x112233:s=720x1280:d=2:r=30",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                str(src_mp4),
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )

        # Giả lập ocr_mask.json bị tách 2 mảnh hộp cho cùng 1 câu (lỗi cũ tách 1 câu -> 2 hộp 2 cỡ chữ)
        (bundle_dir / "ocr_mask.json").write_text(
            json.dumps(
                {
                    "per_cue_boxes": [
                        {
                            "id": 1,
                            "cover_boxes": [
                                {"x": 80, "y": 950, "x2": 320, "y2": 1000, "w": 240, "h": 50, "source_text": "今天卖"},
                                {"x": 330, "y": 955, "x2": 640, "y2": 1005, "w": 310, "h": 50, "source_text": "牛肉饭"},
                            ],
                        }
                    ],
                    "red_box_covers": [
                        {"x": 80, "y": 950, "x2": 640, "y2": 1005, "w": 560, "h": 55, "source_text": "今天卖牛肉饭"}
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (bundle_dir / "script_vi.srt").write_text(
            "1\n00:00:00,100 --> 00:00:01,000\nHôm nay bán cơm bò kho ngoài chợ\n\n"
            "2\n00:00:01,050 --> 00:00:01,900\nCâu thứ hai cần tắt hẳn hộp chữ\n",
            encoding="utf-8",
        )

        # 1. build_default_edit_spec PHẢI gộp 2 mảnh OCR thành ĐÚNG 1 hộp cue["box"] + bù lề che kín 2 bên
        spec = build_default_edit_spec(bundle_dir=bundle_dir, video_path=src_mp4, target_label="DY-BOXFIX")
        self.assertIn("box", spec["cues"][0])
        self.assertNotIn("boxes", spec["cues"][0])
        self.assertGreaterEqual(spec["cues"][0]["box"]["w"], 840)  # (640-80)*1.5 = 840 + 64px lề che kín hai bên
        self.assertEqual(spec["ocr_mask"]["per_cue_boxes"], [])
        self.assertEqual(spec["ocr_mask"]["static_boxes"], [])

        # 2. Tắt phụ đề + tắt hẳn hộp câu 2 bằng box.enabled=False -> chỉ vẽ ĐÚNG 1 hộp cho câu 1, câu 2 = 0 hộp!
        spec["voice"]["mode"] = "no_tts"
        spec["subtitles"]["enabled"] = False
        spec["cues"][1]["box"] = {"enabled": False, "coord_space": "output", "x": 100, "y": 1400, "w": 800, "h": 70}
        # Kể cả nếu ocr_mask.per_cue_boxes còn sót dữ liệu cũ, render vẫn TUYỆT ĐỐI không fallback vẽ lại!
        spec["ocr_mask"]["per_cue_boxes"] = [
            {"id": 2, "cover_box": {"x": 80, "y": 950, "x2": 640, "y2": 1005, "w": 560, "h": 55}}
        ]
        m1 = render_studio_video(spec, out_mp4=bundle_dir / "out1.mp4", work_dir=bundle_dir)
        self.assertEqual(m1["cue_boxes_drawn"], 1)
        self.assertEqual(m1["static_boxes_drawn"], 0)
        self.assertEqual(m1["ocr_boxes_applied"], 1)

        # 3. Tắt hẳn TẤT CẢ các hộp (box=None + box.enabled=False) -> vẽ 0 hộp, không tự quét OCR lại hay hiện static_boxes!
        spec["cues"][0]["box"] = None
        spec["cues"][1]["hide_box"] = True
        m2 = render_studio_video(spec, out_mp4=bundle_dir / "out2.mp4", work_dir=bundle_dir)
        self.assertEqual(m2["cue_boxes_drawn"], 0)
        self.assertEqual(m2["static_boxes_drawn"], 0)
        self.assertEqual(m2["ocr_boxes_applied"], 0)

        # 4. Kiểm tra ưu tiên tuyệt đối: khi cue còn sót `boxes` cũ NHƯNG biên tập đặt `box` mới (hoặc `box: null`) -> `box` THẮNG TUYỆT ĐỐI!
        spec["cues"][0]["boxes"] = [
            {"enabled": True, "coord_space": "output", "x": 100, "y": 1400, "w": 300, "h": 60},
            {"enabled": True, "coord_space": "output", "x": 450, "y": 1400, "w": 300, "h": 60},
        ]
        spec["cues"][0]["box"] = {"enabled": True, "coord_space": "output", "x": 80, "y": 1400, "w": 920, "h": 74, "font_size": 36, "wrap": False}
        m3 = render_studio_video(spec, out_mp4=bundle_dir / "out3.mp4", work_dir=bundle_dir)
        self.assertEqual(m3["cue_boxes_drawn"], 1)  # Vẽ đúng 1 hộp của biên tập, bỏ qua 2 hộp `boxes` cũ!

        spec["cues"][0]["box"] = None  # Tắt hẳn dù `boxes` cũ vẫn còn sót trong JSON
        m4 = render_studio_video(spec, out_mp4=bundle_dir / "out4.mp4", work_dir=bundle_dir)
        self.assertEqual(m4["cue_boxes_drawn"], 0)

    def test_whisper_ocr_cross_match_and_fast_test_slice_mode(self) -> None:
        import subprocess
        from douyin.src.ocr_mask import align_ocr_with_whisper, compute_per_cue_boxes
        from douyin.src.studio_editor import parse_timestamp_sec, render_studio_video

        # 1. Khớp chéo OCR × Whisper: giữ chữ cháy phụ đề, LOẠI SẠCH chữ bao bì sản phẩm / biển hiệu quán!
        dets = [
            {
                "ts": 1.0,
                "boxes": [
                    # Chữ in trên bao bì sản phẩm ở giữa trên -> KHÔNG khớp lời nói Whisper -> phải bị loại!
                    {"x1": 180, "y1": 360, "x2": 520, "y2": 420, "text": "康师傅红烧牛肉面净含量105克"},
                    # Chữ cháy phụ đề thật ở dưới -> khớp với Whisper "今天花五百块做了牛肉饭" -> phải được giữ!
                    {"x1": 110, "y1": 960, "x2": 610, "y2": 1015, "text": "今天花五百块做了牛肉饭"},
                ],
            },
            {
                "ts": 3.0,
                "boxes": [
                    # Biển hiệu quán ăn phía sau -> KHÔNG khớp Whisper -> phải bị loại!
                    {"x1": 200, "y1": 240, "x2": 480, "y2": 300, "text": "老王小吃店欢迎光临"},
                    # Phụ đề cháy thật -> khớp Whisper "大家看看香不香" -> giữ!
                    {"x1": 160, "y1": 962, "x2": 560, "y2": 1016, "text": "大家看看香不香"},
                ],
            },
        ]
        segs = [
            {"id": 1, "start": 0.5, "end": 2.0, "text_zh": "今天花五百块做了牛肉饭", "text_vi": "Nay bỏ 500 tệ nấu cơm bò kho"},
            {"id": 2, "start": 2.2, "end": 4.0, "text_zh": "大家看看香不香", "text_vi": "Mọi người xem có thơm không"},
        ]
        aligned = align_ocr_with_whisper(dets, segs, frame_w=720, frame_h=1280)
        self.assertTrue(aligned["enabled"])
        self.assertEqual(aligned["confirmed_boxes"], 2)
        self.assertEqual(aligned["rejected_scene_boxes"], 2)
        for fd in aligned["aligned_detections"]:
            self.assertEqual(len(fd["boxes"]), 1)
            self.assertNotIn("康师傅", fd["boxes"][0]["text"])
            self.assertNotIn("老王小吃", fd["boxes"][0]["text"])

        per_cue = compute_per_cue_boxes(aligned["aligned_detections"], segs, frame_w=720, frame_h=1280)
        self.assertEqual(len(per_cue), 2)
        self.assertTrue(all(len(c["cover_boxes"]) == 1 and c["whisper_aligned"] for c in per_cue))

        # 2. Chế độ test nhanh (test_slice): cắt 1.5s từ giữa video 5s -> chỉ render đúng câu trong khoảng [2.0s, 3.5s]!
        self.assertEqual(parse_timestamp_sec("01:15.5"), 75.5)
        bundle_dir = Path(self._tmp.name) / "test_slice_bundle"
        bundle_dir.mkdir(parents=True, exist_ok=True)
        src_mp4 = bundle_dir / "source.mp4"
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", "color=c=0x223344:s=720x1280:d=5:r=30",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=5",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                str(src_mp4),
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )
        spec = {
            "source_video": str(src_mp4),
            "target": "DY-SLICE1",
            "voice": {"mode": "no_tts"},
            "subtitles": {"enabled": False},
            "ocr_mask": {"enabled": True, "mode": "auto"},
            "test_slice": {"enabled": True, "start": "0:02", "duration": 1.5},
            "cues": [
                {"id": 1, "start": 0.2, "end": 1.5, "text_vi": "Câu ngoài đoạn test 1", "box": {"enabled": True, "x": 80, "y": 1400, "w": 920, "h": 72}},
                {"id": 2, "start": 2.2, "end": 3.3, "text_vi": "Câu nằm trong đoạn test", "box": {"enabled": True, "x": 80, "y": 1400, "w": 920, "h": 72}},
                {"id": 3, "start": 3.8, "end": 4.8, "text_vi": "Câu ngoài đoạn test 2", "box": {"enabled": True, "x": 80, "y": 1400, "w": 920, "h": 72}},
            ],
        }
        out_mp4 = bundle_dir / "DY-SLICE1_test.mp4"
        manifest = render_studio_video(spec, out_mp4=out_mp4, work_dir=bundle_dir)
        self.assertEqual(manifest["status"], "ok")
        self.assertEqual(manifest["test_slice"]["start"], 2.0)
        self.assertEqual(manifest["test_slice"]["duration"], 1.5)
        self.assertEqual(manifest["test_slice"]["cues_in_slice"], 1)
        self.assertEqual(manifest["cue_boxes_drawn"], 1)
        self.assertLess(manifest["video"]["duration_seconds"], 2.0)
        self.assertGreater(manifest["video"]["duration_seconds"], 1.2)

    def test_global_textbox_optimization_uniform_font_height_y_and_colors(self) -> None:
        from douyin.src.studio_editor import optimize_global_cue_boxes

        entries = [
            {
                "idx": 0,
                "text": "Câu ngắn mở đầu",
                "boxes": [{"x": 200, "y": 1412, "x2": 820, "y2": 1474, "w": 620, "h": 62, "font_size": 42, "bg_color": "#FFEE00"}],
            },
            {
                "idx": 1,
                "text": "Hôm nay bỏ năm trăm tệ nấu sáu mươi sáu phần cơm bò kho mang ra chợ thị trấn bán",
                "boxes": [{"x": 90, "y": 1435, "x2": 980, "y2": 1525, "w": 890, "h": 90, "font_size": 28, "bg_color": "#EEEEEE"}],
            },
            {
                "idx": 2,
                "text": "Câu đã tắt hộp phải giữ nguyên 0 hộp",
                "boxes": [],
            },
            {
                "idx": 3,
                "text": "Hộp ghim ngoại lệ không bị sửa",
                "boxes": [{"x": 100, "y": 300, "x2": 500, "y2": 360, "w": 400, "h": 60, "pin_custom": True, "bg_color": "#000000"}],
            },
        ]

        summary = optimize_global_cue_boxes(
            entries,
            opt_cfg={
                "enabled": True,
                "uniform_font_size": True,
                "font_size": 38,
                "auto_fit_global_font": True,
                "uniform_height": True,
                "uniform_y": True,
                "uniform_colors": True,
                "bg_color": "#FFFFFF",
                "text_color": "#111827",
                "lock_width": True,
                "wrap": False,
            },
            base_style={},
            out_w=1080,
            out_h=1920,
        )

        self.assertEqual(summary["cues_optimized"], 2)
        b0 = entries[0]["boxes"][0]
        b1 = entries[1]["boxes"][0]
        # Cùng cỡ chữ (tự hạ đồng nhất để câu dài nhất lọt gọn 1 dòng!), cùng độ cao, cùng trục Y, cùng chiều rộng & cùng màu!
        self.assertEqual(b0["font_size"], b1["font_size"])
        self.assertLessEqual(b0["font_size"], 38)
        self.assertGreaterEqual(b0["font_size"], 22)
        self.assertEqual(b0["h"], b1["h"])
        self.assertEqual(b0["y"], b1["y"])
        self.assertEqual(b0["w"], b1["w"])
        self.assertEqual(b0["bg_color"], "#FFFFFF")
        self.assertEqual(b1["bg_color"], "#FFFFFF")
        self.assertEqual(b0["text_color"], "#111827")
        self.assertEqual(b1["text_color"], "#111827")
        # Câu đã tắt vẫn 0 hộp; câu pin_custom vẫn giữ nguyên y=300 & bg=#000000
        self.assertEqual(entries[2]["boxes"], [])
        self.assertEqual(entries[3]["boxes"][0]["y"], 300)
        self.assertEqual(entries[3]["boxes"][0]["bg_color"], "#000000")

        # Kiểm tra lọc Outlier phình to: 4 câu chuẩn (y≈1430, h≈66, w≈560) + 1 câu Outlier bị dính chữ nền phình h=280, w=990, y=1100!
        noisy_entries = [
            {"idx": 0, "cue": {"id": 1}, "text": "Câu chuẩn 1", "boxes": [{"x": 260, "y": 1428, "x2": 820, "y2": 1494, "w": 560, "h": 66}]},
            {"idx": 1, "cue": {"id": 2}, "text": "Câu chuẩn 2", "boxes": [{"x": 240, "y": 1432, "x2": 840, "y2": 1500, "w": 600, "h": 68}]},
            {"idx": 2, "cue": {"id": 3}, "text": "Câu chuẩn 3", "boxes": [{"x": 250, "y": 1430, "x2": 830, "y2": 1496, "w": 580, "h": 66}]},
            {"idx": 3, "cue": {"id": 4}, "text": "Câu chuẩn 4", "boxes": [{"x": 255, "y": 1429, "x2": 825, "y2": 1495, "w": 570, "h": 66}]},
            # Outlier bị dính chữ xung quanh làm phình to bất thường!
            {"idx": 4, "cue": {"id": 5}, "text": "Câu bị dính chữ nền", "boxes": [{"x": 30, "y": 1100, "x2": 1020, "y2": 1380, "w": 990, "h": 280}]},
        ]
        res_noisy = optimize_global_cue_boxes(
            noisy_entries,
            opt_cfg={"enabled": True, "font_size": 34, "uniform_height": True, "uniform_y": True, "uniform_colors": True},
            base_style={},
            out_w=1080,
            out_h=1920,
        )
        self.assertEqual(res_noisy["inliers_count"], 4)
        self.assertEqual(res_noisy["outliers_healed_count"], 1)
        self.assertEqual(res_noisy["outliers_healed_cues"], [5])
        # Độ cao chuẩn KHÔNG bị kéo phình theo h=280 của outlier!
        self.assertLess(res_noisy["h"], 100)
        self.assertGreater(res_noisy["y"], 1380)
        # Câu #5 (outlier) đã được nắn gọn về đúng (y, h) chuẩn và thu gọn chiều rộng từ 990px về chuẩn ôm sát chữ Việt!
        healed_box = noisy_entries[4]["boxes"][0]
        self.assertEqual(healed_box["h"], res_noisy["h"])
        self.assertEqual(healed_box["y"], res_noisy["y"])
        self.assertLess(healed_box["w"], 720)
        self.assertTrue(healed_box.get("healed_from_outlier"))

    def test_two_layer_blur_and_auto_time_split_tight_width(self) -> None:
        import subprocess
        from douyin.src.ocr_mask import build_chinese_blur_spans
        from douyin.src.studio_editor import (
            _compute_tight_pill_box,
            optimize_global_cue_boxes,
            render_studio_video,
            split_visual_cue_by_time,
        )

        # 1. Lớp 1 (build_chinese_blur_spans): chỉ mờ vùng chữ Trung trong dải Y* phụ đề, BỎ QUA chữ trên bao bì (红薯粉条) phía trên!
        dets = [
            {
                "ts": 0.5,
                "boxes": [
                    {"x1": 160, "y1": 520, "x2": 560, "y2": 600, "text": "红薯粉条"},  # chữ bao bì ngoài dải Y* -> BỎ!
                    {"x1": 140, "y1": 960, "x2": 580, "y2": 1015, "text": "先把粉条拆开"},  # chữ cháy phụ đề -> GIỮ!
                ],
            },
            {
                "ts": 1.5,
                "boxes": [
                    {"x1": 150, "y1": 962, "x2": 570, "y2": 1016, "text": "先把粉条拆开"},  # nối liền mạch thành 1 span!
                ],
            },
        ]
        blur_spans = build_chinese_blur_spans(
            dets,
            frame_w=720,
            frame_h=1280,
            locked_y_band=[910.0, 1060.0],
            sample_fps=1.0,
        )
        self.assertEqual(len(blur_spans), 1)
        self.assertGreaterEqual(blur_spans[0]["y"], 900)  # Tuyệt đối không chạm vùng bao bì y=520!
        self.assertNotIn("红薯粉条", blur_spans[0]["source_text"])
        self.assertGreater(blur_spans[0]["end"] - blur_spans[0]["start"], 1.5)

        # 2. Tự động chia câu tiếng Việt siêu dài theo thời gian (giữ nguyên cỡ chữ to rõ 42px, không co xuống 22px!)
        long_vi = (
            "Hôm nay mình bỏ năm trăm tệ nấu sáu mươi sáu phần cơm bò kho, "
            "mang ra chợ thị trấn bán từ sáng sớm xem có gỡ lại vốn không nha"
        )
        chunks = split_visual_cue_by_time(
            long_vi,
            0.0,
            6.0,
            font_size=42,
            max_width_px=860,
            max_chars=38,
        )
        self.assertGreaterEqual(len(chunks), 3)
        self.assertAlmostEqual(chunks[0][0], 0.0, places=2)
        self.assertAlmostEqual(chunks[-1][1], 6.0, places=2)
        for k in range(len(chunks) - 1):
            self.assertLess(chunks[k][1], chunks[k + 1][0])  # Nửa mở, 0 chồng lấn giữa các nhịp!
        for _, _, ch_txt in chunks:
            self.assertLessEqual(len(ch_txt), 42)

        # 3. Hộp câu ngắn ("Đầu tiên bóc gói miến ra đã.") LUÔN ôm sát chữ Việt (~550px), KHÔNG kéo thanh trắng 1040px!
        wide_raw = {"x": 20, "y": 1440, "x2": 1060, "y2": 1518, "w": 1040, "h": 78}
        tight_short = _compute_tight_pill_box(
            wide_raw,
            "Đầu tiên bóc gói miến ra đã.",
            font_family="BeVietnamPro-ExtraBold",
            font_size=42,
            out_w=1080,
            center_x=540.0,
        )
        self.assertLess(tight_short["w"], 700)
        self.assertGreater(tight_short["w"], 360)

        # Global Optimize mặc định KHÔNG co chữ xuống 22px và KHÔNG kéo dài width!
        entries_h_a = [
            {"idx": 0, "cue": {"id": 1}, "text": "Đầu tiên bóc gói miến ra đã.", "boxes": [dict(wide_raw)]},
            {"idx": 1, "cue": {"id": 2}, "text": long_vi, "boxes": [dict(wide_raw)]},
        ]
        opt_res = optimize_global_cue_boxes(
            entries_h_a,
            opt_cfg={"enabled": True},
            base_style={},
            out_w=1080,
            out_h=1920,
        )
        self.assertEqual(opt_res["font_size"], 42)
        self.assertTrue(opt_res["tight_width"])
        self.assertLess(entries_h_a[0]["boxes"][0]["w"], 700)

        # 4. Render FFmpeg thật end-to-end: Lớp 1 boxblur chọn lọc + Lớp 2 tự tách nhịp thời gian ôm sát chữ!
        bundle_dir = Path(self._tmp.name) / "two_layer_bundle"
        bundle_dir.mkdir(parents=True, exist_ok=True)
        src_mp4 = bundle_dir / "source.mp4"
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", "color=c=0x223344:s=720x1280:d=4:r=30",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                str(src_mp4),
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )
        spec = {
            "source_video": str(src_mp4),
            "target": "DY-2LAYER",
            "voice": {"mode": "no_tts"},
            "subtitles": {"enabled": False},
            "ocr_mask": {
                "enabled": True,
                "mode": "auto",
                "blur_chinese_layer": {
                    "enabled": True,
                    "blur_strength": 14,
                    "spans": [
                        {"coord_space": "output", "start": 0.1, "end": 3.8, "x": 120, "y": 1438, "w": 840, "h": 78}
                    ],
                },
                "global_optimize": {"enabled": True, "font_size": 42},
            },
            "cues": [
                {
                    "id": 1,
                    "start": 0.1,
                    "end": 1.1,
                    "text_vi": "Đầu tiên bóc gói miến ra đã.",
                    "box": {"enabled": True, "coord_space": "output", "x": 20, "y": 1440, "w": 1040, "h": 76},
                },
                {
                    "id": 2,
                    "start": 1.2,
                    "end": 3.9,
                    "text_vi": long_vi,
                    "box": {"enabled": True, "coord_space": "output", "x": 20, "y": 1440, "w": 1040, "h": 76},
                },
            ],
        }
        out_mp4 = bundle_dir / "DY-2LAYER_final.mp4"
        manifest = render_studio_video(spec, out_mp4=out_mp4, work_dir=bundle_dir)
        self.assertEqual(manifest["status"], "ok")
        self.assertTrue(out_mp4.exists())
        self.assertEqual(manifest["blur_chinese_layer"]["spans_applied"], 1)
        self.assertTrue(manifest["visual_cues_split"]["enabled"])
        self.assertTrue(manifest["visual_cues_split"]["tight_width"])
        self.assertGreaterEqual(manifest["visual_cues_split"]["rendered_chunks"], 4)
        self.assertEqual(manifest["global_optimize"]["font_size"], 42)

    def test_auto_categorized_output_routing_for_3_tiktok_channels(self) -> None:
        base = Path(self._tmp.name) / "douyin_videos"

        # 1. food -> Thèm Là Ăn/<channel>
        p_food, r_food = self.settings.resolve_categorized_output_dir(
            base_dir=base,
            record={"author_sec_uid": "MS4wLjABAAAApy23ILptIoMAxohEQHXfXqNfQfpACWw77BwB5xAu6X0", "author_name": "小李26号早上9点家乡红薯粉条年货节"},
        )
        self.assertEqual(p_food, base / "Thèm Là Ăn" / "Tiểu Lý - Chợ thị trấn")
        self.assertEqual(r_food["category_folder"], "Thèm Là Ăn")
        self.assertEqual(r_food["channel_folder"], "Tiểu Lý - Chợ thị trấn")

        # 2. pets -> Xóm Bốn Chân/<channel>
        p_pets, r_pets = self.settings.resolve_categorized_output_dir(
            base_dir=base,
            meta={"author_name": "乡野小狗狗"},
        )
        self.assertEqual(p_pets, base / "Xóm Bốn Chân" / "Cún Con Đồng Quê")
        self.assertEqual(r_pets["cluster"], "pets")

        # 3. life_aff -> Xem Là Cuốn/<channel>
        p_life, r_life = self.settings.resolve_categorized_output_dir(
            base_dir=base,
            record={"author_name": "马俐管家·成都总部"},
        )
        self.assertEqual(p_life, base / "Xem Là Cuốn" / "Quản Gia Mã Lỵ - Dọn nhà")
        self.assertEqual(r_life["cluster"], "life_aff")

        # 4. Bản test slice tự vào _tests/ để không làm bẩn 3 thư mục đăng kênh!
        p_test, r_test = self.settings.resolve_categorized_output_dir(
            base_dir=base,
            record={"author_name": "乡野小狗狗"},
            is_test_slice=True,
        )
        self.assertEqual(p_test, base / "_tests")
        self.assertEqual(r_test["category_folder"], "_tests")

        # 5. Khởi tạo đủ 15 subfolder trong 3 thư mục kênh TikTok
        created = self.settings.ensure_output_tree(base)
        self.assertEqual(len(created), 15)
        self.assertTrue((base / "Thèm Là Ăn" / "Tiểu La - Cổng trường").is_dir())
        self.assertTrue((base / "Xóm Bốn Chân" / "Đoàn Tử Vị Sữa Chua").is_dir())
        self.assertTrue((base / "Xem Là Cuốn" / "Lão Ba Bình Trắc - Test đồ").is_dir())

    def test_chunked_gemini_translation_and_single_pass_concat_overlay_timing(self) -> None:
        import subprocess
        from unittest.mock import patch
        from PIL import Image
        from douyin.src.predub import translate_and_compress_segments
        from douyin.src.studio_editor import _apply_overlays_single_pass_concat

        # 1. Dịch video dài 140 câu -> tự chia 3 lô (55 + 55 + 30), dịch đủ 140/140 câu (0 cụt đuôi tiếng Trung!)
        segs_140 = [
            {"id": i, "start": float(i - 1) * 2.0, "end": float(i) * 2.0, "text_zh": f"第{i}句测试"}
            for i in range(1, 141)
        ]
        call_sizes: list[int] = []

        def fake_gemini(_url: str, _key: str, prompt: str, **_kw: object) -> dict:
            marker = "Dữ liệu segments:\n"
            payload = json.loads(prompt.split(marker, 1)[1])
            call_sizes.append(len(payload))
            res: dict = {
                "segments": [{"id": x["id"], "text_vi": f"Câu Việt số {x['id']}"} for x in payload]
            }
            if payload and payload[0]["id"] == 1:
                res.update(
                    {
                        "hook_vi": "Hook mở đầu cuốn!",
                        "summary_vi": "Tóm tắt chuẩn",
                        "caption_vi": "Caption chuẩn",
                        "hashtags_vi": ["xuhuong"],
                    }
                )
            return res

        self.settings.gemini_api_key = "fake-gemini-key"
        with patch("douyin.src.predub._call_gemini_json_with_retry", side_effect=fake_gemini):
            tr = translate_and_compress_segments(segs_140, {"title": "Long 16m video"}, self.settings, batch_size=55)

        self.assertEqual(call_sizes, [55, 55, 30])
        self.assertEqual(tr["translation_batches"], 3)
        self.assertEqual(tr["translation_errors"], [])
        self.assertEqual(len(tr["segments"]), 140)
        self.assertEqual(tr["segments"][0]["text_vi"], "Câu Việt số 1")
        self.assertEqual(tr["segments"][-1]["text_vi"], "Câu Việt số 140")

        # 2. Kiểm tra chính xác từng mili-giây của 1-pass concat overlay stream (pixel đỏ ở 0.9s, nền tối ở 1.5s, pixel xanh ở 2.1s!)
        td = Path(self._tmp.name) / "concat_ov_test"
        td.mkdir(parents=True, exist_ok=True)
        base_mp4 = td / "base.mp4"
        out_mp4 = td / "out.mp4"
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", "color=c=0x101010:s=360x640:d=3.0:r=30",
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                str(base_mp4),
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )
        red_png = td / "red.png"
        green_png = td / "green.png"
        img_r = Image.new("RGBA", (360, 640), (0, 0, 0, 0))
        img_r.paste((240, 20, 20, 255), [80, 260, 280, 380])
        img_r.save(red_png)
        img_g = Image.new("RGBA", (360, 640), (0, 0, 0, 0))
        img_g.paste((20, 230, 20, 255), [80, 260, 280, 380])
        img_g.save(green_png)

        _apply_overlays_single_pass_concat(
            base_mp4,
            [],
            [(red_png, 0.5, 1.3), (green_png, 1.7, 2.5)],
            out_mp4,
            tmp_dir=td,
        )
        self.assertTrue(out_mp4.exists())

        def _sample_center_rgb(ts: float) -> tuple[int, int, int]:
            jpg = td / f"probe_{ts:.2f}.png"
            subprocess.run(
                ["ffmpeg", "-y", "-ss", f"{ts:.2f}", "-i", str(out_mp4), "-frames:v", "1", str(jpg)],
                check=True,
                capture_output=True,
                timeout=15,
            )
            return Image.open(jpg).convert("RGB").getpixel((180, 320))

        rgb_01 = _sample_center_rgb(0.10)  # Nền tối trước overlay 1
        rgb_09 = _sample_center_rgb(0.90)  # Overlay 1 ĐỎ
        rgb_15 = _sample_center_rgb(1.50)  # Khoảng trống trong suốt giữa 2 overlay
        rgb_21 = _sample_center_rgb(2.10)  # Overlay 2 XANH LÁ
        rgb_28 = _sample_center_rgb(2.80)  # Nền tối sau overlay 2

        self.assertLess(rgb_01[0], 40)
        self.assertGreater(rgb_09[0], 180)
        self.assertLess(rgb_09[1], 60)
        self.assertLess(rgb_15[0], 40)
        self.assertLess(rgb_15[1], 40)
        self.assertGreater(rgb_21[1], 170)
        self.assertLess(rgb_21[0], 60)
        self.assertLess(rgb_28[1], 40)

    def test_subtitle_locks_to_actual_dub_audio_duration_not_long_whisper_window(self) -> None:
        import subprocess
        from unittest.mock import patch
        from PIL import Image
        from douyin.src.studio_editor import render_studio_video

        td = Path(self._tmp.name) / "dub_sync_test"
        td.mkdir(parents=True, exist_ok=True)
        src_mp4 = td / "source.mp4"
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", "color=c=0x101010:s=720x1280:d=6.0:r=30",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=6.0",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                str(src_mp4),
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )

        # Giả lập giọng TTS đọc câu 1 chỉ tốn đúng 1.5 giây dù Whisper mở khung tới 5.5 giây!
        def fake_synth(text: str, voice_id: str, out_wav: Path, **_kw: object) -> tuple[Path, bool]:
            subprocess.run(
                [
                    "ffmpeg", "-y",
                    "-f", "lavfi", "-i", "sine=frequency=520:duration=1.5",
                    "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le",
                    str(out_wav),
                ],
                check=True,
                capture_output=True,
                timeout=15,
            )
            return out_wav, False

        spec = {
            "source_video": str(src_mp4),
            "target": "DY-SYNC1",
            "voice": {"mode": "chi_google_speed", "cache_enabled": False},
            "subtitles": {"enabled": False},
            "ocr_mask": {
                "enabled": True,
                "mode": "auto",
                "blur_chinese_layer": {"enabled": False, "spans": []},
                "global_optimize": {"enabled": True, "font_size": 42, "h": 80, "y": 1400},
            },
            "cues": [
                {
                    "id": 1,
                    "start": 0.0,
                    "end": 5.5,
                    "text_vi": "Câu mở đầu giọng đọc chỉ mất một giây rưỡi.",
                    "box": {"enabled": True, "coord_space": "output", "x": 120, "y": 1400, "w": 840, "h": 80},
                }
            ],
        }
        out_mp4 = td / "DY-SYNC1_final.mp4"
        with patch("douyin.src.studio_editor._synthesize_cue_to_wav", side_effect=fake_synth):
            manifest = render_studio_video(spec, out_mp4=out_mp4, work_dir=td)

        self.assertEqual(manifest["status"], "ok")
        self.assertAlmostEqual(manifest["voices_used"][0]["end"], 1.5, delta=0.15)

        def _probe_pill_brightness(ts: float) -> int:
            jpg = td / f"sync_{ts:.2f}.png"
            subprocess.run(
                ["ffmpeg", "-y", "-ss", f"{ts:.2f}", "-i", str(out_mp4), "-frames:v", "1", str(jpg)],
                check=True,
                capture_output=True,
                timeout=15,
            )
            im = Image.open(jpg).convert("RGB")
            # Lấy điểm trên mép nền trắng của pill ở y=1412 (cùng vùng hộp y=1400..1480, x=540)
            return sum(im.getpixel((540, 1410))) // 3

        # Tại t=0.6s (đang đọc): hộp vàng #F9DD4A phải HIỆN (độ sáng trung bình ~181 > 150)
        self.assertGreater(_probe_pill_brightness(0.60), 150)
        # Tại t=3.5s (giọng đã đọc xong từ 1.5s): hộp trắng phải TẮT HẲN (< 40), KHÔNG kéo dài tới 5.5s!
        self.assertLess(_probe_pill_brightness(3.50), 40)

    def test_dynamic_y_subtitle_blur_and_ocr_gap_rescue(self) -> None:
        from douyin.src.ocr_mask import (
            align_ocr_with_whisper,
            build_chinese_blur_spans,
            rescue_whisper_gaps_with_ocr,
        )

        # 1. Dynamic-Y: sub thường ở y=950, riêng giây 3.0 nhảy lên y=600 khớp Whisper; chữ bao bì 红薯粉条 không khớp -> phải LOẠI!
        dets = [
            {"ts": 1.0, "boxes": [{"x1": 140, "y1": 940, "x2": 580, "y2": 990, "text": "这次我们接到社区的任务"}]},
            {"ts": 2.0, "boxes": [{"x1": 150, "y1": 942, "x2": 570, "y2": 992, "text": "改善大爷的居住环境"}]},
            {
                "ts": 3.0,
                "boxes": [
                    {"x1": 140, "y1": 590, "x2": 580, "y2": 640, "text": "突然跳到中间的字幕"},  # nhảy Y nhưng khớp Whisper -> GIỮ!
                    {"x1": 120, "y1": 420, "x2": 360, "y2": 480, "text": "红薯粉条"},          # bao bì không khớp -> LOẠI!
                ],
            },
            {"ts": 5.0, "boxes": []},  # cảnh trống không chữ -> 0 blur!
        ]
        segs = [
            {"id": 1, "start": 0.5, "end": 1.8, "text_zh": "这次我们接到社区的任务"},
            {"id": 2, "start": 1.8, "end": 2.6, "text_zh": "改善大爷的居住环境"},
            {"id": 3, "start": 2.7, "end": 3.8, "text_zh": "突然跳到中间的字幕"},
        ]
        aligned = align_ocr_with_whisper(dets, segs, frame_w=720, frame_h=1280)
        self.assertEqual(aligned["dynamic_y_jumps"], 1)
        self.assertEqual(aligned["rejected_scene_boxes"], 1)

        spans = build_chinese_blur_spans(
            aligned["aligned_detections"],
            frame_w=720,
            frame_h=1280,
            locked_y_band=aligned["locked_y_band"],
            sample_fps=1.0,
        )
        # Có ít nhất 1 span ở dải chuẩn y≈940 và 1 span riêng nhảy lên y≈590 (không bị gộp kéo 1 cục từ 590..990!)
        self.assertTrue(any(sp["y"] < 650 and sp["h"] < 120 and sp.get("dynamic_y") for sp in spans))
        self.assertTrue(any(sp["y"] > 880 and sp["h"] < 120 for sp in spans))
        # Tại ts=5.0s (cảnh trống): không có blur span nào đè qua giây 5.0!
        self.assertFalse(any(sp["start"] <= 5.0 <= sp["end"] for sp in spans))

        # 2. OCR-Gap Rescue: Whisper kéo dài câu 1 từ 0..14.26s dù chỉ có 10 chữ, bỏ sót thoại hiện trường ở giây 7..9!
        whisper_segs = [
            {"id": 1, "start": 0.0, "end": 14.26, "text_zh": "这次我们接到社区的任务"},
            {"id": 2, "start": 14.26, "end": 16.16, "text_zh": "改善大爷的居住环境"},
        ]
        ocr_dets = [
            {"ts": 1.0, "boxes": [{"x1": 140, "y1": 940, "x2": 580, "y2": 990, "text": "这次我们接到社区的任务"}]},
            {"ts": 7.0, "boxes": [{"x1": 140, "y1": 940, "x2": 580, "y2": 990, "text": "你徒手怎么弄的通嘛你抓"}]},
            {"ts": 7.7, "boxes": [{"x1": 140, "y1": 940, "x2": 580, "y2": 990, "text": "你徒手怎么弄的通嘛你抓"}]},
            {"ts": 8.4, "boxes": [{"x1": 140, "y1": 940, "x2": 580, "y2": 990, "text": "你徒手怎么弄的通嘛你抓"}]},
            {"ts": 15.0, "boxes": [{"x1": 140, "y1": 940, "x2": 580, "y2": 990, "text": "改善大爷的居住环境"}]},
        ]
        merged_segs, rescued_n = rescue_whisper_gaps_with_ocr(
            whisper_segs, ocr_dets, video_duration=17.0, sample_fps=1.5
        )
        self.assertEqual(rescued_n, 1)
        self.assertEqual(len(merged_segs), 3)
        self.assertLess(merged_segs[0]["end"], 7.0)  # Câu 1 đã được cắt gọn đuôi thừa!
        self.assertTrue(merged_segs[1].get("ocr_rescued"))
        self.assertIn("你徒手", merged_segs[1]["text_zh"])

    def test_single_pass_alphamerge_blur_handles_50_spans_fast_and_yellow_defaults(self) -> None:
        import subprocess
        import time
        from douyin.src.studio_editor import (
            STUDIO_VOICE_PERSONAS,
            _apply_selective_blur_spans,
            build_default_edit_spec,
        )

        # 1. Kiểm tra default giọng & màu mới: chi_google_speed (pitch 1.30, speed 1.35) + nền vàng #F9DD4A chữ đen #000000
        self.assertEqual(STUDIO_VOICE_PERSONAS["chi_google_speed"]["pitch_mult"], 1.30)
        self.assertEqual(STUDIO_VOICE_PERSONAS["chi_google_speed"]["default_speed"], 1.35)

        td = Path(self._tmp.name) / "fast_blur_50"
        td.mkdir(parents=True, exist_ok=True)
        src_mp4 = td / "source.mp4"
        out_mp4 = td / "blurred.mp4"
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", "testsrc2=s=360x640:d=5.0:r=30",
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                str(src_mp4),
            ],
            check=True,
            capture_output=True,
            timeout=30,
        )
        spec = build_default_edit_spec(bundle_dir=td, video_path=src_mp4, target_label="DY-YEL1")
        self.assertEqual(spec["voice"]["mode"], "chi_google_speed")
        self.assertEqual(spec["voice"]["speed"], 1.35)
        self.assertEqual(spec["voice"]["pitch"], 1.30)
        self.assertEqual(spec["ocr_mask"]["global_optimize"]["bg_color"], "#F9DD4A")
        self.assertEqual(spec["ocr_mask"]["global_optimize"]["text_color"], "#000000")
        self.assertEqual(spec["subtitles"]["bg_color"], "#F9DD4A")
        self.assertEqual(spec["subtitles"]["text_color"], "#000000")

        # 2. 50 blur spans nhảy Y liên tục chạy qua 1-pass alphamerge PHẢI xong trong vài giây (không timeout 600s!)
        many_spans = [
            {
                "start": round(i * 0.09, 3),
                "end": round(i * 0.09 + 0.07, 3),
                "x": 40,
                "y": 420 if i % 2 == 0 else 280,
                "w": 280,
                "h": 44,
            }
            for i in range(50)
        ]
        t0 = time.time()
        _apply_selective_blur_spans(src_mp4, many_spans, out_mp4, out_w=360, out_h=640, blur_strength=14)
        elapsed = time.time() - t0
        self.assertTrue(out_mp4.exists())
        self.assertLess(elapsed, 15.0)


if __name__ == "__main__":
    unittest.main()
