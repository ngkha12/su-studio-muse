"""Quản lý cấu hình YAML, biến môi trường và JSON override cho pipeline Douyin (TikHub-first)."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
import os
from pathlib import Path
import re
from typing import Any, Optional

from dotenv import load_dotenv
import yaml

DOUYIN_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = DOUYIN_DIR.parent
CONFIG_DIR = DOUYIN_DIR / "config"
WORKSPACE_DIR = DOUYIN_DIR / "workspace"
STATE_DIR = DOUYIN_DIR / "state"

# Nạp .env gốc của Su Studio trước, sau đó ghi đè bằng douyin/.env nếu có
if (REPO_ROOT / ".env").exists():
    load_dotenv(REPO_ROOT / ".env", override=False)
if (DOUYIN_DIR / ".env").exists():
    load_dotenv(DOUYIN_DIR / ".env", override=True)


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def parse_window_hours(raw: Any) -> int:
    """Chuẩn hóa nhãn khung thời gian ('1h', '24h', '72h', '168h', 'daily', 'weekly', 24...) sang số giờ TikHub."""
    if isinstance(raw, (int, float)):
        val = int(raw)
        if val in (1, 24, 72, 168):
            return val
        if val <= 6:
            return 1
        if val <= 36:
            return 24
        if val <= 96:
            return 72
        return 168
    s = str(raw or "24h").strip().lower()
    mapping = {
        "1": 1, "1h": 1, "hour": 1, "hourly": 1,
        "24": 24, "24h": 24, "1d": 24, "day": 24, "daily": 24,
        "72": 72, "72h": 72, "3d": 72,
        "168": 168, "168h": 168, "7d": 168, "week": 168, "weekly": 168,
    }
    if s in mapping:
        return mapping[s]
    digits = "".join(ch for ch in s if ch.isdigit())
    return parse_window_hours(int(digits)) if digits else 24


@dataclass
class DouyinSettings:
    """Thiết lập runtime cho toàn bộ pipeline Douyin (TikHub -> Supabase -> Telegram -> Pre-Dubbing)."""

    douyin_dir: Path = DOUYIN_DIR
    workspace_dir: Path = field(
        default_factory=lambda: Path(os.getenv("DOUYIN_WORKSPACE_DIR", str(WORKSPACE_DIR))).expanduser()
    )
    output_dir: Optional[Path] = field(
        default_factory=lambda: Path(os.getenv("DOUYIN_OUTPUT_DIR", "").strip()).expanduser()
        if os.getenv("DOUYIN_OUTPUT_DIR", "").strip()
        else None
    )
    state_dir: Path = STATE_DIR

    # Tầng 1: TikHub API (không cần nick Douyin, không cần Cookie, không cần Docker)
    tikhub_api_base: str = field(
        default_factory=lambda: os.getenv("TIKHUB_API_BASE", "https://api.tikhub.io").rstrip("/")
    )
    tikhub_api_key: str = field(default_factory=lambda: os.getenv("TIKHUB_API_KEY", "").strip())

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

    # Tầng duyệt nhanh & preview Telegram (dùng chung bot Su Studio)
    telegram_bot_token: str = field(default_factory=lambda: os.getenv("TELEGRAM_BOT_TOKEN", "").strip())
    telegram_chat_id: str = field(default_factory=lambda: os.getenv("TELEGRAM_CHAT_ID", "").strip())

    # Hook đánh thức Muse AI ngay khi Tầng 4 hoàn thành (tùy chọn)
    muse_trigger_cmd: str = field(default_factory=lambda: os.getenv("MUSE_TRIGGER_CMD", "").strip())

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

    # Cấu hình YAML mặc định (được deep-copy để JSON override không ảnh hưởng lẫn nhau)
    keywords_cfg: dict[str, Any] = field(default_factory=lambda: copy.deepcopy(_load_yaml(CONFIG_DIR / "keywords.yaml")))
    channels_cfg: dict[str, Any] = field(
        default_factory=lambda: copy.deepcopy(_load_yaml(CONFIG_DIR / "seed_channels.yaml"))
    )
    scoring_cfg: dict[str, Any] = field(default_factory=lambda: copy.deepcopy(_load_yaml(CONFIG_DIR / "scoring.yaml")))

    @property
    def done_dir(self) -> Path:
        """Thư mục đích mặc định lưu video thành phẩm (ưu tiên DOUYIN_OUTPUT_DIR nếu đã đặt trong .env)."""
        return self.output_dir if self.output_dir is not None else (self.workspace_dir / "done")

    @staticmethod
    def _sanitize_folder_name(raw: str, fallback: str = "Khác") -> str:
        cleaned = re.sub(r'[\\/:*?"<>|]+', " - ", str(raw or "")).strip(" .")
        cleaned = re.sub(r"\s+", " ", cleaned)
        return cleaned or fallback

    def match_channel_config(
        self,
        *,
        sec_user_id: Optional[str] = None,
        author_name: Optional[str] = None,
        source_query: Optional[str] = None,
    ) -> Optional[dict[str, Any]]:
        """Tìm kênh tương ứng trong seed_channels.yaml theo sec_user_id, tên kênh Trung/Việt hoặc query."""
        uid_q = str(sec_user_id or "").strip()
        name_q = str(author_name or "").strip().lower()
        src_q = str(source_query or "").strip()
        src_ql = src_q.lower()
        channels = list(self.channels_cfg.get("channels") or [])

        # Ưu tiên 1: Khớp chính xác sec_user_id
        for ch in channels:
            ch_uid = str(ch.get("sec_user_id") or "").strip()
            if ch_uid and (ch_uid == uid_q or ch_uid == src_q):
                return ch
        # Ưu tiên 2: Khớp tên kênh tiếng Trung / tiếng Việt / query
        for ch in channels:
            cands = {
                str(ch.get("name") or "").strip().lower(),
                str(ch.get("name_vi") or "").strip().lower(),
                str(ch.get("folder_name") or "").strip().lower(),
                str(ch.get("query") or "").strip().lower(),
            }
            cands.discard("")
            if (name_q and name_q in cands) or (src_ql and src_ql in cands):
                return ch
        # Ưu tiên 3: Khớp gần đúng (tên kênh đổi đuôi ngày livestream như 小李...)
        for ch in channels:
            ch_name = str(ch.get("name") or "").strip().lower()
            ch_q = str(ch.get("query") or "").strip().lower()
            if name_q and ((ch_name and (name_q in ch_name or ch_name in name_q)) or (ch_q and ch_q in name_q)):
                return ch
        return None

    def resolve_categorized_output_dir(
        self,
        *,
        base_dir: Optional[Path] = None,
        record: Optional[dict[str, Any]] = None,
        meta: Optional[dict[str, Any]] = None,
        is_test_slice: bool = False,
    ) -> tuple[Path, dict[str, Optional[str]]]:
        """Tự động định tuyến đường dẫn lưu video theo chuẩn `<base_dir>/<Kênh TikTok>/<Kênh Douyin>/`.

        - `food`     -> `Thèm Là Ăn/<channel>/`
        - `life_aff` -> `Xem Là Cuốn/<channel>/`
        - `pets`     -> `Xóm Bốn Chân/<channel>/`
        - Bản test (`--test-start`/`--test-duration`) đi vào `<base_dir>/_tests/` để giữ 3 thư mục đăng kênh sạch 100%!
        """
        root = Path(base_dir).expanduser() if base_dir is not None else self.done_dir
        if is_test_slice:
            return root / "_tests", {"cluster": None, "category_folder": "_tests", "channel_folder": None}

        rec = record or {}
        mt = meta or {}
        ch = self.match_channel_config(
            sec_user_id=rec.get("author_sec_uid") or mt.get("author_sec_uid"),
            author_name=rec.get("author_name") or mt.get("author_name"),
            source_query=rec.get("source_query") or mt.get("source_query"),
        )
        clusters = self.channels_cfg.get("clusters") or {}
        if ch:
            cluster_id = str(ch.get("cluster") or "").strip()
            cl_cfg = clusters.get(cluster_id) if isinstance(clusters.get(cluster_id), dict) else {}
            cat_folder = self._sanitize_folder_name(
                str(cl_cfg.get("folder_name") or cl_cfg.get("tiktok_channel") or cl_cfg.get("label") or cluster_id or "Khác")
            )
            ch_folder = self._sanitize_folder_name(
                str(ch.get("folder_name") or ch.get("name_vi") or ch.get("name") or "Khác")
            )
            return root / cat_folder / ch_folder, {
                "cluster": cluster_id,
                "category_folder": cat_folder,
                "channel_folder": ch_folder,
            }

        fallback_author = self._sanitize_folder_name(
            str(rec.get("author_name") or mt.get("author_name") or "Chưa phân loại")
        )
        return root / "Khác" / fallback_author, {
            "cluster": None,
            "category_folder": "Khác",
            "channel_folder": fallback_author,
        }

    def ensure_output_tree(self, base_dir: Optional[Path] = None) -> list[str]:
        """Khởi tạo sẵn cây thư mục 3 kênh TikTok + 15 subfolder kênh Douyin trên local storage."""
        root = Path(base_dir).expanduser() if base_dir is not None else self.done_dir
        clusters = self.channels_cfg.get("clusters") or {}
        created: list[str] = []
        for ch in self.channels_cfg.get("channels") or []:
            if not ch.get("active", True):
                continue
            cluster_id = str(ch.get("cluster") or "").strip()
            cl_cfg = clusters.get(cluster_id) if isinstance(clusters.get(cluster_id), dict) else {}
            cat_folder = self._sanitize_folder_name(
                str(cl_cfg.get("folder_name") or cl_cfg.get("tiktok_channel") or cl_cfg.get("label") or cluster_id)
            )
            ch_folder = self._sanitize_folder_name(
                str(ch.get("folder_name") or ch.get("name_vi") or ch.get("name") or "")
            )
            p = root / cat_folder / ch_folder
            p.mkdir(parents=True, exist_ok=True)
            created.append(str(p))
        return created

    def ensure_dirs(self) -> None:
        """Tạo sẵn các thư mục làm việc cục bộ."""
        for d in (
            self.workspace_dir,
            self.workspace_dir / "inbox",
            self.workspace_dir / "ready_for_dub",
            self.workspace_dir / "done",
            self.done_dir,
            self.workspace_dir / "reports",
            self.state_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)

    @property
    def has_supabase_creds(self) -> bool:
        has_auth = bool(self.muse_connector_key) or bool(self.muse_email and self.muse_password)
        return bool(self.supabase_url and self.supabase_publishable_key and has_auth)

    @property
    def daily_max_requests(self) -> int:
        return int((self.scoring_cfg.get("budget") or {}).get("daily_max_requests", 25))

    def apply_json_overrides(self, overrides: dict[str, Any]) -> None:
        """Cho phép Muse AI ghi đè linh hoạt mọi tham số qua --config-json hoặc --config-file."""
        if not isinstance(overrides, dict):
            return

        tk = self.keywords_cfg.setdefault("tikhub", {})
        sc_weights = self.scoring_cfg.setdefault("weights", {})
        sc_comp = self.scoring_cfg.setdefault("composite_weights", {})
        sc_thresh = self.scoring_cfg.setdefault("thresholds", {})
        sc_short = self.scoring_cfg.setdefault("shortlist", {})
        sc_budget = self.scoring_cfg.setdefault("budget", {})

        # Nhóm preset series (ví dụ {"preset": "extreme_clean"} hoặc {"preset": "street_food_stall"})
        preset_name = str(overrides.get("preset") or "").strip()
        if preset_name:
            preset_cfg = (self.keywords_cfg.get("presets") or {}).get(preset_name)
            if isinstance(preset_cfg, dict):
                if isinstance(preset_cfg.get("tags"), list):
                    tk["tags"] = copy.deepcopy(preset_cfg["tags"])
                if isinstance(preset_cfg.get("search_keywords"), list):
                    tk["search_keywords"] = list(preset_cfg["search_keywords"])
                for pkey in ("keyword", "filter_duration", "sort_type", "publish_time"):
                    if pkey in preset_cfg:
                        tk[pkey] = str(preset_cfg[pkey] or "").strip()
                if preset_cfg.get("niche"):
                    self.keywords_cfg["default_niche"] = str(preset_cfg["niche"]).strip()

        # Nhóm TikHub Search & Billboard
        if "page_size" in overrides and overrides["page_size"] is not None:
            tk["page_size"] = max(1, min(50, int(overrides["page_size"])))
        if "keyword" in overrides and overrides["keyword"] is not None:
            tk["keyword"] = str(overrides["keyword"]).strip()
        if "search_keywords" in overrides and isinstance(overrides["search_keywords"], list):
            tk["search_keywords"] = [str(k).strip() for k in overrides["search_keywords"] if str(k).strip()]
        if "filter_duration" in overrides and overrides["filter_duration"] is not None:
            tk["filter_duration"] = str(overrides["filter_duration"]).strip()
        if "sort_type" in overrides and overrides["sort_type"] is not None:
            tk["sort_type"] = str(overrides["sort_type"]).strip()
        if "publish_time" in overrides and overrides["publish_time"] is not None:
            tk["publish_time"] = str(overrides["publish_time"]).strip()
        if "tags" in overrides and isinstance(overrides["tags"], list):
            tk["tags"] = overrides["tags"]
        if "preferred_tag_names" in overrides and isinstance(overrides["preferred_tag_names"], list):
            tk["preferred_tag_names"] = [str(x).strip() for x in overrides["preferred_tag_names"] if str(x).strip()]
        if "niche" in overrides and overrides["niche"]:
            self.keywords_cfg["default_niche"] = str(overrides["niche"]).strip()

        # Nhóm trọng số thuật toán
        if isinstance(overrides.get("weights"), dict):
            for k, v in overrides["weights"].items():
                if v is not None:
                    sc_weights[k] = float(v)
        if isinstance(overrides.get("composite_weights"), dict):
            for k, v in overrides["composite_weights"].items():
                if v is not None:
                    sc_comp[k] = float(v)

        # Nhóm bộ lọc (hỗ trợ tường minh null = không giới hạn cho max_duration_sec / max_video_age_hours)
        for key in (
            "min_digg_count",
            "min_duration_sec",
            "max_duration_sec",
            "require_duration",
            "max_video_age_hours",
            "low_fan_ratio_min",
            "low_fan_ratio_highlight",
            "deep_engage_highlight",
            "breakout_multiplier",
            "exclude_title_keywords",
        ):
            if key in overrides:
                sc_thresh[key] = overrides[key]

        # Nhóm shortlist & hiển thị Telegram
        if "top_n" in overrides and overrides["top_n"] is not None:
            sc_short["top_n"] = max(1, int(overrides["top_n"]))
        if "only_current_batch" in overrides and overrides["only_current_batch"] is not None:
            sc_short["only_current_batch"] = bool(overrides["only_current_batch"])
        if "preview_mode" in overrides and overrides["preview_mode"] in ("video", "card", "text"):
            sc_short["preview_mode"] = overrides["preview_mode"]
        if "translate_titles" in overrides and overrides["translate_titles"] is not None:
            sc_short["translate_titles"] = bool(overrides["translate_titles"])
        if "translate_all_crawled" in overrides and overrides["translate_all_crawled"] is not None:
            sc_short["translate_all_crawled"] = bool(overrides["translate_all_crawled"])
        if "lazy_download_after_approval" in overrides and overrides["lazy_download_after_approval"] is not None:
            sc_short["lazy_download_after_approval"] = bool(overrides["lazy_download_after_approval"])

        # Nhóm ngân sách TikHub
        if "daily_max_requests" in overrides and overrides["daily_max_requests"] is not None:
            sc_budget["daily_max_requests"] = max(1, int(overrides["daily_max_requests"]))
