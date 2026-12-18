import json
import unittest
from unittest.mock import Mock

from playwright.async_api import Error as BrowserError, async_playwright
from pydantic import ValidationError

from backend.cli_pipeline import _resolve_execution_mode
from backend.config import BASE_DIR
from backend.shorts import ChessReplay, Quiz, load_game, timeline_for


def sample(mode):
    return json.loads((BASE_DIR / "examples" / f"{mode}.json").read_text())


class ShortTests(unittest.TestCase):
    def test_modes(self):
        for name, expected in (("quiz", "quiz"), ("trivia", "quiz"), ("chess_replay", "chess_replay")):
            self.assertEqual(_resolve_execution_mode(Mock(), {"mode": name}), expected)

    def test_quiz_timing(self):
        cues = timeline_for(Quiz(**sample("quiz")))
        self.assertEqual([c["reveal"] for c in cues], [150, 420])
        self.assertEqual(cues[0]["end"], cues[1]["start"])
        self.assertEqual(cues[1]["end"], 510)

    def test_quiz_validation(self):
        q = sample("quiz")["questions"][0]
        for change in ({"options": ["A"]}, {"answer": "E"}, {"options": ["A", "a", "B"]},
                       {"think_seconds": 0}, {"answer": 0}):
            with self.subTest(change=change), self.assertRaises(ValidationError):
                Quiz(title="Q", questions=[q | change])
        with self.assertRaises(ValueError):
            timeline_for(Quiz(title="Q", questions=[q] * 30))

    def test_chess_inputs(self):
        for data in ({}, {"pgn": "1. e4", "moves": ["e4"]}, {"moves": ["e4"], "orientation": "bad"}):
            with self.assertRaises(ValidationError):
                ChessReplay(title="Title", **data)
        with self.assertRaises(ValueError):
            timeline_for(ChessReplay(title="Title", moves=["e4"], notes={2: "bad"}), [{}])


class ChessEngineTests(unittest.IsolatedAsyncioTestCase):
    async def test_chess_positions(self):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch()
            page = await browser.new_page()

            async def game(story):
                await page.goto((BASE_DIR / "backend/shorts.html").as_uri())
                return timeline_for(story, await load_game(page, story))

            mate = await game(ChessReplay(**sample("chess_replay")))
            self.assertTrue(mate[-1]["mate"])
            self.assertEqual(mate[-1]["san"], "Qxf7#")
            self.assertEqual(mate[2]["end"] - mate[2]["start"], 54)
            castle = await game(ChessReplay(title="Test", orientation="black",
                                           moves="e4 e5 Nf3 Nc6 Bc4 Nf6 O-O".split()))
            self.assertTrue(castle[-1]["castle"])
            self.assertIn("RNBQ1RK1", castle[-1]["fen"])
            promo = await game(ChessReplay(title="Test", fen="7k/P7/8/8/8/8/8/4K3 w - - 0 1",
                                          moves=["a8=Q+"]))
            self.assertTrue(promo[-1]["fen"].startswith("Q6k"))
            ep = await game(ChessReplay(title="Test", moves="e4 a6 e5 d5 exd6".split()))
            self.assertTrue(ep[-1]["capture"])
            with self.assertRaises(BrowserError):
                await game(ChessReplay(title="Test", moves=["e5"]))
            await browser.close()
