import shutil
import unittest
from pathlib import Path

from playwright.async_api import async_playwright
from pydantic import ValidationError

from backend.chess_review import UCI, Line, annotate, classify, opening_book
from backend.cli_pipeline import _resolve_execution_mode, build_parser
from backend.config import BASE_DIR
from backend.shorts import ChessReplay, analyze_chess, load_game, timeline_for, write_effects


def example(name):
    return ChessReplay.model_validate_json((BASE_DIR / f"examples/{name}.json").read_text())


class ReviewTest(unittest.TestCase):
    def test_options_and_overrides(self):
        for override in ({"stockfish_depth": 50}, {"move_labels": {"1": "invented"}}, {"pauses": {"1": {"seconds": 30}}}):
            with self.assertRaises(ValidationError):
                ChessReplay(title="Test", moves=["e4"], **override)
        with self.assertRaises(ValueError):
            timeline_for(ChessReplay(title="Test", moves=["e4"], move_labels={2: "best"}), [{}])
        with self.assertRaises(ValueError):
            timeline_for(ChessReplay(title="Test", moves=["e4"], pauses={2: "Dừng lại!"}), [{}])

    def test_pauses_are_strictly_editorial(self):
        # Không truyền pauses thì không có bất kỳ khung dừng đếm ngược nào.
        plain = ChessReplay(title="No pause", moves=["e4", "e5"], intro_seconds=1, move_seconds=1, hold_end=0)
        tl_plain = timeline_for(plain, [{"san": "e4", "capture": False}, {"san": "e5", "capture": False}])
        self.assertTrue(all(m["pause_start"] is None for m in tl_plain))
        self.assertEqual(tl_plain[0]["start"], 30)

        # Biên tập viên chỉ định pauses (hỗ trợ cả string rút gọn lẫn object đầy đủ).
        edited = ChessReplay(
            title="With pause",
            moves=["e4", "e5"],
            intro_seconds=1,
            move_seconds=1,
            hold_end=0,
            pauses={1: "Dừng video tìm nước khai cuộc!", 2: {"seconds": 3, "prompt": "Đen đáp trả sao?", "cta": "SUY NGHĨ"}},
        )
        tl = timeline_for(edited, [{"san": "e4", "capture": False}, {"san": "e5", "capture": False}])
        self.assertEqual((tl[0]["pause_start"], tl[0]["start"]), (30, 150))
        self.assertEqual(tl[0]["pause_prompt"], "Dừng video tìm nước khai cuộc!")
        self.assertEqual((tl[1]["pause_start"], tl[1]["start"]), (180, 270))
        self.assertEqual(tl[1]["pause_cta"], "SUY NGHĨ")

    def test_cli_chess_analyze_mode_resolution(self):
        args = build_parser().parse_args([])
        self.assertEqual(_resolve_execution_mode(args, {"mode": "chess_analyze"}), "chess_analyze")
        self.assertEqual(_resolve_execution_mode(args, {"mode": "chess_review"}), "chess_analyze")
        self.assertEqual(_resolve_execution_mode(args, {"mode": "chess_replay", "action": "analyze"}), "chess_analyze")
        self.assertEqual(_resolve_execution_mode(args, {"mode": "chess_replay"}), "chess_replay")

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
                self.assertTrue(all(m["pause_start"] is None for m in moves))
            else:
                self.assertIsNone(result["opening"])
                self.assertEqual(moves[0]["sacrifice"], 4)
                self.assertEqual(moves[0]["best_move"], "e5e8")
                self.assertIsNotNone(moves[0]["pause_start"])
                self.assertLess(moves[0]["pause_start"], moves[0]["start"])

    @unittest.skipUnless(shutil.which("stockfish") or Path("/usr/games/stockfish").exists(), "Stockfish required")
    async def test_analyze_chess_step1_and_pause_frames(self):
        payload = example("chess_analyze").model_dump()
        manifest = await analyze_chess(payload, "test_job", lambda *_: None)
        self.assertEqual(manifest["mode"], "chess_analyze")
        self.assertEqual(manifest["total_plies"], 3)
        self.assertEqual(manifest["moves"][0]["label"], "brilliant")
        self.assertEqual(manifest["suggested_pauses"][0]["ply"], 1)
        self.assertEqual(manifest["pauses_applied"], {})

        # Kiểm tra render khung hình trong pha đếm ngược và tạo file SFX không lỗi tràn.
        story = example("chess_brilliant")
        async with async_playwright() as pw:
            browser = await pw.chromium.launch()
            page = await browser.new_page()
            await page.goto((BASE_DIR / "backend/shorts.html").as_uri())
            timeline = timeline_for(story, await load_game(page, story))
            await annotate(story, timeline, lambda *_: None)
            await page.evaluate("args=>setup(...args)", [story.model_dump(), timeline, 30])
            pause_mid = (timeline[0]["pause_start"] + timeline[0]["start"]) // 2
            self.assertTrue(await page.evaluate("f=>drawFrame(f).length > 10000", pause_mid))
            self.assertTrue(await page.evaluate("f=>drawFrame(f).length > 10000", timeline[0]["land"]))
            await browser.close()
        wav_path = BASE_DIR / "ci_output/test_pause_sfx.wav"
        wav_path.parent.mkdir(parents=True, exist_ok=True)
        write_effects(wav_path, timeline, 0.6)
        self.assertGreater(wav_path.stat().st_size, 44)
        wav_path.unlink(missing_ok=True)
