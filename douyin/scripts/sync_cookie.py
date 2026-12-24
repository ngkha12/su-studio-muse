"""Đồng bộ Cookie Douyin & cấu hình cổng 127.0.0.1:8080 vào bản Douyin API v4 chạy native."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import yaml

DOUYIN_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = DOUYIN_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from douyin.src.config import DouyinSettings  # noqa: E402


def patch_api_config(api_dir: Path, *, host: str = "127.0.0.1", port: int = 8080) -> bool:
    """Chuyển cấu hình API v4 sang cổng 127.0.0.1:8080 (không cần quyền root) và tắt PyWebIO cho nhẹ RAM."""
    cfg_path = api_dir / "config.yaml"
    if not cfg_path.exists():
        return False
    data = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        return False
    data.setdefault("API", {})["Host_IP"] = host
    data["API"]["Host_Port"] = int(port)
    data.setdefault("Web", {})["PyWebIO_Enable"] = False
    cfg_path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return True


def sync_cookie_to_v4(api_dir: Path, cookie: str) -> bool:
    """Ghi Cookie Douyin mới nhất vào crawlers/douyin/web/config.yaml của bản v4 native."""
    crawler_cfg = api_dir / "crawlers" / "douyin" / "web" / "config.yaml"
    if not crawler_cfg.exists() or not cookie.strip():
        return False
    data = yaml.safe_load(crawler_cfg.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        return False
    tm = data.setdefault("TokenManager", {})
    dy = tm.setdefault("douyin", {})
    headers = dy.setdefault("headers", {})
    headers["Cookie"] = cookie.strip()
    crawler_cfg.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return True


def main() -> int:
    settings = DouyinSettings()
    api_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else (settings.state_dir / "douyin_api_v4")
    patched = patch_api_config(api_dir)
    cookie = settings.resolve_cookie()
    synced = sync_cookie_to_v4(api_dir, cookie) if cookie else False
    print(
        json.dumps(
            {
                "api_dir": str(api_dir),
                "config_patched": patched,
                "cookie_synced": synced,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
