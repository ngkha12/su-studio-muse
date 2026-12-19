"""Offline opening lookup and move annotations from a single Stockfish UCI process."""

import asyncio
import math
import os
import re
import shutil
from contextlib import asynccontextmanager
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

from .config import ASSETS_DIR

Label = Literal["book", "brilliant", "great", "best", "excellent", "good",
                "inaccuracy", "mistake", "blunder", "miss", "forced", "none"]


def position_key(fen):
    return " ".join(fen.split()[:4])


@lru_cache(maxsize=1)
def opening_book():
    data = (ASSETS_DIR / "chess/openings.tsv").read_text(encoding="utf-8")
    book = {}
    for line in data.splitlines():
        key, *label = line.split("\t")
        book[key] = dict(eco=label[0], name=label[1]) if label else None
    return book


@dataclass(frozen=True)
class Line:
    uci: str
    cp: int
    depth: int
    mate: int | None = None

    @property
    def value(self):
        return math.copysign(100000 - abs(self.mate), self.mate) if self.mate else self.cp

    def score(self, sign=1):
        if not self.mate:
            return {"cp": sign * self.cp}
        # After a move, the mover has already spent one of their mating moves.
        return {"mate": sign * self.mate + int(sign < 0 and self.mate < 0)}


class UCI:
    def __init__(self, proc):
        self.proc = proc
        self.name = "Stockfish"

    async def command(self, commands, until):
        self.proc.stdin.write((commands + "\n").encode())
        await self.proc.stdin.drain()
        lines = []
        while True:
            raw = await self.proc.stdout.readline()
            if not raw:
                raise RuntimeError("Stockfish dừng trước khi trả kết quả.")
            line = raw.decode(errors="replace").strip()
            if line.startswith(until):
                return lines
            lines.append(line)

    async def search(self, initial, played, depth):
        # Only normalized chess.js output reaches the UCI transport.
        if not re.fullmatch(r"[prnbqkPRNBQK1-8/]+ [wb] [KQkq-]+ [a-h1-8-]+ \d+ \d+", initial):
            raise ValueError("FEN không hợp lệ cho Stockfish.")
        if any(not re.fullmatch("[a-h][1-8][a-h][1-8][qrbn]?", move) for move in played):
            raise ValueError("Nước đi UCI không hợp lệ.")
        moves = " moves " + " ".join(played) if played else ""
        cmd = f"position fen {initial}{moves}\ngo depth {depth} nodes 500000"
        lines = await asyncio.wait_for(self.command(cmd, "bestmove "), 25)
        exact, fallback = {}, {}
        for line in lines:
            if not line.startswith("info depth ") or " pv " not in line or " score " not in line:
                continue
            parts = line.split()
            i = parts.index("score")
            n = int(parts[i + 2])
            mate = parts[i + 1] == "mate"
            mpv = int(parts[parts.index("multipv") + 1]) if "multipv" in parts else 1
            entry = Line(parts[parts.index("pv") + 1], 0 if mate else n, int(parts[2]), n if mate else None)
            if "lowerbound" in parts or "upperbound" in parts:
                fallback[mpv] = entry
            else:
                exact[mpv] = entry
        best = exact.get(1) or fallback.get(1)
        if not best:
            raise RuntimeError("Stockfish không trả về nước đi hợp lệ.")
        return best, exact.get(2) or fallback.get(2)


@asynccontextmanager
async def stockfish():
    path = os.getenv("STOCKFISH_BIN") or shutil.which("stockfish")
    if not path:
        path = next((p for p in ("/opt/homebrew/bin/stockfish", "/usr/local/bin/stockfish",
                                 "/usr/games/stockfish") if Path(p).is_file()), None)
    if not path:
        raise ValueError("Cần cài Stockfish (brew install stockfish hoặc apt install stockfish) "
                         "hoặc đặt analysis_enabled=false.")
    proc = await asyncio.create_subprocess_exec(path, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
    engine = UCI(proc)
    try:
        info = await asyncio.wait_for(engine.command("uci", "uciok"), 20)
        engine.name = next((s[8:] for s in info if s.startswith("id name ")), engine.name)
        await asyncio.wait_for(engine.command("setoption name MultiPV value 2\nisready", "readyok"), 20)
        yield engine
    finally:
        if proc.returncode is None:
            proc.stdin.write(b"quit\n")
            try:
                await asyncio.wait_for(proc.wait(), 2)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()


def chance(cp):
    # Smooth out small changes in already won/lost positions.
    return 1 / (1 + math.exp(-max(-2000, min(2000, cp)) / 200))


def classify(move, best, second, after):
    """Compare both positions from the mover's perspective. Labels are Su Studio's."""
    exact = move["uci"] == best.uci
    value = -after.value if after else (100000 if move["mate"] else 0)
    loss = 0 if exact else max(0, chance(best.value) - chance(value))
    if move["mate"]:
        return "best"
    if not second:
        return "forced"
    if move["book_move"] and loss < .10:
        return "book"
    if loss <= .02 and move["sacrifice"] >= 2 and value >= -50 and second.value < 250:
        return "brilliant"
    if exact and chance(best.value) - chance(second.value) >= .18 and value >= -50:
        return "great"
    if exact:
        return "best"
    if best.value >= 250 and -80 <= value <= 80 and loss >= .15:
        return "miss"
    for limit, label in ((.02, "excellent"), (.05, "good"), (.10, "inaccuracy"), (.20, "mistake")):
        if loss < limit:
            return label
    return "blunder"


async def annotate(story, timeline, progress):
    book = opening_book()
    initial = timeline[0]["before"]
    opening = book.get(position_key(initial))
    for m in timeline:
        key = position_key(m["fen"])
        opening = book.get(key) or opening
        m.update(opening=opening, book_move=key in book, label="book" if key in book else None)

    name = None
    if story.analysis_enabled:
        async with stockfish() as engine:
            name = engine.name
            played = []
            best, second = await engine.search(initial, played, story.stockfish_depth)
            for i, m in enumerate(timeline):
                progress(2 + int(23*i/len(timeline)), f"{name} · {i+1}/{len(timeline)}")
                played.append(m["uci"])
                after, runner_up = (None, None) if m["mate"] or m["stalemate"] else (
                    await engine.search(initial, played, story.stockfish_depth)
                )
                m.update(
                    best_move=best.uci, depth=best.depth, best_score=best.score(),
                    played_score=after.score(-1) if after else ({"mate": 1} if m["mate"] else {"cp": 0}),
                    label=classify(m, best, second, after),
                )
                best, second = after, runner_up
    for m in timeline:
        if m["ply"] in story.move_labels:
            m["auto_label"] = m["label"]
            override = story.move_labels[m["ply"]]
            m["label"] = None if override == "none" else override
    return {"engine": name, "opening": opening}
