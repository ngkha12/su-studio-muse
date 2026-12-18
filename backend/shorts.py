"""Frame-accurate Muse chess and quiz videos. Only local assets run in Chromium."""
import asyncio
import base64
import math
import wave
from array import array
from pathlib import Path
from typing import Annotated, Literal

from playwright.async_api import async_playwright
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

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


class ChessPause(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid", allow_inf_nan=False)
    seconds: float = Field(default=4.0, ge=1.0, le=15.0)
    prompt: str = Field(default="Dừng video và tìm nước đi tốt nhất!", min_length=1, max_length=120)
    cta: str = Field(default="DỪNG VIDEO · SUY NGHĨ", min_length=1, max_length=42)
    show_countdown: bool = True
    accent: Hex | None = None


class ChessReplay(Short):
    pgn: str = Field(default="", max_length=30000)
    moves: list[Annotated[str, Field(min_length=1, max_length=12)]] = Field(default_factory=list, max_length=300)
    fen: str = Field(default="", max_length=120)
    analysis_enabled: bool = True
    stockfish_depth: int = Field(default=14, ge=8, le=16)
    show_opening: bool = True
    show_badges: bool = True
    show_move_notation: bool = False
    dramatic_brilliant: bool = True
    result: Literal["auto", "none", "white_resign", "black_resign", "draw"] = "auto"
    move_labels: dict[int, Label] = Field(default_factory=dict)
    pauses: dict[int, ChessPause] = Field(default_factory=dict)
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

    @field_validator("pauses", mode="before")
    @classmethod
    def normalize_pauses(cls, value):
        if not isinstance(value, dict):
            return value
        return {k: ({"prompt": v} if isinstance(v, str) else v) for k, v in value.items()}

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


QuizPreset = Literal[
    "auto",
    "obsidian_cobalt",
    "forest_brass",
    "burgundy_ivory",
    "espresso_ochre",
    "paper_cobalt",
    "sage_slate",
    "chalk_vermilion",
    "ice_navy",
]

QUIZ_PRESETS: dict[str, dict[str, str]] = {
    # Dark mode (studio / báo chí / cổ điển — tránh tím-neon)
    "obsidian_cobalt": {
        "mode": "dark",
        "background": "#141923",
        "surface": "#1E2634",
        "border": "#2E3A4E",
        "text": "#F4F6FA",
        "muted": "#94A3B8",
        "accent": "#3B82F6",
        "urgent": "#E11D48",
        "correct_bg": "#15803D",
        "correct_text": "#FFFFFF",
        "badge_bg": "#283347",
    },
    "forest_brass": {
        "mode": "dark",
        "background": "#13201B",
        "surface": "#1C2F28",
        "border": "#2D473D",
        "text": "#F3F5F2",
        "muted": "#9BB2A7",
        "accent": "#D4A24C",
        "urgent": "#DC4C3E",
        "correct_bg": "#2E7D32",
        "correct_text": "#FFFFFF",
        "badge_bg": "#263F36",
    },
    "burgundy_ivory": {
        "mode": "dark",
        "background": "#24141A",
        "surface": "#331D25",
        "border": "#4D2E39",
        "text": "#FAF5F7",
        "muted": "#C4A5B0",
        "accent": "#E8B86D",
        "urgent": "#F43F5E",
        "correct_bg": "#1F7A53",
        "correct_text": "#FFFFFF",
        "badge_bg": "#452732",
    },
    "espresso_ochre": {
        "mode": "dark",
        "background": "#1C1714",
        "surface": "#2A231E",
        "border": "#40362F",
        "text": "#F7F4F0",
        "muted": "#B5A89E",
        "accent": "#E09132",
        "urgent": "#DC2626",
        "correct_bg": "#2A7B4F",
        "correct_text": "#FFFFFF",
        "badge_bg": "#3A3029",
    },
    # Light mode (tạp chí / gallery — sạch, tránh kem-cam AI)
    "paper_cobalt": {
        "mode": "light",
        "background": "#F5F7FA",
        "surface": "#FFFFFF",
        "border": "#D8E0EB",
        "text": "#101828",
        "muted": "#526071",
        "accent": "#1D4ED8",
        "urgent": "#C81E1E",
        "correct_bg": "#15803D",
        "correct_text": "#FFFFFF",
        "badge_bg": "#E8EEF6",
    },
    "sage_slate": {
        "mode": "light",
        "background": "#EDF2EE",
        "surface": "#FFFFFF",
        "border": "#CBD7CE",
        "text": "#16221C",
        "muted": "#53665C",
        "accent": "#1F6E58",
        "urgent": "#C2410C",
        "correct_bg": "#166534",
        "correct_text": "#FFFFFF",
        "badge_bg": "#DCE6DF",
    },
    "chalk_vermilion": {
        "mode": "light",
        "background": "#F7F7F5",
        "surface": "#FFFFFF",
        "border": "#DDDCD7",
        "text": "#141413",
        "muted": "#63625D",
        "accent": "#C93B2B",
        "urgent": "#991B1B",
        "correct_bg": "#1D6F42",
        "correct_text": "#FFFFFF",
        "badge_bg": "#ECEBE6",
    },
    "ice_navy": {
        "mode": "light",
        "background": "#EEF4FA",
        "surface": "#FFFFFF",
        "border": "#C8DAEC",
        "text": "#0F1E36",
        "muted": "#4E6480",
        "accent": "#0B4F8A",
        "urgent": "#C81E1E",
        "correct_bg": "#157A4B",
        "correct_text": "#FFFFFF",
        "badge_bg": "#DCE9F5",
    },
}


class Quiz(Short):
    questions: list[Question] = Field(min_length=1, max_length=40)
    think_seconds: float = Field(default=5, ge=1, le=30)
    reveal_seconds: Seconds = 3
    theme_mode: Literal["dark", "light"] = "dark"
    color_preset: QuizPreset = "auto"
    accent: Hex | None = None
    background: Hex | None = None

    def resolved_palette(self) -> dict[str, str]:
        preset_key = self.color_preset
        if preset_key == "auto":
            preset_key = "paper_cobalt" if self.theme_mode == "light" else "obsidian_cobalt"
        palette = dict(QUIZ_PRESETS[preset_key])
        if self.background:
            palette["background"] = self.background
        if self.accent:
            palette["accent"] = self.accent
        palette["preset"] = preset_key
        return palette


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
        indexed_keys = story.notes.keys() | story.timings.keys() | story.move_labels.keys() | story.pauses.keys()
        if any(i < 1 or i > len(moves) for i in indexed_keys):
            raise ValueError("notes, timings, move_labels và pauses đánh số từ 1 đến hết danh sách lượt đi.")
        offset = round(story.intro_seconds * FPS)
        for i, move in enumerate(moves, 1):
            pause = story.pauses.get(i)
            pause_fields = {"pause_start": None}
            if pause:
                pause_start = offset
                offset += round(pause.seconds * FPS)
                pause_fields = {
                    "pause_start": pause_start,
                    "pause_seconds": pause.seconds,
                    "pause_prompt": pause.prompt,
                    "pause_cta": pause.cta,
                    "pause_show_countdown": pause.show_countdown,
                    "pause_accent": pause.accent,
                }
            length = round(story.timings.get(i, story.move_seconds) * FPS)
            end = offset + length
            if i == len(moves):
                end += round(story.hold_end * FPS)
            timeline.append(dict(**move, **pause_fields, ply=i, start=offset, land=offset + min(12, length // 2), end=end))
            offset = end
    if offset > 180 * FPS:
        raise ValueError("Video dài quá 180 giây. Hãy giảm thời gian hoặc chia tập.")
    return timeline


def write_effects(path, timeline, volume, dramatic_brilliant=True):
    """Short damped wood taps for moves, dramatic boom+chime for brilliant, ticks and chimes."""
    rate = 44100
    samples = array("h", [0]) * (timeline[-1]["end"] * rate // FPS)

    def tone(frame, hz, length, gain):
        start = frame * rate // FPS
        for i in range(min(int(length * rate), len(samples) - start)):
            t = i / rate
            envelope = min(1, t * 500) * math.exp(-6 * t / length)
            val = samples[start + i] + int(22000 * volume * gain * envelope * math.sin(math.tau * hz * t))
            samples[start + i] = max(-32767, min(32767, val))

    for entry in timeline:
        if "land" in entry:
            if entry.get("pause_start") is not None:
                total_ticks = min(5, max(1, int(math.ceil(entry.get("pause_seconds") or 0))))
                for tick in range(1, total_ticks + 1):
                    frame = entry["start"] - tick * FPS
                    if frame >= entry["pause_start"]:
                        tone(frame, 1020 if tick <= 2 else 860, .085, .52 if tick <= 2 else .42)
                tone(entry["start"], 659, .24, .55)
                tone(entry["start"] + 3, 880, .28, .50)
            tone(entry["land"], 370 if entry["capture"] else 515, .115, .85)
            tone(entry["land"], 1103, .06, .38)
            if dramatic_brilliant and entry.get("label") == "brilliant":
                # Hiệu ứng âm thanh dramatic cho nước đi Brilliant (sub-bass boom + hợp âm sáng).
                tone(entry["land"], 82, .65, .95)
                tone(entry["land"], 123, .45, .65)
                tone(entry["land"] + 1, 523.25, .55, .48)
                tone(entry["land"] + 2, 659.25, .55, .44)
                tone(entry["land"] + 3, 783.99, .62, .44)
                tone(entry["land"] + 4, 1046.5, .72, .42)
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


def suggest_pauses(timeline):
    """Gợi ý các nước đi đáng chú ý để biên tập viên tham khảo; Su Studio không tự bật đồng hồ."""
    reasons = {
        "brilliant": "Nước thí quân thiên tài (brilliant)",
        "great": "Nước đi duy nhất / bước ngoặt (great)",
        "blunder": "Sai lầm nghiêm trọng mở cơ hội cho đối thủ (blunder)",
    }
    suggestions = []
    for m in timeline:
        label = m.get("label")
        if label in reasons:
            reason = reasons[label]
        elif m.get("mate") and m.get("ply", 0) > 1:
            reason = "Nước chiếu hết kết thúc ván cờ"
        elif m.get("sacrifice", 0) >= 2 and label in {"best", "excellent"}:
            reason = "Nước thí quân chính xác"
        else:
            continue
        suggestions.append({
            "ply": m["ply"],
            "number": m["number"],
            "color": m["color"],
            "san": m["san"],
            "label": label,
            "sacrifice": m.get("sacrifice", 0),
            "reason": reason,
        })
    return suggestions


async def analyze_chess(payload, job_id, progress_cb):
    """Nhịp 1 cho biên tập viên: chạy chess.js + sách khai cuộc + Stockfish, trả JSON không xuất MP4."""
    normalized = dict(payload)
    if not str(normalized.get("title") or "").strip():
        normalized["title"] = "Phân tích ván cờ"
    story = ChessReplay.model_validate(normalized)
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        page = await browser.new_page()
        try:
            await page.goto(Path(__file__).with_name("shorts.html").as_uri())
            moves = await load_game(page, story)
            names = await page.evaluate("() => names")
        finally:
            await browser.close()
    timeline = timeline_for(story, moves)
    review = await annotate(story, timeline, progress_cb)
    progress_cb(100, f"Hoàn tất phân tích {len(timeline)} lượt")
    move_keys = (
        "ply", "number", "color", "san", "uci", "from", "to", "before", "fen",
        "label", "auto_label", "book_move", "opening", "sacrifice",
        "capture", "castle", "check", "mate", "draw",
        "best_move", "depth", "best_score", "played_score",
    )
    analyzed = [{k: m[k] for k in move_keys if k in m} for m in timeline]
    return {
        "job_id": job_id,
        "mode": "chess_analyze",
        "source": "chess_replay",
        "action": "chess_analyze",
        "title": story.title,
        "white": (names or {}).get("w") or story.white or "Trắng",
        "black": (names or {}).get("b") or story.black or "Đen",
        "orientation": story.orientation,
        "pgn": story.pgn,
        "fen": story.fen,
        "analysis_enabled": story.analysis_enabled,
        "stockfish_depth": story.stockfish_depth,
        **review,
        "total_plies": len(analyzed),
        "moves": analyzed,
        "suggested_pauses": suggest_pauses(analyzed),
        "pauses_applied": {str(k): v.model_dump() for k, v in story.pauses.items()},
        "editor_note": (
            "Su Studio không tự bật đồng hồ đếm ngược. Biên tập viên xem mảng moves/suggested_pauses "
            "rồi truyền pauses theo số ply (ví dụ {\"1\": {\"seconds\": 4, \"prompt\": \"Dừng video và tìm lời giải!\"}}) "
            "khi gọi mode='chess_replay' để xuất video."
        ),
    }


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
        story_data = story.model_dump()
        if isinstance(story, Quiz):
            story_data["palette"] = story.resolved_palette()
        await page.evaluate("args => setup(...args)", [story_data, timeline, FPS])
        effects = None
        if story.sfx_volume:
            effects = JOBS_DIR / job_id / "effects.wav"
            effects.parent.mkdir(parents=True, exist_ok=True)
            write_effects(
                effects,
                timeline,
                story.sfx_volume,
                dramatic_brilliant=getattr(story, "dramatic_brilliant", False),
            )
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
