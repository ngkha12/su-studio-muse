"""Frame-accurate Muse chess and quiz videos. Only local assets run in Chromium."""
import asyncio
import base64
import math
import wave
from array import array
from pathlib import Path
from typing import Annotated, Literal

from playwright.async_api import async_playwright
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .chess_review import Label, annotate
from .config import BASE_DIR, JOBS_DIR
from .data_story import FPS, Hex, story_encoder

Seconds = Annotated[float, Field(ge=0.4, le=30)]
Option = Annotated[str, Field(min_length=1, max_length=85)]


class Short(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, allow_inf_nan=False)
    title: str = Field(min_length=1, max_length=70)
    source_url: str = ""
    sfx_volume: float = Field(default=0.45, ge=0, le=1)


class ChessReplay(Short):
    pgn: str = Field(default="", max_length=30000)
    moves: list[Annotated[str, Field(min_length=1, max_length=12)]] = Field(default_factory=list, max_length=300)
    fen: str = Field(default="", max_length=120)
    analysis_enabled: bool = True
    stockfish_depth: int = Field(default=13, ge=8, le=16)
    show_opening: bool = True
    show_badges: bool = True
    move_labels: dict[int, Label] = Field(default_factory=dict)
    orientation: Literal["white", "black"] = "white"
    white: str = Field(default="", max_length=35)
    black: str = Field(default="", max_length=35)
    intro_seconds: float = Field(default=1, ge=0, le=10)
    move_seconds: Seconds = 1.2
    hold_end: float = Field(default=2, ge=0, le=15)
    notes: dict[int, Annotated[str, Field(max_length=120)]] = Field(default_factory=dict)
    timings: dict[int, Seconds] = Field(default_factory=dict)
    light_square: Hex = "#F1E7D2"
    dark_square: Hex = "#699488"
    accent: Hex = "#D3F866"

    @model_validator(mode="after")
    def check_input(self):
        if bool(self.moves) == bool(self.pgn) or (self.pgn and self.fen):
            raise ValueError("Chọn pgn hoặc moves. Nếu dùng pgn, đặt FEN trong header của PGN.")
        return self


