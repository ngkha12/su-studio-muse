import io
import unittest
from unittest.mock import Mock

import httpx
from PIL import Image
from playwright.async_api import async_playwright
from pydantic import ValidationError

from backend.chess_avatars import player_avatars
from backend.chess_review import annotate
from backend.config import BASE_DIR
from backend.shorts import ChessReplay, load_game, timeline_for


def image(color):
    buf = io.BytesIO()
    Image.new("RGB", (90, 120), color).save(buf, "PNG")
    return httpx.Response(200, content=buf.getvalue())


class ChessAvatars(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.urls = []

        def handle(req):
            self.urls.append(str(req.url))
            if req.url.host == "api.chess.com":
                return httpx.Response(200, json={"avatar": "https://images.chesscomfiles.com/photo.png"})
            if req.url.host == "lichess.org":
                return httpx.Response(200, json={"flair": "nature.sun"})
            if req.url.host == "en.wikipedia.org":
                return httpx.Response(200, json={"query": {"pages": [{
                    "extract": "A chess master", "pageimage": "Test.jpg",
                    "thumbnail": {"source": "https://thumb.wikimedia.org/photo.jpg"}}]}})
            return image("red" if req.url.host == "images.chesscomfiles.com" else "blue")

        self.transport = httpx.MockTransport(handle)

    async def test_fallback_and_sources(self):
        names = {"w": "White Player", "b": "darkside"}
        story = ChessReplay(title="Test", moves=["e4"])
        _, credits = await player_avatars(story, names, "https://lichess.org/123", self.transport)
        self.assertEqual(credits["w"]["source"], "wikimedia")
        self.assertEqual(credits["b"]["source"], "lichess_flair")
        self.assertNotIn("api.chess.com", " ".join(self.urls))
        self.urls.clear()
        story.show_avatars = False
        self.assertEqual(await player_avatars(story, names, transport=self.transport), ({}, {}))
        self.assertFalse(self.urls)

    async def test_untrusted_image_and_network_failure(self):
        def handle(req):
            self.assertEqual(req.url.host, "api.chess.com")
            if req.url.path.endswith("white1"):
                return httpx.Response(200, json={"avatar": "http://127.0.0.1/bad"})
            raise httpx.ReadTimeout("offline")
        story = ChessReplay(title="Test", moves=["e4"])
        result = await player_avatars(story, {"w": "white1", "b": "black1"}, "chess.com",
                                      httpx.MockTransport(handle))
        self.assertEqual(result, ({}, {}))
        with self.assertRaises(ValidationError):
            ChessReplay(title="Test", moves=["e4"], white_avatar="http://127.0.0.1")

    async def test_flipped_board_and_empty_grades(self):
        story = ChessReplay(title="Test", moves=["e4", "e5", "Nf3", "Nc6"], analysis_enabled=False,
                            orientation="black", move_labels={"1": "none", "2": "", "3": None},
                            white_avatar="chess.com:one", black_avatar="lichess:two")
        images, _ = await player_avatars(story, {"w": "A", "b": "B"}, transport=self.transport)
        async with async_playwright() as pw:
            browser = await pw.chromium.launch()
            page = await browser.new_page()
            await page.goto((BASE_DIR / "backend/shorts.html").as_uri())
            timeline = timeline_for(story, await load_game(page, story))
            await annotate(story, timeline, Mock())
            self.assertEqual([m["label"] for m in timeline], [None, None, None, "book"])
            self.assertEqual(timeline[0]["auto_label"], "book")
            await page.evaluate("args => setup(...args)", [
                {**story.model_dump(), "avatar_uris": images}, timeline, 30])
            colors = await page.evaluate("""f => {
              drawFrame(f);
              return [374, 1446].map(y=>Array.from(g.getImageData(105,y,1,1).data).slice(0,3));
            }""", timeline[0]["land"])
            self.assertEqual(colors, [[255, 0, 0], [0, 0, 255]])
            await browser.close()
