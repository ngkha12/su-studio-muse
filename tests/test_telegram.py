import html
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import cli_pipeline, main, telegram_notifier as tg


class TelegramTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.video = self.folder / "su_studio_output.mp4"
        self.video.write_bytes(b"stub")
        self.enterContext(patch.object(tg, "_resolve_creds", return_value=("test", "123")))
        client = self.enterContext(patch.object(tg.httpx, "Client"))
        self.post = client.return_value.__enter__.return_value.post
        self.post.return_value.json.return_value = {"ok": True}

    def test_ci_only_one_upload(self):
        manifest = {"source": "reddit", "op_username": "A&B", "caption": "<tag> " + "🙂" * 1300,
                    "duration": 12.3, "kept_comments": [{"text": "hidden"}] * 100,
                    "source_url": "https://example.org/post?a=1&b=2"}
        (self.folder / "manifest.json").write_text(json.dumps(manifest))
        args = cli_pipeline.build_parser().parse_args(["--out-dir", str(self.folder),
                                                       "--release-url", "https://example.org/video"])
        cli_pipeline._run_send_telegram_from_manifest(args)
        self.post.assert_called_once()
        self.assertTrue(self.post.call_args.args[0].endswith("/sendVideo"))
        cap = self.post.call_args.kwargs["data"]["caption"]
        for part in ("&lt;tag&gt;", "@A&amp;B", "Tải MP4", "Nguồn", "a=1&amp;b=2"):
            self.assertIn(part, cap)
        self.assertNotIn("hidden", cap)
        plain = html.unescape(re.sub("<[^>]*>", "", cap))
        self.assertLessEqual(len(plain.encode("utf-16-le")), 2048)

    def test_no_duplicate_title_or_unsafe_links(self):
        cap = tg.video_caption({"source": "chess_replay", "title": "Chess", "caption": "Chess\nCredit",
                                "source_url": "javascript:alert(1)"})
        self.assertEqual(cap.count("Chess"), 1)
        self.assertIn("Credit", cap)
        self.assertNotIn("href", cap)

    def test_oversize_only_one_link(self):
        with self.video.open("wb") as file:
            file.truncate(52 * 1024 * 1024)
        with patch.object(tg, "_compress_video_for_telegram", return_value=False):
            tg.send_telegram_video_report(self.video, tg.video_caption({}, "https://example.org/video"))
        self.post.assert_called_once()
        self.assertTrue(self.post.call_args.args[0].endswith("/sendMessage"))
        self.assertIn("Tải MP4", self.post.call_args.kwargs["json"]["text"])

    def test_fastapi_caption_and_failure(self):
        url = "/api/outputs/send-telegram"
        payload = {"filename": self.video.name, "caption": "A&B <B>"}
        with patch.object(main, "OUTPUTS_DIR", self.folder):
            api = TestClient(main.app)
            response = api.post(url, json=payload)
            self.assertEqual(response.status_code, 200)
            self.post.assert_called_once()
            self.assertIn("A&amp;B &lt;B&gt;", self.post.call_args.kwargs["data"]["caption"])
            self.post.side_effect = RuntimeError("private details")
            failure = api.post(url, json=payload)
            self.assertEqual(failure.status_code, 502)
            self.assertNotIn("private", failure.text)
            self.assertEqual(self.post.call_count, 2)
