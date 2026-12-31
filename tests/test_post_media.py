import asyncio
import json
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import httpx
from PIL import Image
from playwright.async_api import async_playwright

from backend import cli_pipeline as cli, post_media, reddit, scraper
from backend.attachment_style import PAD, frame_image, video_frame_files
from backend.config import FFMPEG_BIN, JOBS_DIR
from backend.models import MediaSpec, RenderConfig
from backend.renderer import _pick_bgm_track


class HarvestTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        pw = await self.enterAsyncContext(async_playwright())
        browser = await pw.chromium.launch()
        self.addAsyncCleanup(browser.close)
        self.page = await browser.new_page()
        await self.page.route("**/*", lambda route: route.abort())

    async def test_post_and_comment_have_independent_media(self):
        await self.page.set_content("""
          <shreddit-post author="writer" permalink="/post/" content-href="https://v.redd.it/a">
            <h1>Headline</h1><div slot="text-body">Body</div>
            <shreddit-player packaged-media-json='{"dash":{"url":"https://v.redd.it/a/DASHPlaylist.mpd"}}'></shreddit-player>
            <shreddit-comment author="reader" permalink="/comment/">
              <p slot="comment">Answer</p><video preload="none" src="https://v.redd.it/b/DASH_720.mp4"></video>
            </shreddit-comment>
          </shreddit-post>""")
        post, comment = await self.page.locator("shreddit-post, shreddit-comment").evaluate_all(reddit._READ)
        self.assertEqual(post["videos"], ["https://v.redd.it/a"])
        self.assertEqual(comment["videos"], ["https://v.redd.it/b/DASH_720.mp4"])
        self.assertEqual((post["headline"], post["body"]), ("Headline", "Body"))
        el = self.page.locator("shreddit-post")
        await el.evaluate(reddit._TRANSLATE, {"mode": "replace", "text": post["headline"] + "\nBản dịch"})
        self.assertEqual(await el.locator("h1").inner_text(), "Headline")
        self.assertEqual(await el.locator("div").inner_text(), "Bản dịch")
        await el.evaluate("el => el.restoreCapture()")
        self.assertEqual(await el.locator("div").inner_text(), "Body")

    async def test_reddit_avatar_is_inside_capture_and_padding_is_restored(self):
        await self.page.set_content("""
          <shreddit-comment style="display:block;width:460px;padding:2px 0px 0px">
            <div style="position:relative;left:-4px;width:32px;height:32px"></div>
            <p slot="comment">Text</p>
          </shreddit-comment>""")
        node = self.page.locator("shreddit-comment")
        original_style = await node.get_attribute("style")
        for mode in ("original", "replace"):
            await node.evaluate(reddit._TRANSLATE, {"mode": mode, "text": "Bản dịch"})
            avatar = await node.locator("div").bounding_box()
            box = await node.bounding_box()
            self.assertEqual(avatar["x"] - box["x"], 12)
            self.assertEqual(avatar["y"] - box["y"], 12)
            await node.evaluate("el => el.restoreCapture()")
            self.assertEqual(await node.get_attribute("style"), original_style)

    async def test_tall_player_collapses_only_for_capture(self):
        await self.page.set_content("""
          <shreddit-post style="display:block;width:400px">
            <h1>Headline</h1><div slot="text-body">Body</div>
            <div slot="post-media-container" style="height:900px"><shreddit-player></shreddit-player></div>
          </shreddit-post>""")
        el = self.page.locator("shreddit-post")
        await el.evaluate(reddit._TRANSLATE, {"mode": "original", "maxRatio": 1.5})
        self.assertTrue(await el.locator("h1").is_visible())
        self.assertTrue(await el.locator('[slot="text-body"]').is_visible())
        self.assertLess((await el.bounding_box())["height"], 600)
        await el.evaluate("el => el.restoreCapture()")
        self.assertGreater((await el.bounding_box())["height"], 900)

    async def test_threads_direct_and_blob_per_shortcode(self):
        await self.page.set_content("""
          <script type="application/json">[
            {"code":"Else","video_versions":[{"url":"https://v.fbcdn.net/other.mp4"}]},
            {"code":"B","video_versions":[{"url":"https://v.fbcdn.net/b.mp4"}]}]</script>
          <div data-pressable-container="true" style="width:450px;height:180px">
            <a href="/@writer">writer</a><a href="/@writer/post/A"><time>2h</time></a>
            <video preload="none" src="https://v.cdninstagram.com/a.mp4"></video>
          </div>
          <div data-pressable-container="true" style="width:450px;height:180px">
            <a href="/@reader">reader</a><a href="/@reader/post/B"><time>1h</time></a>
            <video preload="none" src="blob:example"></video>
          </div>""")
        post, reply = await self.page.evaluate(scraper._HARVEST_VISIBLE_JS)
        self.assertEqual(post["videoUrls"], ["https://v.cdninstagram.com/a.mp4"])
        self.assertEqual(reply["videoUrls"], ["https://v.fbcdn.net/b.mp4"])


class MediaTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        JOBS_DIR.mkdir(exist_ok=True, parents=True)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=JOBS_DIR)))
        self.source = self.root / "test.mp4"

    def make_video(self, mock_source=True):
        subprocess.run([FFMPEG_BIN, "-loglevel", "error", "-f", "lavfi", "-i",
                        "color=red:s=160x96:d=2:r=30", "-f", "lavfi", "-i",
                        "sine=frequency=480:duration=2", "-vf", "drawbox=color=blue:t=fill:enable='gte(t,1)'",
                        "-c:v", "libx264", "-c:a", "aac", str(self.source)], check=True)
        if mock_source:
            self.enterContext(patch.object(post_media, "source_file", return_value=self.source))

    def test_social_score_is_two_minutes_and_scoped(self):
        expected = {
            "wrong_time_remix": 120.0,
            "da_lo_yeu_em_nhieu_1": 72.0,
            "da_lo_yeu_em_nhieu_2": 66.0,
            "de_danh_khi_thuc_giac": 120.0,
            "xuong_rong": 69.64,
        }
        available = cli._list_available_bgm_names()
        for key, seconds in expected.items():
            self.assertIn(key, available)
            cfg = RenderConfig(bgm_file=key)
            song = _pick_bgm_track(cfg)
            self.assertEqual(song.parent.name, "social")
            self.assertEqual(song.stem, key)
            self.assertNotEqual(_pick_bgm_track(cfg, include_social=False), song)
            audio = subprocess.check_output([FFMPEG_BIN, "-v", "error", "-i", str(song), "-ar", "8000",
                                             "-ac", "1", "-f", "s16le", "-"])
            self.assertAlmostEqual(len(audio) / (8000 * 2), seconds, delta=0.1)
        # Tên gọi có dấu cách và alias cũ phan_bao_remix vẫn giải mã đúng bài
        self.assertEqual(_pick_bgm_track(RenderConfig(bgm_file="wrong time remix")).stem, "wrong_time_remix")
        self.assertEqual(_pick_bgm_track(RenderConfig(bgm_file="phan_bao_remix")).stem, "wrong_time_remix")
        self.assertEqual(_pick_bgm_track(RenderConfig(bgm_file="da lo yeu em nhieu 1")).stem, "da_lo_yeu_em_nhieu_1")
        self.assertEqual(_pick_bgm_track(RenderConfig(bgm_file="da lo yeu em nhieu 2")).stem, "da_lo_yeu_em_nhieu_2")
        self.assertEqual(_pick_bgm_track(RenderConfig(bgm_file="de danh khi thuc giac")).stem, "de_danh_khi_thuc_giac")
        self.assertEqual(_pick_bgm_track(RenderConfig(bgm_file="xuong rong")).stem, "xuong_rong")

    def test_attachment_layers_keep_corners_clear_and_center_sharp(self):
        src = Image.new("RGBA", (320, 180), "#0274b1")
        out = frame_image(src)
        mask_file, frame_file = video_frame_files(self.root, *src.size)
        with Image.open(mask_file) as mask, Image.open(frame_file) as frame:
            self.assertEqual(mask.getpixel((0, 0)), 0)
            self.assertEqual(mask.getpixel((160, 90)), 255)
            self.assertEqual(frame.size, out.size)
            self.assertEqual(frame.getpixel((160 + PAD, 90 + PAD))[3], 0)
            self.assertGreater(frame.getpixel((160 + PAD, 180 + PAD + 3))[3], 0)
            self.assertGreater(frame.getpixel((160 + PAD, PAD))[0], 200)
        self.assertEqual(out.getpixel((PAD + 160, PAD + 90)), src.getpixel((160, 90)))

    def test_dash_tracks(self):
        xml = b"""<MPD xmlns="urn:mpeg:dash:schema:mpd:2011"><Period>
          <AdaptationSet contentType="video">
          <Representation bandwidth="20"><BaseURL>hi.mp4</BaseURL></Representation>
          <Representation bandwidth="10"><BaseURL>lo.mp4</BaseURL></Representation></AdaptationSet>
          <AdaptationSet><Representation mimeType="audio/mp4"><BaseURL>a.mp4</BaseURL></Representation>
          </AdaptationSet></Period></MPD>"""
        base = "https://v.redd.it/abc/"
        self.assertEqual(post_media._tracks(xml, base), [base+"hi.mp4", base+"a.mp4"])
        with self.assertRaises(ValueError):
            post_media._tracks(xml.replace(b"a.mp4", b"https://untrusted.example/a.mp4"), base)

    def test_invalid_intervals(self):
        for params in ({"start_time": 1}, {"play_mode": "clip", "end_time": 2},
                       {"play_mode": "clip", "start_time": 2, "end_time": 1},
                       {"playback_speed": 0}, {"duration": 3}, {"segments": []}):
            with self.subTest(params=params), self.assertRaises(ValueError):
                MediaSpec(type="video", **params)

    async def test_media_order_skip_and_bounds(self):
        video = MediaSpec(type="video")
        image = MediaSpec(type="image")
        snap = {"scraped_image_urls": ["photo"], "scraped_video_urls": ["movie"]}
        with patch.object(cli, "video_attachment", return_value="v"), \
             patch.object(cli, "download_and_polish_image_url", return_value=(40, 40)):
            result = await cli._ordered_media([video, MediaSpec(type="video", play_mode="skip"), image],
                                               snap, self.root, 0)
            self.assertEqual(result[0], "v")
            self.assertEqual(result[1].image_id, "media_0_2")
            with self.assertRaisesRegex(ValueError, "một khoảng"):
                await cli._ordered_media([video, video], snap, self.root, 0)
            with self.assertRaisesRegex(ValueError, "index 0"):
                await cli._ordered_media([video], {}, self.root, 0)

    async def test_real_cut_retimes_video_and_audio(self):
        self.make_video()
        async def attach(**opts):
            return await post_media.video_attachment(MediaSpec(type="video", fit="original", **opts),
                                                     "movie", self.root, "clip", None, None)
        att = await attach(play_mode="clip", start_time=1, end_time=2, playback_speed=2)
        video, audio, duration = post_media.prepare_clip(att, self.root)
        self.assertAlmostEqual(duration, .5, delta=1/30)
        with wave.open(str(audio)) as wav:
            self.assertAlmostEqual(wav.getnframes() / wav.getframerate(), .5, delta=.05)
        rgb = subprocess.check_output([FFMPEG_BIN, "-loglevel", "error", "-i", str(video), "-frames:v", "1",
                                       "-vf", "scale=1:1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
        self.assertGreater(rgb[2], 220)
        muted = await attach(original_volume=0)
        _, audio, duration = post_media.prepare_clip(muted, self.root)
        self.assertIsNone(audio)
        self.assertAlmostEqual(duration, 2, delta=1/30)
        with self.assertRaisesRegex(ValueError, "khoảng cắt"):
            await attach(play_mode="clip", start_time=1, end_time=3)

    async def test_scrape_previews_no_signed_url(self):
        self.make_video()
        raw = scraper.ScrapedCardRaw("test", "main_post", "writer", "writer", "text", "",
                                    video_urls=["https://v.redd.it/abc?secret=hidden"])
        with patch.dict("os.environ", {"GITHUB_RUN_ID": ""}):
            await post_media.inspect_videos([raw], self.root/"jobs", self.root)
        self.assertNotIn("hidden", json.dumps(raw.videos))
        entry, = raw.videos
        self.assertTrue(entry["has_audio"])
        self.assertEqual(entry["duration"], 2)
        with Image.open(self.root / Path(entry["contact_sheet"]).name) as sheet:
            self.assertEqual(sheet.size, (936, 432))

    async def test_reddit_muxes_separate_audio(self):
        self.make_video(mock_source=False)
        video, audio = self.root / "video.mp4", self.root / "audio.m4a"
        subprocess.run([FFMPEG_BIN, "-loglevel", "error", "-i", str(self.source), "-an", "-c", "copy",
                        str(video), "-vn", "-c", "copy", str(audio)], check=True)
        files = {"video.mp4": video.read_bytes(), "audio.m4a": audio.read_bytes(),
                 "DASHPlaylist.mpd": b"""<MPD><Period>
                    <AdaptationSet mimeType="video/mp4"><Representation><BaseURL>video.mp4</BaseURL>
                    </Representation></AdaptationSet>
                    <AdaptationSet mimeType="audio/mp4"><Representation><BaseURL>audio.m4a</BaseURL>
                    </Representation></AdaptationSet></Period></MPD>"""}

        def serve(request):
            return httpx.Response(200, content=files[request.url.path.split("/")[-1]])

        client = httpx.AsyncClient(transport=httpx.MockTransport(serve))
        with patch.object(post_media.httpx, "AsyncClient", return_value=client):
            muxed = await post_media.source_file("https://v.redd.it/test", self.root)
        self.assertTrue(post_media.probe(muxed)["has_audio"])
        self.assertFalse(list(self.root.glob("*.part")))

    async def test_local_tab_scrapes_both_platforms(self):
        from backend import main

        self.make_video()
        for source in ("threads", "reddit"):
            card = scraper.ScrapedCardRaw("post", "main_post", "user", "user", "title\nbody", "",
                                          headline="title", body="body", permalink="/post/ABC",
                                          video_urls=["https://v.redd.it/abc?secret=hidden"])
            fn = "scrape_reddit" if source == "reddit" else "scrape_threads_post"
            with (patch.object(cli, fn, return_value=("user", [card])),
                  patch.object(main, "JOBS_DIR", self.root), patch.object(cli, "JOBS_DIR", self.root),
                  patch.object(cli, "ensure_starter_assets"), patch.dict("os.environ", {"GITHUB_RUN_ID": ""})):
                cfg = json.loads(main.api_muse_examples()[source+"_scrape"])
                job = await main.api_muse_render(cfg)
                job_id = job["job_id"]
                self.addCleanup(main.RENDER_TASKS.pop, job_id)
                async with asyncio.timeout(10):
                    while job["status"] == "running":
                        await asyncio.sleep(.03)
                        job = await main.api_render_status(job_id)
                self.assertEqual(job["status"], "done", job.get("message"))
                self.assertNotIn("hidden", json.dumps(job))
                self.assertTrue(job["videos"][0]["contact_sheet"].startswith("/media/storage/jobs/"))
                op = json.loads((self.root / job_id / "manifest.json").read_text())["op_post"]
                self.assertEqual(op.get("headline"), "title" if source == "reddit" else None)
                self.assertEqual(op.get("body"), "body" if source == "reddit" else None)
