"""Quản lý cấu hình YAML và biến môi trường cho pipeline Douyin."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
import yaml

DOUYIN_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = DOUYIN_DIR.parent
CONFIG_DIR = DOUYIN_DIR / "config"
WORKSPACE_DIR = DOUYIN_DIR / "workspace"
STATE_DIR = DOUYIN_DIR / "state"

# Nạp .env ở thư mục gốc Su Studio trước, sau đó ghi đè bằng douyin/.env nếu có
if (REPO_ROOT / ".env").exists():
    load_dotenv(REPO_ROOT / ".env", override=False)
if (DOUYIN_DIR / ".env").exists():
    load_dotenv(DOUYIN_DIR / ".env", override=True)


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


@dataclass
class DouyinSettings:
    """Thiết lập runtime cho toàn bộ pipeline Douyin."""

    douyin_dir: Path = DOUYIN_DIR
    workspace_dir: Path = WORKSPACE_DIR
    state_dir: Path = STATE_DIR

    # Tầng 1: Self-hosted Douyin_TikTok_Download_API (v4 cổng 8080 hoặc v5 cổng 8000 + X-API-Key)
    douyin_api_base: str = field(
        default_factory=lambda: os.getenv("DOUYIN_API_BASE", "http://127.0.0.1:8080").rstrip("/")
    )
    douyin_api_key: str = field(default_factory=lambda: os.getenv("DOUYIN_API_KEY", "").strip())
    douyin_cookie: str = field(default_factory=lambda: os.getenv("DOUYIN_COOKIE", "").strip())
    douyin_cookie_file: Path = field(
        default_factory=lambda: Path(
            os.getenv("DOUYIN_COOKIE_FILE", str(STATE_DIR / "douyin_cookie.txt"))
        )
    )
    douyin_storage_state: Path = field(
        default_factory=lambda: Path(
            os.getenv("DOUYIN_STORAGE_STATE", str(STATE_DIR / "douyin_state.json"))
        )
    )

    # Tầng 2: Supabase (tái sử dụng đúng chuẩn auth của Su Studio Muse)
    store_backend: str = field(default_factory=lambda: os.getenv("DOUYIN_STORE", "auto").lower())
    supabase_url: str = field(default_factory=lambda: os.getenv("SUPABASE_URL", "").strip().rstrip("/"))
    supabase_publishable_key: str = field(
        default_factory=lambda: os.getenv("SUPABASE_PUBLISHABLE_KEY", "").strip()
    )
    muse_connector_key: str = field(default_factory=lambda: os.getenv("MUSE_CONNECTOR_KEY", "").strip())
    muse_email: str = field(default_factory=lambda: os.getenv("MUSE_EMAIL", "").strip())
    muse_password: str = field(default_factory=lambda: os.getenv("MUSE_PASSWORD", "").strip())
    sqlite_path: Path = field(
        default_factory=lambda: Path(
            os.getenv("DOUYIN_SQLITE_PATH", str(STATE_DIR / "douyin_local.sqlite3"))
        )
    )

    # Tầng duyệt nhanh & cảnh báo Telegram
    telegram_bot_token: str = field(default_factory=lambda: os.getenv("TELEGRAM_BOT_TOKEN", "").strip())
    telegram_chat_id: str = field(default_factory=lambda: os.getenv("TELEGRAM_CHAT_ID", "").strip())

    # Tầng 4: Pre-Dubbing 0đ (Groq Whisper free + Gemini free + Demucs/Edge-TTS)
    groq_api_key: str = field(default_factory=lambda: os.getenv("GROQ_API_KEY", "").strip())
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip())
    gemini_model: str = field(
        default_factory=lambda: os.getenv("DOUYIN_GEMINI_MODEL", "gemini-2.5-flash").strip()
    )
    edge_tts_voice: str = field(
        default_factory=lambda: os.getenv("DOUYIN_EDGE_VOICE", "vi-VN-NamMinhNeural").strip()
    )
    enable_demucs: bool = field(
        default_factory=lambda: os.getenv("DOUYIN_ENABLE_DEMUCS", "true").lower()
        not in {"0", "false", "no", "off"}
    )

    # Cấu hình YAML
    keywords_cfg: dict[str, Any] = field(default_factory=lambda: _load_yaml(CONFIG_DIR / "keywords.yaml"))
    channels_cfg: dict[str, Any] = field(
        default_factory=lambda: _load_yaml(CONFIG_DIR / "seed_channels.yaml")
    )
    scoring_cfg: dict[str, Any] = field(default_factory=lambda: _load_yaml(CONFIG_DIR / "scoring.yaml"))

    def ensure_dirs(self) -> None:
        """Tạo sẵn các thư mục làm việc cục bộ trên VM."""
        for d in (
            self.workspace_dir,
            self.workspace_dir / "inbox",
            self.workspace_dir / "ready_for_dub",
            self.workspace_dir / "done",
            self.workspace_dir / "reports",
            self.state_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)

    @property
    def has_supabase_creds(self) -> bool:
        has_auth = bool(self.muse_connector_key) or bool(self.muse_email and self.muse_password)
        return bool(self.supabase_url and self.supabase_publishable_key and has_auth)

    def resolve_cookie(self) -> str:
        """Đọc chuỗi Cookie Douyin theo thứ tự ưu tiên: env -> cookie file -> Playwright storage_state."""
        if self.douyin_cookie:
            return self.douyin_cookie
        if self.douyin_cookie_file.exists():
            raw = self.douyin_cookie_file.read_text(encoding="utf-8").strip()
            if raw:
                return raw
        if self.douyin_storage_state.exists():
            import json

            try:
                state = json.loads(self.douyin_storage_state.read_text(encoding="utf-8"))
                cookies = state.get("cookies") or []
                pairs = [
                    f"{c['name']}={c['value']}"
                    for c in cookies
                    if isinstance(c, dict)
                    and "douyin.com" in str(c.get("domain", ""))
                    and c.get("name")
                ]
                if pairs:
                    return "; ".join(pairs)
            except Exception:
                pass
        return ""
