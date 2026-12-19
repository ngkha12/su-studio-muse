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

from .chess_avatars import player_avatars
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
    prompt: str = Field(default="Tìm nước đi tốt nhất!", min_length=1, max_length=120)
    cta: str = Field(default="", max_length=42)
    show_countdown: bool = True
    accent: Hex | None = None


# 4 bộ phong cách đồng bộ hoàn chỉnh cho Chess Replay (quân cờ + bàn cờ + họa tiết + nền + font chữ + màu sắc).
CHESS_STYLE_PRESETS: dict[str, dict] = {
    "classic": {
        "preset": "classic",
        "piece_set": "classic",
        "bg": "#141413",
        "bg_texture": "none",
        "light_square": "#EFECE6",
        "dark_square": "#5A5651",
        "board_texture": "none",
        "board_frame": "none",
        "frame_color": "#2C2A27",
        "accent": "#D6B46C",
        "highlight_from": "#D6B46C68",
        "highlight_to": "#D6B46CAA",
        "prev_from": "#D6B46C44",
        "prev_to": "#D6B46C70",
        "text": "#FFFDF6",
        "muted": "#A6A198",
        "coord": "#A6A198",
        "card_bg": "#201F1D",
        "card_border": "#D6B46C88",
        "card_shadow": "",
        "card_radius": 20,
        "ring_bg": "#141413",
        "track_bg": "#FFFFFF22",
        "badge_ring": "#141413",
        "check_square": "#B83B3B",
        "urgent": "#D9534F",
        "brilliant_glow": "#53F1DC",
        "font_body": "Viet",
        "font_display": "Heavy",
        "font_coord": "Viet",
        "display_scale": 1.0,
        "pixelated": False,
        "piece_shadow": False,
        "player_dot_dark": "#1C1917",
    },
    "modern_pop": {
        "preset": "modern_pop",
        "piece_set": "anarcandy",
        "bg": "#F7F0E4",
        "bg_texture": "halftone",
        "light_square": "#FAF6EE",
        "dark_square": "#736B78",
        "board_texture": "risograph",
        "board_frame": "pop",
        "frame_color": "#161B33",
        "accent": "#F04E77",
        "highlight_from": "#FFB70378",
        "highlight_to": "#FFB703BD",
        "prev_from": "#FFB70348",
        "prev_to": "#FFB70375",
        "text": "#161B33",
        "muted": "#5E5668",
        "coord": "#474152",
        "card_bg": "#FFFFFF",
        "card_border": "#161B33",
        "card_shadow": "#161B33",
        "card_radius": 14,
        "ring_bg": "#FFF2F5",
        "track_bg": "#161B331F",
        "badge_ring": "#161B33",
        "check_square": "#E63946",
        "urgent": "#E63946",
        "brilliant_glow": "#00D4C8",
        "font_body": "Viet",
        "font_display": "PopDisplay",
        "font_coord": "Viet",
        "display_scale": 1.02,
        "pixelated": False,
        "piece_shadow": False,
        "player_dot_dark": "#161B33",
    },
    "8bit": {
        "preset": "8bit",
        "piece_set": "pixel",
        "bg": "#0E1113",
        "bg_texture": "scanlines",
        "light_square": "#D9D4BE",
        "dark_square": "#5C6458",
        "board_texture": "pixel_dither",
        "board_frame": "pixel",
        "frame_color": "#F5B700",
        "accent": "#F5B700",
        "highlight_from": "#F5B70062",
        "highlight_to": "#F5B700A8",
        "prev_from": "#F5B7003A",
        "prev_to": "#F5B70066",
        "text": "#F5F1E0",
        "muted": "#9AA496",
        "coord": "#B6C0B0",
        "card_bg": "#171C1F",
        "card_border": "#F5B700",
        "card_shadow": "#000000",
        "card_radius": 0,
        "ring_bg": "#0E1113",
        "track_bg": "#FFFFFF24",
        "badge_ring": "#0E1113",
        "check_square": "#C93232",
        "urgent": "#FF4D4D",
        "brilliant_glow": "#3BF4DE",
        "font_body": "PixelTech",
        "font_display": "PixelDisplay",
        "font_coord": "PixelDisplay",
        "display_scale": 1.26,
        "pixelated": True,
        "piece_shadow": False,
        "player_dot_dark": "#0E1113",
    },
    "avant": {
        "preset": "avant",
        "piece_set": "pirouetti",
        "bg": "#EFEBE2",
        "bg_texture": "swiss_grid",
        "light_square": "#C8BEB0",
        "dark_square": "#56534D",
        "board_texture": "gallery_grain",
        "board_frame": "gallery",
        "frame_color": "#181715",
        "accent": "#C43E29",
        "highlight_from": "#D4A1485C",
        "highlight_to": "#D4A148A3",
        "prev_from": "#D4A14838",
        "prev_to": "#D4A14866",
        "text": "#161513",
        "muted": "#68635B",
        "coord": "#57524B",
        "card_bg": "#FAF8F3",
        "card_border": "#181715",
        "card_shadow": "",
        "card_radius": 2,
        "ring_bg": "#EFEBE2",
        "track_bg": "#1817151C",
        "badge_ring": "#FAF8F3",
        "check_square": "#C43E29",
        "urgent": "#B82E22",
        "brilliant_glow": "#0D9488",
        "font_body": "Viet",
        "font_display": "GallerySerif",
        "font_coord": "Viet",
        "display_scale": 1.04,
        "pixelated": False,
        "piece_shadow": True,
        "player_dot_dark": "#161513",
    },
}

CHESS_THEME_BGM_GROUP: dict[str, str] = {
    "classic": "chess",
    "modern_pop": "chess_pop",
    "8bit": "chess_8bit",
    "avant": "chess_avant",
}

