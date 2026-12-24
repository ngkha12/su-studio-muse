"""Tầng 1 & 3: Kết nối Douyin_TikTok_Download_API (self-host 0đ), kiểm tra Cookie và tải MP4 không logo."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import re
import subprocess
from typing import Any, Optional

import httpx

from .config import DouyinSettings

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Referer": "https://www.douyin.com/",
}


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
                name = str(item.get("hashtag_name") or item.get("name") or "").strip()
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
    niche: str = "general",
    source_kind: str = "search",
    source_query: str = "",
) -> Optional[dict[str, Any]]:
    """Chuẩn hóa nhiều dạng payload JSON của Douyin_TikTok_Download_API về schema douyin_videos."""
    item = raw.get("aweme_info") if isinstance(raw.get("aweme_info"), dict) else raw
    aweme_id = str(item.get("aweme_id") or item.get("id") or "").strip()
    if not aweme_id.isdigit() or aweme_id.startswith("0"):
        return None

    stats = item.get("statistics") or item.get("stats") or {}
    author = item.get("author") or {}
    video_obj = item.get("video") or {}
    music = item.get("music") or {}

    title = str(item.get("desc") or item.get("title") or "").strip()
    raw_duration = video_obj.get("duration") or item.get("duration")
    duration_sec: Optional[int] = None
    if raw_duration is not None:
        dur_num = _to_int(raw_duration, 0)
        if dur_num > 1000:
            dur_num = max(1, round(dur_num / 1000))
        duration_sec = dur_num if dur_num > 0 else None

    # Tìm URL phát/tải không watermark
    download_url: Optional[str] = None
    for key in ("play_addr", "download_addr", "play_addr_h264"):
        addr = video_obj.get(key)
        if isinstance(addr, dict):
            url_list = addr.get("url_list") or []
            if url_list:
                download_url = str(url_list[0]).replace("playwm", "play")
                break
    if not download_url and isinstance(item.get("video_url"), str):
        download_url = item["video_url"].strip()

    cover_url: Optional[str] = None
    for ckey in ("origin_cover", "cover", "dynamic_cover"):
        cobj = video_obj.get(ckey)
        if isinstance(cobj, dict) and cobj.get("url_list"):
            cover_url = str(cobj["url_list"][0])
            break

    share_url = str(item.get("share_url") or "").strip()
    if not share_url.startswith("http"):
        share_url = f"https://www.douyin.com/video/{aweme_id}"

    return {
        "aweme_id": aweme_id,
        "niche": niche,
        "source_kind": source_kind,
        "source_query": source_query or None,
        "author_sec_uid": str(author.get("sec_uid") or "").strip() or None,
        "author_name": str(author.get("nickname") or author.get("unique_id") or "").strip() or None,
        "author_followers": _to_int(
            author.get("follower_count") or author.get("mplatform_followers_count"), 0
        ),
        "title": title,
        "hashtags": _extract_hashtags(title, item.get("text_extra") or item.get("hashtags")),
        "music_title": str(music.get("title") or "").strip() or None,
        "duration_seconds": duration_sec,
        "published_at": _parse_publish_time(item.get("create_time") or item.get("published_at")),
        "share_url": share_url,
        "cover_url": cover_url,
        "download_url": download_url,
        "latest_digg_count": _to_int(stats.get("digg_count") or item.get("digg_count"), 0),
        "latest_comment_count": _to_int(stats.get("comment_count") or item.get("comment_count"), 0),
        "latest_collect_count": _to_int(stats.get("collect_count") or item.get("collect_count"), 0),
        "latest_share_count": _to_int(stats.get("share_count") or item.get("share_count"), 0),
        "latest_play_count": _to_int(stats.get("play_count") or item.get("play_count"), 0),
    }


class DouyinClient:
    """Client giao tiếp với Douyin_TikTok_Download_API tự host (và endpoint công khai dự phòng)."""

    def __init__(self, settings: DouyinSettings) -> None:
        self.settings = settings
        self.base_url = settings.douyin_api_base
        self.api_key = settings.douyin_api_key
        self.cookie = settings.resolve_cookie()

    def _headers(self, *, include_api_key: bool = True) -> dict[str, str]:
        headers = dict(DEFAULT_HEADERS)
        if include_api_key and self.api_key:
            headers["X-API-Key"] = self.api_key
        if self.cookie:
            headers["Cookie"] = self.cookie
        return headers

    def check_health(self) -> dict[str, Any]:
        """Kiểm tra tình trạng local API và độ tươi của Cookie Douyin trước khi cào."""
        result: dict[str, Any] = {
            "api_reachable": False,
            "cookie_present": bool(self.cookie),
            "cookie_valid": False,
            "hot_count": 0,
            "detail": "",
        }
        try:
            with httpx.Client(timeout=15.0) as client:
                # 1. Thử chạm local self-hosted Douyin_TikTok_Download_API (cả v4 và v5)
                for probe in ("/api/v1/health", "/docs", "/"):
                    try:
                        r = client.get(f"{self.base_url}{probe}", headers=self._headers())
                        if r.status_code < 500:
                            result["api_reachable"] = True
                            break
                    except httpx.HTTPError:
                        continue

                # 2. Thử kéo Hot Board
                terms = self.fetch_hot_board("hot")
                result["hot_count"] = len(terms)

                # 3. Kiểm tra Cookie có còn dùng được cho truy vấn sâu không
                if self.cookie:
                    has_auth_key = any(
                        k in self.cookie for k in ("sessionid", "sid_tt", "ttwid", "passport_csrf_token")
                    )
                    result["cookie_valid"] = has_auth_key and (
                        result["api_reachable"] or result["hot_count"] > 0
                    )
                    if not has_auth_key:
                        result["detail"] = "Cookie thiếu sessionid/ttwid — cần Muse AI mở GUI để đăng nhập lại."
                else:
                    result["detail"] = (
                        "Chưa có DOUYIN_COOKIE hoặc state/douyin_state.json. "
                        "Hot search công khai vẫn chạy được, nhưng search sâu/kênh cần đăng nhập GUI."
                    )
        except Exception as exc:
            result["detail"] = f"Lỗi healthcheck: {exc}"
        return result

    def fetch_hot_board(self, board: str = "hot") -> list[dict[str, Any]]:
        """Kéo bảng Hot Search Douyin (ưu tiên self-hosted API, dự phòng endpoint web công khai)."""
        with httpx.Client(timeout=20.0, follow_redirects=True) as client:
            # Nhánh 1: Self-hosted Evil0ctal/Douyin_TikTok_Download_API
            for ep in (
                f"{self.base_url}/api/v1/douyin/trending",
                f"{self.base_url}/api/douyin/web/fetch_hot_search_list",
            ):
                try:
                    resp = client.get(ep, params={"board": board}, headers=self._headers())
                    if resp.status_code == 200:
                        parsed = self._parse_hot_response(resp.json(), board)
                        if parsed:
                            return parsed
                except Exception:
                    continue

            # Nhánh 2: Endpoint hotsearch công khai của Douyin (không gửi X-API-Key ra ngoài)
            public_urls = [
                "https://www.iesdouyin.com/web/api/v2/hotsearch/billboard/word/",
                "https://www.douyin.com/aweme/v1/web/hot/search/list/?device_platform=webapp&aid=6383&channel=channel_pc_web&detail_list=1",
            ]
            for url in public_urls:
                try:
                    resp = client.get(url, headers=self._headers(include_api_key=False))
                    if resp.status_code == 200:
                        parsed = self._parse_hot_response(resp.json(), board)
                        if parsed:
                            return parsed
                except Exception:
                    continue
        return []

    def _parse_hot_response(self, payload: Any, board: str) -> list[dict[str, Any]]:
        if not isinstance(payload, dict):
            return []
        data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
        words = data.get("word_list") or data.get("trending_list") or data.get("items") or []
        if not isinstance(words, list):
            return []
        out: list[dict[str, Any]] = []
        for idx, item in enumerate(words):
            if not isinstance(item, dict):
                continue
            word = str(item.get("word") or item.get("title") or "").strip()
            if not word:
                continue
            out.append(
                {
                    "board": board,
                    "rank_pos": _to_int(item.get("position") or item.get("rank"), idx + 1) or (idx + 1),
                    "word": word,
                    "hot_value": _to_int(item.get("hot_value") or item.get("score"), 0),
                    "label": str(item.get("label") or item.get("word_type") or "").strip() or None,
                    "sentence_id": str(item.get("sentence_id") or "").strip() or None,
                }
            )
        return out

    def search_videos(
        self,
        query: str,
        *,
        niche: str = "general",
        publish_time: int = 7,
        sort_type: int = 0,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """Tìm video theo từ khóa & khung thời gian (1 = 24h, 7 = 7 ngày) qua self-hosted API."""
        endpoints = [
            (
                f"{self.base_url}/api/v1/douyin/search",
                {"keyword": query, "count": limit, "sort_type": sort_type, "publish_time": publish_time},
            ),
            (
                f"{self.base_url}/api/douyin/web/fetch_general_search_result",
                {"keyword": query, "count": limit, "sort_type": sort_type, "publish_time": publish_time},
            ),
        ]
        with httpx.Client(timeout=30.0, follow_redirects=True) as client:
            for url, params in endpoints:
                try:
                    resp = client.get(url, params=params, headers=self._headers())
                    if resp.status_code != 200:
                        continue
                    items = self._extract_video_list(resp.json())
                    if items:
                        normalized = [
                            v
                            for raw in items[:limit]
                            if (
                                v := normalize_aweme_item(
                                    raw, niche=niche, source_kind="search", source_query=query
                                )
                            )
                        ]
                        if normalized:
                            return normalized
                except Exception:
                    continue
        return []

    def fetch_channel_videos(
        self,
        sec_user_id: str,
        *,
        niche: str = "general",
        limit: int = 15,
    ) -> list[dict[str, Any]]:
        """Kéo danh sách video mới nhất của một kênh Douyin hạt giống."""
        if not sec_user_id:
            return []
        endpoints = [
            (
                f"{self.base_url}/api/v1/douyin/user/posts",
                {"sec_user_id": sec_user_id, "count": limit},
            ),
            (
                f"{self.base_url}/api/douyin/web/fetch_user_post_videos",
                {"sec_user_id": sec_user_id, "count": limit},
            ),
        ]
        with httpx.Client(timeout=30.0, follow_redirects=True) as client:
            for url, params in endpoints:
                try:
                    resp = client.get(url, params=params, headers=self._headers())
                    if resp.status_code != 200:
                        continue
                    items = self._extract_video_list(resp.json())
                    if items:
                        normalized = [
                            v
                            for raw in items[:limit]
                            if (
                                v := normalize_aweme_item(
                                    raw, niche=niche, source_kind="channel", source_query=sec_user_id
                                )
                            )
                        ]
                        if normalized:
                            return normalized
                except Exception:
                    continue
        return []

    def fetch_video_detail(self, aweme_id: str, share_url: str = "") -> Optional[dict[str, Any]]:
        """Lấy lại chi tiết video mới nhất + link tải MP4 không logo."""
        endpoints = [
            (f"{self.base_url}/api/v1/douyin/video", {"aweme_id": aweme_id, "url": share_url}),
            (f"{self.base_url}/api/hybrid/video_data", {"url": share_url or f"https://www.douyin.com/video/{aweme_id}", "minimal": "false"}),
            (f"{self.base_url}/api/douyin/web/fetch_one_video", {"aweme_id": aweme_id}),
        ]
        with httpx.Client(timeout=25.0, follow_redirects=True) as client:
            for url, params in endpoints:
                try:
                    resp = client.get(url, params=params, headers=self._headers())
                    if resp.status_code != 200:
                        continue
                    body = resp.json()
                    data = body.get("data") if isinstance(body, dict) else None
                    cand = data.get("aweme_detail") if isinstance(data, dict) and data.get("aweme_detail") else data
                    if isinstance(cand, dict):
                        norm = normalize_aweme_item(cand, source_kind="manual")
                        if norm:
                            return norm
                except Exception:
                    continue
        return None

    def _extract_video_list(self, payload: Any) -> list[dict[str, Any]]:
        if not isinstance(payload, dict):
            return []
        data = payload.get("data")
        if isinstance(data, list):
            return [x for x in data if isinstance(x, dict)]
        if isinstance(data, dict):
            for key in ("aweme_list", "data", "items", "list", "videos"):
                val = data.get(key)
                if isinstance(val, list):
                    return [x for x in val if isinstance(x, dict)]
        for key in ("aweme_list", "items", "videos"):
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
        """Tầng 3: Tải MP4 không watermark qua link sạch -> self-hosted API -> yt-dlp fallback."""
        dest_mp4.parent.mkdir(parents=True, exist_ok=True)

        candidate_urls: list[str] = []
        if download_url and download_url.startswith("http"):
            candidate_urls.append(download_url)

        # Thử hỏi lại local API để lấy link tải mới nhất (link CDN Douyin hay hết hạn sau vài giờ)
        fresh = self.fetch_video_detail(aweme_id, share_url)
        if fresh and fresh.get("download_url"):
            candidate_urls.insert(0, str(fresh["download_url"]))

        with httpx.Client(timeout=120.0, follow_redirects=True) as client:
            for url in candidate_urls:
                try:
                    with client.stream("GET", url, headers=self._headers(include_api_key=False)) as resp:
                        if resp.status_code == 200:
                            ct = resp.headers.get("content-type", "").lower()
                            if "text/html" in ct:
                                continue
                            with dest_mp4.open("wb") as fh:
                                for chunk in resp.iter_bytes(chunk_size=131072):
                                    fh.write(chunk)
                            if dest_mp4.exists() and dest_mp4.stat().st_size > 50_000:
                                return dest_mp4
                except Exception:
                    continue

        # Fallback cuối: yt-dlp (tự dùng cookie file nếu có)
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
        if self.cookie:
            cmd.extend(["--add-header", f"Cookie:{self.cookie}"])
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
        if proc.returncode == 0 and dest_mp4.exists() and dest_mp4.stat().st_size > 50_000:
            return dest_mp4

        raise RuntimeError(
            f"Không tải được video Douyin {aweme_id}. "
            f"Hãy kiểm tra Docker Douyin_TikTok_Download_API hoặc cập nhật Cookie. "
            f"Chi tiết yt-dlp: {(proc.stderr or '')[:240]}"
        )
