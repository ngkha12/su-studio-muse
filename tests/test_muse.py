import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from fastapi import HTTPException
from PIL import Image
from pydantic import ValidationError

from backend import cli_pipeline as cli, reddit
from backend.config import BASE_DIR
from backend.main import serve_media
from backend.data_story import BGM_GROUPS, RACE_STYLE_PRESETS, SCORE_DIR, SCORES, DataStory, _resolve_icon_kind


def example(name):
    return json.loads((BASE_DIR / "examples" / f"{name}.json").read_text(encoding="utf-8"))


class RaceTest(unittest.TestCase):
    def test_percent_and_absolute(self):
        pct = DataStory(**example("browser_story"))
        self.assertEqual((pct.unit, pct.top_n), ("%", 5))
        self.assertEqual((pct.theme.radius, pct.show_rank, pct.compact, pct.transition_fraction), (0, False, False, 1.0))
        self.assertEqual(pct.resolved_theme()["background"], "#FFFFFF")
        absolute = DataStory(**example("race_absolute"))
        self.assertEqual((absolute.top_n, len(absolute.series), absolute.duration), (20, 24, 12))
        self.assertEqual((absolute.decimals, absolute.resolved_theme()["background"], absolute.theme.radius), (0, "#FFFFFF", 0))
        self.assertEqual(absolute.style_preset, "playful")
        countries = DataStory(**example("race_countries"))
        self.assertEqual((countries.subtitle, countries.scope), ("Tổng số đầu đạn & kho dự trữ ước tính",) * 2)
        self.assertEqual((countries.style_preset, countries.time_step), ("classy", 1))
        self.assertEqual(countries.series[0].icon, "flag:ru")
        # Hỗ trợ bỏ subtitle, tắt nguồn, simple-icons, @iconify-json/logos và Google S2 favicon theo tên miền
        mixed = DataStory(**(example("race_countries") | {
            "subtitle": "",
            "scope": "",
            "source_label": "",
            "show_source": False,
            "time_step": 5,
            "series": [
                {"name": "YouTube", "icon": "si:youtube", "color": "#DC2626", "values": [100, 145]},
                {"name": "Python", "icon": "logo:python", "color": "#D6B46C", "values": [80, 120]},
                {"name": "OpenAI", "icon": "domain:openai.com", "color": "#181818", "values": [50, 190]},
                {"name": "Nga", "icon": "🇷🇺", "color": "#B91C1C", "values": [90, 130]},
            ],
            "periods": ["2015", "2025"],
            "notes": {},
        }))
        self.assertEqual((mixed.subtitle, mixed.show_source, mixed.show_music, mixed.time_step), ("", False, False, 5))
        self.assertEqual(_resolve_icon_kind("shopee.vn"), "domain:shopee.vn")
        self.assertEqual(set(RACE_STYLE_PRESETS), {"modern", "classy", "playful"})
        self.assertEqual(set(BGM_GROUPS), {"cinematic", "chess", "chess_pop", "chess_8bit", "chess_avant", "trivia"})
        for track in SCORES:
            self.assertTrue((BASE_DIR / "assets/bgm" / SCORE_DIR[track] / f"{track}.mp3").is_file())

    def test_reject_invalid_story(self):
        for override in [
            {"periods": ["2009", "2009"]},
            {"period_seconds": [3]},
            {"top_n": 25},
            {"scale_mode": "unknown"},
            {"notes": {"2028": "bad"}},
            {"note_min_seconds": -1},
            {"captions": [{"start": 0, "duration": 2, "end": 3, "text": "x"}]},
            {"captions": [{"start": 0, "end": 4, "text": "a"}, {"start": 3, "end": 6, "text": "b"}]},
            {"captions": [{"start": 25, "duration": 2, "text": "late"}]},
            {"captions": [{"text": "a"}, {"duration": 2, "text": "b"}]},
            {"captions": [{"start": 0, "duration": 2, "text": "a", "extra_field": 1}]},
            {"theme": {"background": "url()"}},
            {"data_mode": "absolute", "unit": "%"},
        ]:
            with self.subTest(override=override), self.assertRaises(ValidationError):
                DataStory(**(example("browser_story") | override))
        for v in [-1, 101, float("nan")]:
            data = example("browser_story")
            data["series"][0]["values"][0] = v
            with self.assertRaises(ValidationError):
                DataStory(**data)

    def test_independent_caption_and_note_min_seconds(self):
        base = {
            "title": "Tăng trưởng GDP",
            "source_label": "WB",
            "data_mode": "absolute",
            "unit": "tỷ USD",
            "periods": ["2000", "2001", "2002", "2003", "2004", "2005"],
            "time_step": 1,
            "duration": 11.0,
            "hold_end": 1.0,
            "series": [
                {"name": "Mỹ", "color": "#2563eb", "values": [10, 11, 12, 13, 14, 15]},
                {"name": "Nhật", "color": "#dc2626", "values": [5, 5.2, 5.5, 5.8, 6.0, 6.2]},
            ],
        }
        # Cơ chế 1: notes + note_min_seconds giữ tối thiểu 3.0s dù mỗi năm chỉ dài 2.0s
        s_min = DataStory(**(base | {
            "note_min_seconds": 3.0,
            "notes": {"2000": "Câu 1", "2001": "Câu 2", "2002": "", "2005": "Câu cuối"},
        }))
        sched = s_min.resolve_captions()
        self.assertEqual(sched[0], {"start": 0.0, "end": 3.0, "text": "Câu 1"})
        self.assertEqual(sched[1], {"start": 3.0, "end": 6.0, "text": "Câu 2"})
        # Sau khi xoá "" lúc 6.0s, Câu cuối hiện đúng trigger mốc 2005 (9.0s)
        self.assertEqual(sched[2], {"start": 9.0, "end": 11.0, "text": "Câu cuối"})

        # Đặt note_min_seconds=0 thì đổi ngay theo mốc gốc (trigger 2001 = 1.0s)
        s_zero = DataStory(**(base | {
            "note_min_seconds": 0.0,
            "notes": {"2000": "Câu 1", "2001": "Câu 2"},
        }))
        self.assertEqual(s_zero.resolve_captions()[0]["end"], 1.0)

        # Cơ chế 2: captions nối tiếp không cần start + có khoảng trống "" (ưu tiên hơn notes)
        s_cap = DataStory(**(base | {
            "notes": {"2000": "Bị ghi đè"},
            "captions": [
                {"duration": 3.5, "text": "Đoạn 1"},
                {"duration": 1.5, "text": ""},
                {"duration": 4.0, "text": "Đoạn 2"},
            ],
        }))
        self.assertEqual(
            s_cap.resolve_captions(),
            [
                {"start": 0.0, "end": 3.5, "text": "Đoạn 1"},
                {"start": 5.0, "end": 9.0, "text": "Đoạn 2"},
            ],
        )

        # Cơ chế 2b: captions chỉ truyền start (tự kéo tới start tiếp theo / hết video)
        s_starts = DataStory(**(base | {
            "captions": [
                {"start": 0.0, "text": "Mở đầu"},
                {"start": 4.5, "text": "Kết thúc"},
            ],
        }))
        self.assertEqual(
            s_starts.resolve_captions(),
            [
                {"start": 0.0, "end": 4.5, "text": "Mở đầu"},
                {"start": 4.5, "end": 11.0, "text": "Kết thúc"},
            ],
        )

    def test_payload_compatibility(self):
        args = cli.build_parser().parse_args([])
        for payload, mode in [
            ({"threads_url": "https://www.threads.net/"}, "auto_produce"),
            ({"cards": [{}]}, "storyboard"),
            (example("reddit_login"), "login"),
            (example("browser_story"), "data_story"),
            (example("data_fetch_ssi"), "data_fetch"),
            (example("data_fetch_fred"), "data_fetch"),
            ({"mode": "macro_fetch", "provider": "imf"}, "data_fetch"),
            (example("reddit_scrape"), "scrape"),
        ]:
            cfg = cli._unwrap_payload_dict({"client_payload": {"payload": payload}})
            self.assertEqual(cli._resolve_execution_mode(args, cfg), mode)