_CHESS_PRESET_ALIASES = {
    "default": "classic",
    "pop": "modern_pop",
    "modern-pop": "modern_pop",
    "modernpop": "modern_pop",
    "anarcandy": "modern_pop",
    "pixel": "8bit",
    "8-bit": "8bit",
    "retro": "8bit",
    "retro_8bit": "8bit",
    "avant_garde": "avant",
    "avant-garde": "avant",
    "avantgarde": "avant",
    "pirouetti": "avant",
    "gallery": "avant",
}


Avatar = Annotated[str, Field(
    max_length=128,
    pattern=r"^(auto|none|(lichess|chess\.com):[A-Za-z0-9_-]{2,40}|wikimedia:[^|:#/]+)$",
)]


class ChessReplay(Short):
    pgn: str = Field(default="", max_length=30000)
    moves: list[Annotated[str, Field(min_length=1, max_length=12)]] = Field(default_factory=list, max_length=300)
    fen: str = Field(default="", max_length=120)
    analysis_enabled: bool = True
    stockfish_depth: int = Field(default=14, ge=8, le=16)
    show_opening: bool = True
    show_badges: bool = True
    show_avatars: bool = True
    white_avatar: Avatar = "auto"
    black_avatar: Avatar = "auto"
    show_move_notation: bool = False
    dramatic_brilliant: bool = True
    result: Literal["auto", "none", "white_resign", "black_resign", "draw"] = "auto"
    style_preset: Literal["classic", "modern_pop", "8bit", "avant"] = "classic"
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
    light_square: Hex | None = None
    dark_square: Hex | None = None
    accent: Hex | None = None

    @field_validator("move_labels", mode="before")
    @classmethod
    def blank_move_labels(cls, value):
        if not isinstance(value, dict):
            return value
        return {k: "none" if v is None or (isinstance(v, str) and not v.strip()) else v
                for k, v in value.items()}

    @field_validator("style_preset", mode="before")
    @classmethod
    def normalize_style_preset(cls, value):
        if isinstance(value, str):
            low = value.strip().lower()
            return _CHESS_PRESET_ALIASES.get(low, low)
        return value

    def resolved_style(self) -> dict:
        style = dict(CHESS_STYLE_PRESETS[self.style_preset])
        if self.light_square:
            style["light_square"] = self.light_square
        if self.dark_square:
            style["dark_square"] = self.dark_square
        if self.accent:
            style["accent"] = self.accent
            if self.style_preset == "classic":
                style["highlight_from"] = self.accent + "68"
                style["highlight_to"] = self.accent + "AA"
                style["prev_from"] = self.accent + "44"
                style["prev_to"] = self.accent + "70"
                style["card_border"] = self.accent + "88"
        return style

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


# 2 bảng màu cố định cho Trivia/Quiz (human editorial: không tím, không navy, không xanh lá alien).
QUIZ_MODES: dict[str, dict[str, str]] = {
    "dark": {
        "mode": "dark",
        "background": "#171614",
        "surface": "#23211E",
        "border": "#3A3631",
        "title": "#FFFFFF",
        "question": "#FFFFFF",
        "text": "#F5F2EC",
        "muted": "#ABA398",
        "accent": "#E0A443",
        "urgent": "#D94E3B",
        "correct_bg": "#E0A443",
        "correct_text": "#171614",
        "correct_check": "#171614",
        "badge_bg": "#322E29",
    },
    "light": {
        "mode": "light",
        "background": "#F6F5F2",
        "surface": "#FFFFFF",
        "border": "#DDD9D0",
        "title": "#121110",
        "question": "#121110",
        "text": "#1E1D1B",
        "muted": "#6E6A63",
        "accent": "#B5781E",
        "urgent": "#C1392B",
        "correct_bg": "#181715",
        "correct_text": "#FFFFFF",
        "correct_check": "#E5B352",
        "badge_bg": "#ECEAE4",
    },
}


class Quiz(Short):
    questions: list[Question] = Field(min_length=1, max_length=40)
    think_seconds: float = Field(default=5, ge=1, le=30)
    reveal_seconds: Seconds = 3
    theme_mode: Literal["dark", "light"] = "dark"

    def resolved_palette(self) -> dict[str, str]:
        return dict(QUIZ_MODES[self.theme_mode])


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


def load_piece_uris(piece_set: str) -> dict[str, str]:
    """Đọc 12 file SVG quân cờ cục bộ thành data-URI base64 để vẽ lên Canvas không bị taint trên file://."""
    if not piece_set or piece_set == "classic":
        return {}
    folder = BASE_DIR / "assets/chess/pieces" / piece_set
    uris: dict[str, str] = {}
    for code in ("wK", "wQ", "wR", "wB", "wN", "wP", "bK", "bQ", "bR", "bB", "bN", "bP"):
        svg_path = folder / f"{code}.svg"
        if not svg_path.is_file():
            raise ValueError(f"Thiếu tệp quân cờ {svg_path}.")
        b64 = base64.b64encode(svg_path.read_bytes()).decode("ascii")
        uris[code] = f"data:image/svg+xml;base64,{b64}"
    return uris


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
        else:
            players, site = await page.evaluate("() => [names, gameSite]")
            story_data["avatar_uris"], review["avatar_sources"] = await player_avatars(story, players, site)
            review.update(white=players["w"], black=players["b"])
            style = story.resolved_style()
            story_data["style"] = style
            story_data["piece_uris"] = load_piece_uris(style["piece_set"])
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
        default_group = CHESS_THEME_BGM_GROUP.get(story.style_preset, "chess") if isinstance(story, ChessReplay) else "trivia"
        work, video, track, credit, cmd = story_encoder(cfg, job_id, frames, effects, default_group=default_group)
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