class Question(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: str = Field(min_length=1, max_length=160)
    options: list[Option] = Field(min_length=2, max_length=5)
    answer: str = Field(pattern="^[A-E]$")
    explanation: str = Field(default="", max_length=155)
    think_seconds: float | None = Field(default=None, ge=1, le=30)
    reveal_seconds: Seconds | None = None

    @model_validator(mode="after")
    def check_answer(self):
        if ord(self.answer) - 65 >= len(self.options):
            raise ValueError("answer phải là chữ cái của một lựa chọn có trong options.")
        if len({s.casefold() for s in self.options}) != len(self.options):
            raise ValueError("Các phương án phải khác nhau.")
        return self


class Quiz(Short):
    questions: list[Question] = Field(min_length=1, max_length=40)
    think_seconds: float = Field(default=5, ge=1, le=30)
    reveal_seconds: Seconds = 3
    accent: Hex = "#FFD657"
    background: Hex = "#17153C"


def timeline_for(story, moves=None):
    timeline = []
    offset = 0
    if isinstance(story, Quiz):
        for number, q in enumerate(story.questions, 1):
            reveal = offset + round((q.think_seconds or story.think_seconds) * FPS)
            end = reveal + round((q.reveal_seconds or story.reveal_seconds) * FPS)
            timeline.append(dict(number=number, start=offset, reveal=reveal, end=end, answer=q.answer))
            offset = end
    else:
        if not moves or len(moves) > 300:
            raise ValueError("Cần 1–300 lượt đi hợp lệ.")
        if any(i < 1 or i > len(moves) for i in story.notes.keys() | story.timings.keys() | story.move_labels.keys()):
            raise ValueError("notes, timings và move_labels đánh số từ 1 đến hết danh sách lượt đi.")
        offset = round(story.intro_seconds * FPS)
        for i, move in enumerate(moves, 1):
            length = round(story.timings.get(i, story.move_seconds) * FPS)
            end = offset + length
            if i == len(moves):
                end += round(story.hold_end * FPS)
            timeline.append(dict(**move, ply=i, start=offset, land=offset + min(12, length // 2), end=end))
            offset = end
    if offset > 180 * FPS:
        raise ValueError("Video dài quá 180 giây. Hãy giảm thời gian hoặc chia tập.")
    return timeline


def write_effects(path, timeline, volume):
    """Short damped wood taps for moves, ticks and a rising interval for answers."""
    rate = 44100
    samples = array("h", [0]) * (timeline[-1]["end"] * rate // FPS)

    def tone(frame, hz, length, gain):
        start = frame * rate // FPS
        for i in range(min(int(length * rate), len(samples) - start)):
            t = i / rate
            envelope = min(1, t * 500) * math.exp(-6 * t / length)
            samples[start + i] += int(22000 * volume * gain * envelope * math.sin(math.tau * hz * t))

    for entry in timeline:
        if "land" in entry:
            tone(entry["land"], 370 if entry["capture"] else 515, .115, .85)
            tone(entry["land"], 1103, .06, .38)
        else:
            for tick in range(1, 4):
                frame = entry["reveal"] - tick * FPS
                if frame >= entry["start"]:
                    tone(frame, 940, .09, .54)
            tone(entry["reveal"], 659, .43, .75)
            tone(entry["reveal"] + 4, 988, .48, .7)
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", ""))
        wav.writeframes(samples.tobytes())


async def load_game(page, story):
    engine = BASE_DIR / "frontend/node_modules/chess.js/dist/cjs/chess.js"
    if not engine.exists():
        raise ValueError("Cài chess.js bằng npm ci --prefix frontend.")
    await page.add_script_tag(content="const exports = {};\n" + engine.read_text(encoding="utf-8"))
    return await page.evaluate("story => loadChess(story, exports.Chess)", story.model_dump())


async def render_short(mode, payload, cfg, job_id, progress_cb):
    story = (ChessReplay if mode == "chess_replay" else Quiz).model_validate(payload)
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        page = await browser.new_page()
        await page.goto(Path(__file__).with_name("shorts.html").as_uri())
        moves = await load_game(page, story) if isinstance(story, ChessReplay) else None
        timeline = timeline_for(story, moves)
        review = await annotate(story, timeline, progress_cb) if moves else {}
        start_pct = 25 if moves and story.analysis_enabled else 5
        frames = timeline[-1]["end"]
        await page.evaluate("args => setup(...args)", [story.model_dump(), timeline, FPS])
        effects = None
        if story.sfx_volume:
            effects = JOBS_DIR / job_id / "effects.wav"
            effects.parent.mkdir(parents=True, exist_ok=True)
            write_effects(effects, timeline, story.sfx_volume)
        work, video, track, credit, cmd = story_encoder(cfg, job_id, frames, effects)
        proc = await asyncio.create_subprocess_exec(*cmd, stdin=asyncio.subprocess.PIPE)
        try:
            for f in range(frames):
                jpeg = await page.evaluate("f => drawFrame(f)", f)
                proc.stdin.write(base64.b64decode(jpeg))
                await proc.stdin.drain()
                if f % FPS == 0:
                    progress_cb(start_pct + int(f / frames * (95 - start_pct)), f"{story.title} · {f // FPS}s")
        finally:
            proc.stdin.close()
            await proc.wait()
            await browser.close()
    if proc.returncode:
        raise RuntimeError("Không mã hóa được video.")
    (work / "story.mp4").replace(video)
    return video, {
        **story.model_dump(), **review, "mode": mode, "source": mode, "action": "auto_produce", "job_id": job_id,
        "fps": FPS, "timeline": timeline, "bgm_track": track.stem if track else None,
        "bgm_volume": cfg.bgm_volume, "music_credit": credit,
        "caption": (payload.get("custom_caption") or story.title) + ("\n" + credit if credit else ""),
    }
