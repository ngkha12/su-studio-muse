import shutil
import unittest
from pathlib import Path

from playwright.async_api import async_playwright
from pydantic import ValidationError

from backend.chess_review import UCI, Line, annotate, classify, opening_book
from backend.config import BASE_DIR
from backend.shorts import ChessReplay, load_game, timeline_for


def example(name):
    return ChessReplay.model_validate_json((BASE_DIR / f"examples/{name}.json").read_text())


class ReviewTest(unittest.TestCase):
    def test_options_and_overrides(self):
        for override in ({"stockfish_depth": 50}, {"move_labels": {"1": "invented"}}):
            with self.assertRaises(ValidationError):
                ChessReplay(title="Test", moves=["e4"], **override)
        with self.assertRaises(ValueError):
            timeline_for(ChessReplay(title="Test", moves=["e4"], move_labels={2: "best"}), [{}])

    def test_mover_perspective(self):
        move = dict(uci="b1c3", book_move=False, sacrifice=0, mate=False)
        best = Line("a2a4", 30, 13)
        second = Line("b1c3", 23, 13)
        self.assertEqual(classify(move, best, second, Line("e7e5", -25, 13)), "excellent")
        self.assertEqual(classify(move, best, second, Line("e7e5", 0, 13, 1)), "blunder")
        self.assertEqual(Line("e7e5", 0, 13, -1).score(-1), {"mate": 2})
        self.assertEqual(classify(move, second, best, Line("e7e5", -30, 13)), "best")

    def test_sacrifice_is_not_enough(self):
        move = dict(uci="h5f7", book_move=False, sacrifice=8, mate=False)
        best = Line("h5d1", 5, 13)
        second = Line("h5h3", 2, 13)
        self.assertEqual(classify(move, best, second, Line("e8f7", 630, 13)), "blunder")


class EngineTest(unittest.IsolatedAsyncioTestCase):
    async def review(self, story):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch()
            page = await browser.new_page()
            await page.goto((BASE_DIR / "backend/shorts.html").as_uri())
            timeline = timeline_for(story, await load_game(page, story))
            result = await annotate(story, timeline, lambda *_: None)
            await page.evaluate("args=>setup(...args)", [story.model_dump(), timeline, 30])
            for m in timeline:
                self.assertTrue(await page.evaluate("f=>drawFrame(f).length > 10000", m["land"]))
            await browser.close()
            return result, timeline

    async def test_uci_ignores_bound_lines(self):
        class FakeUCI(UCI):
            async def command(self, commands, until):
                return [
                    "info depth 14 seldepth 4 multipv 1 score mate 2 nodes 1000 pv e5e8 a8e8 e1e8",
                    "info depth 14 seldepth 16 multipv 2 score cp 14 nodes 1000 pv e5e4 b3b8",
                    "info depth 15 seldepth 18 multipv 2 score cp 410 lowerbound nodes 500000 pv e5e4",
                ]

        best, second = await FakeUCI(None).search("r5k1/5ppp/8/4Q3/8/1q6/5PPP/4R1K1 w - - 0 1", [], 14)
        self.assertEqual((best.uci, best.mate), ("e5e8", 2))
        self.assertEqual((second.uci, second.cp, second.depth), ("e5e4", 14, 14))

    async def test_book_without_engine(self):
        self.assertGreater(len(opening_book()), 7000)
        story = ChessReplay(title="Test", moves=["e4", "c5"], analysis_enabled=False,
                            move_labels={2: "excellent"}, orientation="black")
        result, timeline = await self.review(story)
        self.assertIsNone(result["engine"])
        self.assertEqual(timeline[0]["opening"], {"eco": "B00", "name": "King's Pawn Game"})
        self.assertEqual(timeline[0]["label"], "book")
        self.assertIn("Sicilian Defense", timeline[1]["opening"]["name"])
        self.assertEqual((timeline[1]["auto_label"], timeline[1]["label"]), ("book", "excellent"))

    @unittest.skipUnless(shutil.which("stockfish") or Path("/usr/games/stockfish").exists(), "Stockfish required")
    async def test_live_engine(self):
        for sample, expected in (("chess_brilliant", ["brilliant", "forced", "best"]),
                                 ("chess_replay", ["blunder", "best"])):
            story = example(sample)
            result, moves = await self.review(story)
            self.assertIn("Stockfish", result["engine"])
            self.assertEqual([m["label"] for m in moves[-len(expected):]], expected)
            if sample == "chess_replay":
                self.assertEqual(moves[0]["label"], "book")
                self.assertEqual(result["opening"]["eco"], "C23")
            else:
                self.assertIsNone(result["opening"])
                self.assertEqual(moves[0]["sacrifice"], 4)
                self.assertEqual(moves[0]["best_move"], "e5e8")
