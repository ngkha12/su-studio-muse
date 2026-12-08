"""Cấu hình trung tâm cho Su Studio."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
from dotenv import load_dotenv

# Thư mục gốc của dự án
BASE_DIR = Path(__file__).resolve().parent.parent

# Nạp biến môi trường từ .env
load_dotenv(BASE_DIR / ".env")

# Cấu hình Gemini API
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
GEMINI_TTS_MODEL: str = os.getenv("GEMINI_TTS_MODEL", "gemini-2.5-flash-preview-tts").strip()

# Cấu hình Telegram Bot thông báo & gửi video
TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID: str = os.getenv("TELEGRAM_CHAT_ID", "").strip()

# Cấu hình máy chủ FastAPI
HOST: str = os.getenv("HOST", "127.0.0.1").strip()
PORT: int = int(os.getenv("PORT", "8000"))

# Đường dẫn công cụ CLI trên máy (ưu tiên công cụ trong PATH để chạy tốt trên cả macOS & Linux CI)
_VENV_YTDLP = BASE_DIR / ".venv" / "bin" / "yt-dlp"
FFMPEG_BIN: str = os.getenv("FFMPEG_BIN") or shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
FFPROBE_BIN: str = os.getenv("FFPROBE_BIN") or shutil.which("ffprobe") or "/opt/homebrew/bin/ffprobe"
YTDLP_BIN: str = (
    os.getenv("YTDLP_BIN")
    or (str(_VENV_YTDLP) if _VENV_YTDLP.exists() else None)
    or shutil.which("yt-dlp")
    or "/opt/homebrew/bin/yt-dlp"
)

# Đường dẫn thư mục tài nguyên & lưu trữ
ASSETS_DIR = BASE_DIR / "assets"
BACKGROUNDS_DIR = ASSETS_DIR / "backgrounds"
SFX_DIR = ASSETS_DIR / "sfx"
SFX_TRANSITIONS_DIR = SFX_DIR / "transitions"
SFX_MEMES_DIR = SFX_DIR / "memes"
MEMES_DIR = ASSETS_DIR / "memes"
BGM_DIR = ASSETS_DIR / "bgm"

STORAGE_DIR = BASE_DIR / "storage"
AUTH_DIR = STORAGE_DIR / "auth"
THREADS_STATE_FILE = AUTH_DIR / "threads_state.json"
JOBS_DIR = STORAGE_DIR / "jobs"
UNTAGGED_MEMES_DIR = JOBS_DIR / "untagged_memes"
OUTPUTS_DIR = STORAGE_DIR / "outputs"
FRONTEND_DIST_DIR = BASE_DIR / "frontend" / "dist"

# Danh mục video nền
BACKGROUND_CATEGORIES: dict[str, str] = {
    "subway": "Subway Surfers",
    "minecraft": "Minecraft Parkour",
    "slime": "Slime ASMR",
    "carpet": "Dọn Thảm ASMR",
}

# 10 nhãn biểu cảm chuẩn để Gemini phân loại từng câu và map kho meme/SFX
EMOTIONS: list[str] = [
    "laugh",
    "happy",
    "sad",
    "confused",
    "angry",
    "shock",
    "sarcasm",
    "cringe",
    "approve",
    "fear",
]

EMOTION_LABELS_VI: dict[str, str] = {
    "laugh": "Hài Hước / Cười Xỉu",
    "happy": "Vui Vẻ / Phấn Khích",
    "sad": "Buồn / Đồng Cảm",
    "confused": "Khó Hiểu / Lú Lẫn",
    "angry": "Tức Giận / Cay Cú",
    "shock": "Bất Ngờ / Quay Xe",
    "sarcasm": "Cà Khịa / Mỉa Mai",
    "cringe": "Quê Độ / Sượng Trân",
    "approve": "Quá Chuẩn / Uy Tín",
    "fear": "Hoảng Sợ / Toang Rồi",
}

# Bảng chuyển biểu cảm dự phòng nếu thư mục chính tạm thiếu clip chưa lặp
EMOTION_FALLBACKS: dict[str, list[str]] = {
    "laugh": ["happy", "sarcasm", "approve", "shock"],
    "happy": ["laugh", "approve", "shock"],
    "sad": ["cringe", "fear", "confused"],
    "confused": ["shock", "cringe", "sarcasm"],
    "angry": ["shock", "sarcasm", "fear", "cringe"],
    "shock": ["confused", "fear", "angry", "laugh"],
    "sarcasm": ["cringe", "laugh", "confused"],
    "cringe": ["sarcasm", "confused", "sad"],
    "approve": ["happy", "laugh", "shock"],
    "fear": ["shock", "sad", "angry", "confused"],
}

# Ánh xạ từ khóa tìm kiếm YouTube không bản quyền gợi ý cho người dùng
BACKGROUND_SEARCH_QUERIES: dict[str, str] = {
    "subway": "Subway Surfers 4K 60fps no commentary free to use",
    "minecraft": "Minecraft Parkour gameplay no copyright vertical 4K",
    "slime": "Slime ASMR satisfying no talking compilation",
    "carpet": "Carpet cleaning ASMR satisfying no talking",
}

# Định dạng tập tin hỗ trợ
VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv", ".m4v"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".ogg", ".aac"}


def ensure_directories() -> None:
    """Đảm bảo toàn bộ thư mục cần thiết đều tồn tại."""
    dirs = [
        BACKGROUNDS_DIR,
        SFX_TRANSITIONS_DIR,
        SFX_MEMES_DIR,
        MEMES_DIR,
        BGM_DIR,
        AUTH_DIR,
        JOBS_DIR,
        UNTAGGED_MEMES_DIR,
        OUTPUTS_DIR,
    ]
    for cat in BACKGROUND_CATEGORIES:
        dirs.append(BACKGROUNDS_DIR / cat)
    for emo in EMOTIONS:
        dirs.append(MEMES_DIR / emo)
    for d in dirs:
        d.mkdir(parents=True, exist_ok=True)

    # Hỗ trợ nạp session cookie Threads từ biến môi trường / GitHub Secret nếu chạy trên Cloud CI
    threads_state_env = os.getenv("THREADS_STATE_JSON", "").strip()
    if threads_state_env and not THREADS_STATE_FILE.exists():
        try:
            parsed_state = json.loads(threads_state_env)
            if isinstance(parsed_state, dict) and isinstance(parsed_state.get("cookies"), list):
                THREADS_STATE_FILE.write_text(threads_state_env, encoding="utf-8")
        except Exception:
            pass
