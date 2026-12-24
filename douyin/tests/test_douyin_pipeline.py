"""Kiểm thử tự động cho toàn bộ pipeline Douyin (không cần kết nối mạng thật)."""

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
from douyin.src.config import DouyinSettings
from douyin.src.douyin_client import normalize_aweme_item
from douyin.src.predub import format_srt_timestamp, write_srt
from douyin.src.supabase_store import SQLiteDouyinStore, make_short_code
from douyin.src.telegram_approval import format_quick_review_message, parse_approval_text


class DouyinPipelineTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.settings = DouyinSettings(
            workspace_dir=self.tmp_dir / "workspace",
            state_dir=self.tmp_dir / "state",
            sqlite_path=self.tmp_dir / "state" / "test.sqlite3",
            store_backend="sqlite",
        )
        self.settings.ensure_dirs()
        self.store = SQLiteDouyinStore(self.settings.sqlite_path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_normalize_aweme_item_extracts_clean_url_and_hashtags(self) -> None:
        raw = {
            "aweme_id": "7451234567890123456",
            "desc": "Mẹo AI cực đỉnh #AI工具 #干货分享",
            "create_time": 1735000000,
            "author": {
                "sec_uid": "MS4wLjABAAAA_test",
                "nickname": "TechCN",
                "follower_count": 3200,
            },
            "statistics": {
                "digg_count": 4800,
                "comment_count": 210,
                "collect_count": 850,
                "share_count": 620,
                "play_count": 90000,
            },
            "video": {
                "duration": 38000,
                "play_addr": {"url_list": ["https://v26.douyinvod.com/playwm/abc.mp4"]},
                "cover": {"url_list": ["https://p3.douyinpic.com/cover.jpg"]},
            },
            "music": {"title": "Trending Beat"},
        }
        norm = normalize_aweme_item(raw, niche="ai_tech", source_kind="search", source_query="AI工具")
        self.assertIsNotNone(norm)
        assert norm is not None
        self.assertEqual(norm["aweme_id"], "7451234567890123456")
        self.assertEqual(norm["duration_seconds"], 38)
        self.assertIn("/play/", norm["download_url"])
        self.assertNotIn("playwm", norm["download_url"])
        self.assertEqual(norm["hashtags"], ["AI工具", "干货分享"])

    def test_algorithmic_scoring_rewards_velocity_and_low_fan_viral(self) -> None:
        now = datetime.now(timezone.utc)
        aweme_id = "7450000000000000099"
        video = {
            "aweme_id": aweme_id,
            "short_code": make_short_code(aweme_id),
            "niche": "knowledge",
            "source_kind": "search",
            "author_name": "SmallCreator",
            "author_followers": 2000,
            "title": "Bí mật thuật toán #干货分享",
            "hashtags": ["干货分享"],
            "duration_seconds": 45,
            "published_at": (now - timedelta(hours=6)).isoformat(),
            "share_url": f"https://www.douyin.com/video/{aweme_id}",
            "latest_digg_count": 6000,
            "latest_comment_count": 300,
            "latest_collect_count": 1200,
            "latest_share_count": 900,
        }
        self.store.upsert_video(video)

        weights = self.settings.scoring_cfg["weights"]
        e_old = compute_weighted_engagement(2000, 100, 400, 200, weights)
        e_now = compute_weighted_engagement(6000, 300, 1200, 900, weights)

        self.store.insert_snapshot(
            {
                "aweme_id": aweme_id,
                "captured_at": (now - timedelta(hours=1)).isoformat(),
                "digg_count": 2000,
                "comment_count": 100,
                "collect_count": 400,
                "share_count": 200,
                "author_followers": 2000,
                "weighted_engagement": e_old,
            }
        )
        self.store.insert_snapshot(
            {
                "aweme_id": aweme_id,
                "captured_at": now.isoformat(),
                "digg_count": 6000,
                "comment_count": 300,
                "collect_count": 1200,
                "share_count": 900,
                "author_followers": 2000,
                "weighted_engagement": e_now,
            }
        )

        snaps = self.store.get_snapshots_since(aweme_id, (now - timedelta(days=7)).isoformat())
        scored = score_video(video, snaps, self.settings.scoring_cfg, now=now)
        self.assertGreater(scored["velocity_1h"], 5000)
        self.assertEqual(scored["low_fan_ratio"], 3.0)
        self.assertGreater(scored["deep_engage_ratio"], 0.3)
        self.assertTrue(scored["eligible"])
        self.assertIn("🔥 Kênh nhỏ nổ view", scored["badges"])
        self.assertIn("💎 Tương tác sâu", scored["badges"])

        shortlisted = recompute_scores_and_shortlist(self.store, self.settings, shortlist_limit=5)
        self.assertEqual(len(shortlisted), 1)
        self.assertEqual(shortlisted[0]["status"], "shortlisted")

        report = generate_period_report(self.store, self.settings, window="daily")
        self.assertEqual(report["total_tracked_videos"], 1)
        self.assertTrue(Path(report["markdown_path"]).exists())
        self.assertTrue(Path(report["json_path"]).exists())

    def test_telegram_approval_parsing_and_formatting(self) -> None:
        self.assertEqual(parse_approval_text("/ok DY-AB12CD DY-EF34GH"), ("approve", ["DY-AB12CD", "DY-EF34GH"]))
        self.assertEqual(parse_approval_text("/duyet all"), ("approve", ["ALL"]))
        self.assertEqual(parse_approval_text("/skip DY-AB12CD"), ("reject", ["DY-AB12CD"]))
        self.assertEqual(parse_approval_text("tin nhắn thường"), (None, []))

        msg = format_quick_review_message(
            [
                {
                    "aweme_id": "7450000000000000099",
                    "short_code": "DY-99ABCD",
                    "title": "Test video <viral>",
                    "author_name": "CreatorA",
                    "author_followers": 1500,
                    "latest_digg_count": 4000,
                    "latest_share_count": 700,
                    "low_fan_ratio": 2.66,
                    "deep_engage_ratio": 0.25,
                    "velocity_1h": 950.0,
                    "viral_score": 512.0,
                    "duration_seconds": 35,
                    "share_url": "https://www.douyin.com/video/7450000000000000099",
                    "local_dir": "/tmp/inbox",
                }
            ],
            window="hourly",
        )
        self.assertIn("DY-99ABCD", msg)
        self.assertIn("🔥Low-Fan", msg)
        self.assertIn("/ok DY-99ABCD", msg)
        self.assertNotIn("<viral>", msg)  # Đã escape HTML an toàn

    def test_srt_writer_and_timestamps(self) -> None:
        self.assertEqual(format_srt_timestamp(0.0), "00:00:00,000")
        self.assertEqual(format_srt_timestamp(65.432), "00:01:05,432")
        srt_path = self.tmp_dir / "sample.srt"
        write_srt(
            [
                {"start": 0.0, "end": 2.4, "text_vi": "Đừng bỏ qua mẹo này!"},
                {"start": 2.5, "end": 5.1, "text_vi": "Chỉ tốn 3 giây để làm sạch âm thanh."},
            ],
            srt_path,
            text_key="text_vi",
        )
        content = srt_path.read_text(encoding="utf-8")
        self.assertIn("00:00:00,000 --> 00:00:02,400", content)
        self.assertIn("Đừng bỏ qua mẹo này!", content)

    def test_cli_help_and_report_smoke(self) -> None:
        env = dict(**__import__("os").environ)
        env["DOUYIN_STORE"] = "sqlite"
        env["DOUYIN_SQLITE_PATH"] = str(self.settings.sqlite_path)
        proc = subprocess.run(
            [sys.executable, "-m", "douyin.src.cli", "report", "--window", "hourly"],
            capture_output=True,
            text=True,
            env=env,
            timeout=20,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["store"], "sqlite")
        self.assertEqual(data["window"], "hourly")

    def test_native_sync_cookie_patches_v4_configs(self) -> None:
        from douyin.scripts.sync_cookie import patch_api_config, sync_cookie_to_v4
        import yaml

        api_dir = self.tmp_dir / "douyin_api_v4"
        (api_dir / "crawlers" / "douyin" / "web").mkdir(parents=True)
        (api_dir / "config.yaml").write_text(
            "Web:\n  PyWebIO_Enable: true\nAPI:\n  Host_IP: 0.0.0.0\n  Host_Port: 80\n",
            encoding="utf-8",
        )
        (api_dir / "crawlers" / "douyin" / "web" / "config.yaml").write_text(
            "TokenManager:\n  douyin:\n    headers:\n      Cookie: old_cookie=1\n",
            encoding="utf-8",
        )
        self.assertTrue(patch_api_config(api_dir, host="127.0.0.1", port=8080))
        self.assertTrue(sync_cookie_to_v4(api_dir, "sessionid=abc123; ttwid=xyz"))

        cfg = yaml.safe_load((api_dir / "config.yaml").read_text(encoding="utf-8"))
        self.assertEqual(cfg["API"]["Host_IP"], "127.0.0.1")
        self.assertEqual(cfg["API"]["Host_Port"], 8080)
        self.assertFalse(cfg["Web"]["PyWebIO_Enable"])

        crawler_cfg = yaml.safe_load(
            (api_dir / "crawlers" / "douyin" / "web" / "config.yaml").read_text(encoding="utf-8")
        )
        self.assertEqual(
            crawler_cfg["TokenManager"]["douyin"]["headers"]["Cookie"],
            "sessionid=abc123; ttwid=xyz",
        )


if __name__ == "__main__":
    unittest.main()
