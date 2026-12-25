"""Tầng 1 & 3: TikHub Douyin Billboard Client (không cần nick/Cookie/Docker) + Trần bảo vệ ngân sách + Tải MP4 sạch."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import subprocess
from typing import Any, Optional

import httpx

from .config import DouyinSettings, parse_window_hours

VN_TZ = timezone(timedelta(hours=7))

CDN_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Referer": "https://www.douyin.com/",
}


class BudgetExceededError(RuntimeError):
    """Ném ra khi đạt trần request TikHub trong ngày để chống đốt ví."""


def _to_int(val: Any, default: int = 0) -> int:
    try:
        return max(0, int(float(val)))
    except (TypeError, ValueError):
        return default


def _parse_publish_time(raw: Any) -> Optional[str]:
    if raw is None or raw == "":
        return None
    if isinstance(raw, (int, float)) and raw > 1_000_000_000:
        ts = raw / 1000.0 if raw > 10_000_000_000 else float(raw)
        return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
    text = str(raw).strip()
    if text.isdigit():
        return _parse_publish_time(int(text))
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    except ValueError:
        return None


def _extract_hashtags(title: str, raw_tags: Any = None) -> list[str]:
    tags: list[str] = []
    if isinstance(raw_tags, list):
        for item in raw_tags:
            if isinstance(item, dict):
                name = str(
                    item.get("hashtag_name") or item.get("name") or item.get("tag_name") or ""
                ).strip()
            else:
                name = str(item).strip()
            if name and name not in tags:
                tags.append(name.lstrip("#"))
    for match in re.findall(r"#([^\s#@]+)", title or ""):
        clean = match.strip()
        if clean and clean not in tags:
            tags.append(clean)
    return tags[:20]


def normalize_aweme_item(
    raw: dict[str, Any],
    *,
    niche: str = "all",
    source_kind: str = "hot_board",
    source_query: str = "",
) -> Optional[dict[str, Any]]:
    """Chuẩn hóa mọi dạng payload từ TikHub (Billboard Low-Fan, Rising, App v3, Web) về schema douyin_videos."""
    item = raw.get("aweme_info") if isinstance(raw.get("aweme_info"), dict) else raw
    if isinstance(item.get("aweme_detail"), dict):
        item = item["aweme_detail"]

    aweme_id = str(item.get("aweme_id") or item.get("item_id") or item.get("id") or "").strip()
    if not aweme_id.isdigit() or aweme_id.startswith("0"):
        return None

    stats = item.get("statistics") or item.get("stats") or {}
    author = item.get("author") or {}
    video_obj = item.get("video") or {}
    music = item.get("music") or {}

    title = str(
        item.get("desc") or item.get("item_title") or item.get("title") or ""
    ).strip()

    raw_duration = video_obj.get("duration") or item.get("duration") or item.get("item_duration")
    duration_sec: Optional[int] = None
    if raw_duration is not None and raw_duration != "":
        dur_num = _to_int(raw_duration, 0)
        if dur_num > 1000:
            dur_num = max(1, round(dur_num / 1000))
        duration_sec = dur_num if dur_num > 0 else None

    # Tìm URL tải không watermark (ưu tiên bản play sạch)
    download_url: Optional[str] = None
    for key in ("play_addr", "play_addr_h264", "download_addr"):
        addr = video_obj.get(key)
        if isinstance(addr, dict):
            url_list = addr.get("url_list") or []
            if url_list:
                download_url = str(url_list[0]).replace("playwm", "play")
                break
    if not download_url:
        for direct_key in ("video_url", "play_url", "download_url"):
            val = item.get(direct_key)
            if isinstance(val, str) and val.startswith("http"):
                download_url = val.strip().replace("playwm", "play")
                break

    cover_url: Optional[str] = None
    for ckey in ("origin_cover", "cover", "dynamic_cover"):
        cobj = video_obj.get(ckey)
        if isinstance(cobj, dict) and cobj.get("url_list"):
            cover_url = str(cobj["url_list"][0])
            break
    if not cover_url:
        for direct_cover in ("item_cover_url", "cover_url", "cover_img"):
            val = item.get(direct_cover)
            if isinstance(val, str) and val.startswith("http"):
                cover_url = val.strip()
                break

    share_url = str(item.get("share_url") or item.get("item_url") or "").strip()
    if not share_url.startswith("http"):
        share_url = f"https://www.douyin.com/video/{aweme_id}"

    author_name = str(
        author.get("nickname")
        or author.get("unique_id")
        or item.get("nick_name")
        or item.get("author_name")
        or ""
    ).strip() or None

    author_followers = _to_int(
        author.get("follower_count")
        or author.get("mplatform_followers_count")
        or item.get("fans_cnt")
        or item.get("follower_count")
        or item.get("author_followers"),
        0,
    )

    digg = _to_int(stats.get("digg_count") or item.get("digg_count") or item.get("like_cnt"), 0)
    comment = _to_int(stats.get("comment_count") or item.get("comment_count") or item.get("comment_cnt"), 0)
    collect = _to_int(
        stats.get("collect_count")
        or item.get("collect_count")
        or item.get("collect_cnt")
        or item.get("favorite_cnt"),
        0,
    )
    share = _to_int(stats.get("share_count") or item.get("share_count") or item.get("share_cnt"), 0)
    play = _to_int(stats.get("play_count") or item.get("play_count") or item.get("play_cnt"), 0)

    return {
        "aweme_id": aweme_id,
        "niche": niche,
        "source_kind": source_kind,
        "source_query": source_query or None,
        "author_sec_uid": str(author.get("sec_uid") or item.get("sec_uid") or "").strip() or None,
        "author_name": author_name,
        "author_followers": author_followers,
        "title": title,
        "hashtags": _extract_hashtags(title, item.get("text_extra") or item.get("hashtags") or item.get("tags")),
        "music_title": str(music.get("title") or item.get("music_title") or "").strip() or None,
        "duration_seconds": duration_sec,
        "published_at": _parse_publish_time(
            item.get("create_time") or item.get("publish_time") or item.get("published_at")
        ),
        "share_url": share_url,
        "cover_url": cover_url,
        "download_url": download_url,
        "latest_digg_count": digg,
        "latest_comment_count": comment,
        "latest_collect_count": collect,
        "latest_share_count": share,
        "latest_play_count": play,
    }


class RequestBudgetGuard:
    """Bộ đếm & khóa trần số request TikHub thành công theo từng ngày (giờ VN UTC+7)."""

    def __init__(self, state_path: Path, daily_max: int) -> None:
        self.state_path = state_path
        self.daily_max = max(1, int(daily_max))

    def _today_key(self) -> str:
        return datetime.now(VN_TZ).strftime("%Y-%m-%d")

    def _load(self) -> dict[str, Any]:
        today = self._today_key()
        if self.state_path.exists():
            try:
                data = json.loads(self.state_path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data.get("date") == today:
                    return data
            except Exception:
                pass
        return {"date": today, "used": 0, "history": []}

    def _save(self, data: dict[str, Any]) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def status(self) -> dict[str, Any]:
        data = self._load()
        used = int(data.get("used", 0))
        return {
            "date": data["date"],
            "used": used,
            "daily_max": self.daily_max,
            "remaining": max(0, self.daily_max - used),
        }

    def ensure_available(self, cost: int = 1) -> None:
        st = self.status()
        if st["used"] + cost > self.daily_max:
            raise BudgetExceededError(
                f"Đã chạm trần ngân sách TikHub trong ngày {st['date']}: "
                f"{st['used']}/{self.daily_max} request. "
                "Tăng budget.daily_max_requests (hoặc truyền --config-json) nếu muốn gọi thêm."
            )

    def record(self, endpoint: str, *, cost: int = 1) -> dict[str, Any]:
        data = self._load()
        data["used"] = int(data.get("used", 0)) + cost
        hist = list(data.get("history") or [])
        hist.append({"at": datetime.now(VN_TZ).isoformat(), "endpoint": endpoint, "cost": cost})
        data["history"] = hist[-100:]
        self._save(data)
        return self.status()


class TikHubClient:
    """Client TikHub Douyin Billboard + Video Downloader (tối ưu chi phí request)."""

    def __init__(self, settings: DouyinSettings) -> None:
        self.settings = settings
        self.base_url = settings.tikhub_api_base
        self.api_key = settings.tikhub_api_key
        self.budget = RequestBudgetGuard(
            settings.state_dir / "tikhub_budget.json",
            daily_max=settings.daily_max_requests,
        )

    def _auth_headers(self) -> dict[str, str]:
        if not self.api_key:
            raise ValueError(
                "Thiếu TIKHUB_API_KEY trong .env / vault của Muse AI. "
                "Lấy key tại https://tikhub.io rồi điền TIKHUB_API_KEY=..."
            )
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
        }

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        params: Optional[dict[str, Any]] = None,
        json_body: Optional[dict[str, Any]] = None,
        billable: bool = True,
    ) -> dict[str, Any]:
        if billable:
            self.budget.ensure_available(1)
        url = f"{self.base_url}{path}"
        with httpx.Client(timeout=35.0, follow_redirects=True) as client:
            resp = client.request(
                method,
                url,
                headers=self._auth_headers(),
                params=params,
                json=json_body,
            )
            resp.raise_for_status()
            payload = resp.json()
        if billable:
            self.budget.record(path, cost=1)
        return payload if isinstance(payload, dict) else {"data": payload}

    def check_health(self) -> dict[str, Any]:
        """Kiểm tra TIKHUB_API_KEY, số dư ví (nếu endpoint hỗ trợ) và ngân sách request hôm nay (0đ)."""
        out: dict[str, Any] = {
            "provider": "tikhub",
            "api_base": self.base_url,
            "api_key_present": bool(self.api_key),
            "budget": self.budget.status(),
            "user_info": None,
            "ok": False,
        }
        if not self.api_key:
            out["detail"] = "Chưa cấu hình TIKHUB_API_KEY."
            return out
        try:
            info = self._request_json(
                "GET",
                "/api/v1/tikhub/user/get_user_info",
                billable=False,
            )
            data = info.get("data") if isinstance(info.get("data"), dict) else info
            out["user_info"] = {
                "email": data.get("email"),
                "balance": data.get("balance"),
                "free_credit": data.get("free_credit"),
            }
            out["ok"] = True
            out["detail"] = "Kết nối TikHub OK — không cần nick Douyin hay Cookie."
        except Exception as exc:
            out["detail"] = f"Không kiểm tra được get_user_info: {exc}"
        return out

    def fetch_content_tags(self) -> list[dict[str, Any]]:
        """Lấy danh sách mã ngách (tags) của Douyin Billboard để cấu hình lọc theo ngành hàng."""
        payload = self._request_json("GET", "/api/v1/douyin/billboard/fetch_content_tag")
        return self._extract_items(payload)

    def fetch_low_fan_billboard(
        self,
        *,
        date_window: Any = 24,
        page: int = 1,
        page_size: int = 20,
        keyword: str = "",
        tags: Optional[list[Any]] = None,
        niche: str = "all",
    ) -> list[dict[str, Any]]:
        """Kéo Bảng Low-Fan Viral (低粉爆款榜) chuẩn thuật toán theo khung 1h / 24h / 72h / 168h."""
        hours = parse_window_hours(date_window)
        body: dict[str, Any] = {
            "page": max(1, int(page)),
            "page_size": max(1, min(50, int(page_size))),
            "date_window": hours,
            "keyword": keyword or "",
            "tags": tags or [],
        }
        payload = self._request_json(
            "POST",
            "/api/v1/douyin/billboard/fetch_hot_total_low_fan_list",
            json_body=body,
        )
        raw_items = self._extract_items(payload)
        out: list[dict[str, Any]] = []
        for raw in raw_items:
            norm = normalize_aweme_item(
                raw,
                niche=niche,
                source_kind="hot_board",
                source_query=f"low_fan:{hours}h:{keyword or 'all'}",
            )
            if norm:
                out.append(norm)
        return out

    def fetch_rising_hot(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        niche: str = "all",
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Kéo Bảng Rising Hot (上升热点榜) — trả về cả hot_terms và các video đính kèm (nếu có)."""
        payload = self._request_json(
            "GET",
            "/api/v1/douyin/billboard/fetch_hot_rise_list",
            params={"page": max(1, int(page)), "page_size": max(1, min(50, int(page_size)))},
        )
        raw_items = self._extract_items(payload)
        hot_terms: list[dict[str, Any]] = []
        videos: list[dict[str, Any]] = []

        for idx, item in enumerate(raw_items):
            word = str(item.get("word") or item.get("sentence") or item.get("title") or "").strip()
            if word:
                hot_terms.append(
                    {
                        "board": "rising",
                        "rank_pos": _to_int(item.get("position") or item.get("rank"), idx + 1) or (idx + 1),
                        "word": word,
                        "hot_value": _to_int(item.get("hot_value") or item.get("score") or item.get("hot_score"), 0),
                        "label": str(item.get("label") or item.get("word_type") or "").strip() or None,
                        "sentence_id": str(item.get("sentence_id") or "").strip() or None,
                    }
                )
            norm = normalize_aweme_item(
                item, niche=niche, source_kind="hot_board", source_query="rising"
            )
            if norm:
                videos.append(norm)
            # Một số bản trả danh sách video con trong item['aweme_list'] hoặc item['video_list']
            for sub_key in ("aweme_list", "video_list", "items"):
                sub = item.get(sub_key)
                if isinstance(sub, list):
                    for child in sub:
                        if isinstance(child, dict):
                            cnorm = normalize_aweme_item(
                                child,
                                niche=niche,
                                source_kind="hot_board",
                                source_query=f"rising:{word[:30]}",
                            )
                            if cnorm:
                                videos.append(cnorm)
        return hot_terms, videos

    def fetch_one_video(self, aweme_id: str) -> Optional[dict[str, Any]]:
        """Lấy chi tiết & link tải MP4 không logo cho đúng 1 video (chỉ gọi khi link CDN chưa có/hết hạn)."""
        for path in (
            "/api/v1/douyin/app/v3/fetch_one_video",
            "/api/v1/douyin/web/fetch_one_video",
        ):
            try:
                payload = self._request_json("GET", path, params={"aweme_id": aweme_id})
                data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
                norm = normalize_aweme_item(data, source_kind="manual", source_query=f"one:{aweme_id}")
                if norm:
                    return norm
            except BudgetExceededError:
                raise
            except Exception:
                continue
        return None

    def _extract_items(self, payload: Any) -> list[dict[str, Any]]:
        if not isinstance(payload, dict):
            return []
        data = payload.get("data")
        if isinstance(data, list):
            return [x for x in data if isinstance(x, dict)]
        if isinstance(data, dict):
            # Lồng 2 lớp thường gặp ở Billboard: data.data.objs / data.objs / data.list / data.word_list
            nested = data.get("data") if isinstance(data.get("data"), dict) else data
            for container in (nested, data):
                for key in ("objs", "list", "aweme_list", "word_list", "items", "trending_list", "data"):
                    val = container.get(key)
                    if isinstance(val, list):
                        return [x for x in val if isinstance(x, dict)]
        for key in ("objs", "list", "aweme_list", "word_list", "items"):
            val = payload.get(key)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
        return []

    def download_video(
        self,
        *,
        aweme_id: str,
        share_url: str,
        dest_mp4: Path,
        download_url: Optional[str] = None,
    ) -> Path:
        """Tầng 3: Ưu tiên tải thẳng từ download_url có sẵn (0 req TikHub) -> gọi fetch_one_video (1 req) -> yt-dlp."""
        dest_mp4.parent.mkdir(parents=True, exist_ok=True)

        def _try_stream(url: str) -> bool:
            try:
                with httpx.Client(timeout=120.0, follow_redirects=True) as client:
                    with client.stream("GET", url, headers=CDN_HEADERS) as resp:
                        if resp.status_code != 200:
                            return False
                        ct = resp.headers.get("content-type", "").lower()
                        if "text/html" in ct:
                            return False
                        with dest_mp4.open("wb") as fh:
                            for chunk in resp.iter_bytes(chunk_size=131072):
                                fh.write(chunk)
                return dest_mp4.exists() and dest_mp4.stat().st_size > 50_000
            except Exception:
                return False

        # Bước 1: Thử link sẵn có từ Billboard (tốn 0 request TikHub!)
        if download_url and download_url.startswith("http"):
            if _try_stream(download_url):
                return dest_mp4

        # Bước 2: Gọi TikHub fetch_one_video (tốn 1 request) để lấy link không watermark mới nhất
        if self.api_key:
            fresh = self.fetch_one_video(aweme_id)
            if fresh and fresh.get("download_url") and _try_stream(str(fresh["download_url"])):
                return dest_mp4

        # Bước 3: Fallback cuối bằng yt-dlp
        cmd = [
            "yt-dlp",
            "--no-playlist",
            "-f",
            "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
            "--merge-output-format",
            "mp4",
            "-o",
            str(dest_mp4),
            share_url or f"https://www.douyin.com/video/{aweme_id}",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
        if proc.returncode == 0 and dest_mp4.exists() and dest_mp4.stat().st_size > 50_000:
            return dest_mp4

        raise RuntimeError(
            f"Không tải được video Douyin {aweme_id}. Kiểm tra TIKHUB_API_KEY hoặc ngân sách request hôm nay."
        )


# Giữ alias tương thích ngược cho mọi import cũ
DouyinClient = TikHubClient