class RedditTest(unittest.TestCase):
    def test_reddit_http_errors(self):
        reddit._check_reddit_response(Mock(status=200))
        for status in (403, 404, 429):
            with self.assertRaisesRegex(ValueError, f"HTTP {status}"):
                reddit._check_reddit_response(Mock(status=status))

    def test_ci_browser_uses_virtual_display_for_session(self):
        pw = AsyncMock()
        with patch.dict("os.environ", {"CI": "true", "DISPLAY": ":99"}):
            asyncio.run(reddit._browser(pw, True))
            pw.chromium.launch.assert_awaited_once_with(channel="chrome", headless=False)
            pw.chromium.launch.reset_mock()
            asyncio.run(reddit._browser(pw, False))
            pw.chromium.launch.assert_awaited_once_with()

    def test_source_and_translation_are_distinct(self):
        cfg = example("reddit_live")
        c = reddit.prepare_reddit_cards(cfg, cfg["cards"])[1]
        self.assertEqual(c["display_text"], c["translation"])
        self.assertNotEqual(c["tts_text"], c["translation"])
        self.assertEqual(c["subtitle_text"], c["translation"])
        with self.assertRaises(ValueError):
            reddit.prepare_reddit_cards(cfg, [{"text": "English"}])
        c = reddit.prepare_reddit_cards(cfg, [{"text_mode": "original", "translation": "x"}])[0]
        self.assertEqual(c["text_mode"], "original")

    def test_translation_bounded_to_body(self):
        img = Image.new("RGB", (724, 400), "white")
        original = img.tobytes()
        reddit._paint_translation(
            img, {"text_box": [20, 100, 700, 310], "display_text": "Thử chữ tiếng Việt"}, True
        )
        self.assertNotEqual(img.tobytes(), original)
        self.assertEqual(img.crop((0, 0, 724, 100)).getcolors(), [(72400, (255, 255, 255))])
        self.assertEqual(img.crop((0, 310, 724, 400)).getcolors(), [(65160, (255, 255, 255))])
        with self.assertRaises(ValueError):
            reddit._box([0, 0, 900, 600], img.size)

    def test_identity_and_url(self):
        with self.assertRaises(ValueError):
            reddit.post_url("https://reddit.com.example.org/r/Q/comments/123/")
        pool = [
            {"author": "a", "text": "abc", "op": False, "permalink": "/a/"},
            {"author": "a", "text": "abc", "op": False, "permalink": "/b/"},
        ]
        spec = {"role": "comment", "username": "a", "permalink": "", "match_text": "abc"}
        self.assertIsNone(reddit._find(pool, spec))
        self.assertEqual(reddit._find(pool, spec | {"permalink": "/b"})["permalink"], "/b/")

    def test_no_partial_or_third_party_login(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "state.json"
            with patch.object(reddit, "AUTH_DIR", Path(d)), patch.object(reddit, "REDDIT_STATE_FILE", dest):
                with self.assertRaises(ValueError):
                    reddit.save_reddit_session(
                        [{"domain": "foreign.example", "name": "reddit_session", "value": "stub"}]
                    )
                self.assertFalse(dest.exists())
                reddit.save_reddit_session(
                    [
                        {"domain": ".reddit.com", "name": "reddit_session", "value": "stub"},
                        {"domain": "foreign.example", "name": "other", "value": "stub"},
                    ]
                )
                self.assertEqual(len(json.loads(dest.read_text())["cookies"]), 1)
                self.assertEqual(dest.stat().st_mode & 0o077, 0)
        with self.assertRaises(HTTPException):
            asyncio.run(serve_media("storage/auth/reddit_state.json"))

    def test_threads_still_uses_native_capture(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(
                cli, "capture_threads_storyboard_screenshots", new_callable=AsyncMock, return_value={}
            ) as capture,
        ):
            with self.assertRaises(RuntimeError):
                asyncio.run(
                    cli._build_storyboard_cards_from_payload(
                        "https://www.threads.net/post/abc", [{"type": "op"}], Path(d)
                    )
                )
            capture.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
