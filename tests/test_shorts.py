import json
import unittest
from unittest.mock import Mock

from playwright.async_api import Error as BrowserError, async_playwright
from pydantic import ValidationError

from backend.cli_pipeline import _resolve_execution_mode
from backend.config import BASE_DIR
from backend.shorts import CHESS_STYLE_PRESETS, CHESS_THEME_BGM_GROUP, QUIZ_MODES, ChessPause, ChessReplay, Quiz, load_game, load_piece_uris, timeline_for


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
                       {"think_seconds": 0}, {"answer": 0}, {"theme_mode": "neon"}):
            with self.subTest(change=change), self.assertRaises(ValidationError):
                Quiz(title="Q", questions=[q | change])
        with self.assertRaises(ValueError):
            timeline_for(Quiz(title="Q", questions=[q] * 30))
        dark = Quiz(title="Q", questions=[q], theme_mode="dark").resolved_palette()
        light = Quiz(title="Q", questions=[q], theme_mode="light").resolved_palette()
        self.assertEqual(set(QUIZ_MODES), {"dark", "light"})
        self.assertNotEqual(dark["background"], light["background"])

    def test_chess_inputs(self):
        for data in ({}, {"pgn": "1. e4", "moves": ["e4"]}, {"moves": ["e4"], "orientation": "bad"}, {"moves": ["e4"], "result": "bad"}, {"moves": ["e4"], "style_preset": "alien"}):
            with self.assertRaises(ValidationError):
                ChessReplay(title="Title", **data)
        with self.assertRaises(ValueError):
            timeline_for(ChessReplay(title="Title", moves=["e4"], notes={2: "bad"}), [{}])
        default_chess = ChessReplay(title="Title", moves=["e4"])
        self.assertFalse(default_chess.show_move_notation)
        self.assertTrue(default_chess.dramatic_brilliant)
        self.assertEqual(default_chess.result, "auto")
        self.assertEqual(default_chess.style_preset, "classic")
        self.assertEqual(ChessPause().cta, "")
        self.assertEqual(set(CHESS_STYLE_PRESETS), {"classic", "modern_pop", "8bit", "avant"})
        self.assertEqual(set(CHESS_THEME_BGM_GROUP), {"classic", "modern_pop", "8bit", "avant"})
        for alias, expected in (("pop", "modern_pop"), ("pixel", "8bit"), ("avant_garde", "avant")):
            c = ChessReplay(title="Title", moves=["e4"], style_preset=alias)
            self.assertEqual(c.style_preset, expected)
            uris = load_piece_uris(c.resolved_style()["piece_set"])
            self.assertEqual(len(uris), 12)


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
            resign = await game(ChessReplay(title="Resign", pgn="1. e4 e5 2. Qh5 Nc6 1-0"))
            self.assertEqual(resign[-1]["pgn_result"], "1-0")
            self.assertFalse(resign[-1]["mate"])
            with self.assertRaises(BrowserError):
                await game(ChessReplay(title="Test", moves=["e5"]))
            await browser.close()

    async def test_quiz_safe_zone_9_16(self):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch()
            page = await browser.new_page()
            await page.goto((BASE_DIR / "backend/shorts.html").as_uri())
            story = Quiz(**sample("quiz"))
            cues = timeline_for(story)
            data = story.model_dump()
            data["palette"] = story.resolved_palette()
            await page.evaluate("args => setup(...args)", [data, cues, 30])
            for frame in (30, cues[0]["reveal"] + 15):
                result = await page.evaluate("""(f) => {
                    drawFrame(f);
                    const ctx = canvas.getContext('2d');
                    const bg = ctx.getImageData(0, 0, 1, 1).data;
                    const isCleanBand = (y0, h) => {
                        const d = ctx.getImageData(0, y0, canvas.width, h).data;
                        for (let i = 0; i < d.length; i += 4) {
                            if (d[i] !== bg[0] || d[i+1] !== bg[1] || d[i+2] !== bg[2]) return false;
                        }
                        return true;
                    };
                    return {
                        w: canvas.width,
                        h: canvas.height,
                        topClean: isCleanBand(0, 228),
                        bottomClean: isCleanBand(1570, 350),
                    };
                }""", frame)
                self.assertEqual((result["w"], result["h"]), (1080, 1920))
                self.assertTrue(result["topClean"], f"Top safe zone violated at frame {frame}")
                self.assertTrue(result["bottomClean"], f"Bottom safe zone violated at frame {frame}")
            await browser.close()
