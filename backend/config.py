"""Cấu hình trung tâm cho Su Studio (Máy render thuần túy cho Muse AI)."""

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
BGM_DIR = ASSETS_DIR / "bgm"
FONTS_DIR = ASSETS_DIR / "fonts"

STORAGE_DIR = BASE_DIR / "storage"
AUTH_DIR = STORAGE_DIR / "auth"
THREADS_STATE_FILE = AUTH_DIR / "threads_state.json"
JOBS_DIR = STORAGE_DIR / "jobs"
OUTPUTS_DIR = STORAGE_DIR / "outputs"
FRONTEND_DIST_DIR = BASE_DIR / "frontend" / "dist"

# Danh mục video nền khung cảnh Việt Nam sắc nét 9:16
BACKGROUND_CATEGORIES: dict[str, str] = {
    "saigon_street": "Đường Phố Sài Gòn",
    "hanoi_street": "Đường Phố Hà Nội",
    "vn_nature": "Thiên Nhiên Việt Nam",
}

# 10 nhãn biểu cảm chuẩn để Muse AI gắn cho từng thẻ và ánh xạ kho SFX biểu cảm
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

# Bảng chuyển biểu cảm dự phòng khi tìm SFX trong kho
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

# Ánh xạ từ khóa tìm kiếm video khung cảnh Việt Nam gợi ý
BACKGROUND_SEARCH_QUERIES: dict[str, str] = {
    "saigon_street": "Saigon Ho Chi Minh city night street walk 4K vertical no copyright",
    "hanoi_street": "Hanoi Old Quarter Hoan Kiem street walk 4K vertical no copyright",
    "vn_nature": "Vietnam nature Ha Long Bay Ninh Binh Sapa 4K drone no copyright",
}

# Định dạng tập tin hỗ trợ
VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv", ".m4v"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".ogg", ".aac"}


def ensure_directories() -> None:
    """Đảm bảo toàn bộ thư mục cần thiết đều tồn tại."""
    dirs = [
        ASSETS_DIR / "videos",
        BACKGROUNDS_DIR,
        SFX_TRANSITIONS_DIR,
        SFX_MEMES_DIR,
        BGM_DIR,
        AUTH_DIR,
        JOBS_DIR,
        OUTPUTS_DIR,
    ]
    for cat in BACKGROUND_CATEGORIES:
        dirs.append(BACKGROUNDS_DIR / cat)
    for d in dirs:
        d.mkdir(parents=True, exist_ok=True)

    # Hỗ trợ nạp session cookie Threads từ biến môi trường / GitHub Secret khi chạy trên Cloud CI
    threads_state_env = os.getenv("THREADS_STATE_JSON", "").strip()
    if threads_state_env and not THREADS_STATE_FILE.exists():
        try:
            parsed_state = json.loads(threads_state_env)
            if isinstance(parsed_state, dict) and isinstance(parsed_state.get("cookies"), list):
                THREADS_STATE_FILE.write_text(threads_state_env, encoding="utf-8")
        except Exception:
            pass
