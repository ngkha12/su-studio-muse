"""Tầng 1 & 3: TikHub Douyin Billboard Client (sub_type 1004/1003/1002 + tự map mã ngách + trần ngân sách + tải MP4 sạch)."""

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


def _first_nonzero(*vals: Any) -> int:
    for v in vals:
        n = _to_int(v, 0)
        if n > 0:
            return n
    return 0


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


def _extract_hashtags(title: str, raw_tags: Any = None, extra_labels: Optional[list[str]] = None) -> list[str]:
    tags: list[str] = []
    if isinstance(raw_tags, list):
        for item in raw_tags:
            if isinstance(item, dict):
                name = str(
                    item.get("hashtag_name") or item.get("name") or item.get("tag_name") or item.get("label") or ""
                ).strip()
            else:
                name = str(item).strip()
            if name and name not in tags:
                tags.append(name.lstrip("#"))
    for lbl in extra_labels or []:
        clean = str(lbl or "").strip().lstrip("#")
        if clean and clean not in tags:
            tags.append(clean)
    for match in re.findall(r"#([^\s#@]+)", title or ""):
        clean = match.strip()
        if clean and clean not in tags:
            tags.append(clean)
    return tags[:20]


def _is_cdn_media_url(url: str) -> bool:
    low = (url or "").strip().lower()
    if not low.startswith("http"):
        return False
    cdn_markers = (
        "douyinvod.com",
        "snssdk.com/aweme/v1/play",
        "byteimg.com",
        "zjcdn.com",
        "ibytedtos.com",
        "/video/tos/",
        ".mp4",
        "mime_type=video",
    )
    return any(m in low for m in cdn_markers)


def _collect_video_urls(item: dict[str, Any], video_obj: dict[str, Any]) -> list[str]:
    """Thu thập toàn bộ link MP4 không watermark (play_addr, bit_rate, download_addr, item_url CDN...)."""
    urls: list[str] = []

    def _add(raw_url: Any) -> None:
        if not isinstance(raw_url, str):
            return
        clean = raw_url.strip().replace("playwm", "play")
        if clean.startswith("http") and clean not in urls:
            urls.append(clean)

    for key in ("play_addr", "play_addr_h264", "download_addr"):
        addr = video_obj.get(key)
        if isinstance(addr, dict):
            for u in addr.get("url_list") or []:
                _add(u)

    # Nhánh bit_rate chất lượng cao từ App V3 / Hybrid
    bit_rates = video_obj.get("bit_rate")
    if isinstance(bit_rates, list):
        for br in bit_rates:
            if isinstance(br, dict) and isinstance(br.get("play_addr"), dict):
                for u in br["play_addr"].get("url_list") or []:
                    _add(u)

    for direct_key in ("video_url", "play_url", "download_url", "media_url"):
        _add(item.get(direct_key))

    # Billboard trả link CDN MP4 trực tiếp trong item_url hoặc share_url
    for maybe_cdn in (item.get("item_url"), item.get("share_url")):
        if isinstance(maybe_cdn, str) and _is_cdn_media_url(maybe_cdn):
            _add(maybe_cdn)

    return urls


def normalize_aweme_item(
    raw: dict[str, Any],
    *,
    niche: str = "all",
    source_kind: str = "hot_board",
    source_query: str = "",
) -> Optional[dict[str, Any]]:
    """Chuẩn hóa mọi dạng payload từ TikHub (Search v1/v2, Billboard video_list / low_fan / rising / app v3 / web / hybrid) về schema douyin_videos."""
    item = raw
    if isinstance(item.get("data"), dict) and ("aweme_info" in item["data"] or "aweme_id" in item["data"]):
        item = item["data"]
    if isinstance(item.get("aweme_info"), dict):
        item = item["aweme_info"]
    if isinstance(item.get("aweme_detail"), dict):
        item = item["aweme_detail"]

    aweme_id = str(
        item.get("aweme_id") or item.get("item_id") or item.get("gid") or item.get("id") or ""
    ).strip()
    if not aweme_id.isdigit() or aweme_id.startswith("0"):
        return None

    stats = item.get("statistics") or item.get("stats") or item.get("metrics") or {}
    author = item.get("author") or item.get("user") or {}
    video_obj = item.get("video") or {}
    music = item.get("music") or {}

    title = str(
        item.get("desc") or item.get("item_title") or item.get("title") or item.get("sentence") or ""
    ).strip()

    raw_duration = (
        video_obj.get("duration")
        or item.get("duration")
        or item.get("item_duration")
        or item.get("video_duration")
    )
    duration_sec: Optional[int] = None
    if raw_duration is not None and raw_duration != "":
        dur_num = _to_int(raw_duration, 0)
        if dur_num > 1000:
            dur_num = max(1, round(dur_num / 1000))
        duration_sec = dur_num if dur_num > 0 else None

    # Phân tách rạch ròi: link CDN MP4 -> download_url; link trang bài viết -> share_url chuẩn douyin.com/video/<id>
    video_urls = _collect_video_urls(item, video_obj)
    download_url: Optional[str] = video_urls[0] if video_urls else None

    cover_url: Optional[str] = None
    for ckey in ("origin_cover", "cover", "dynamic_cover"):
        cobj = video_obj.get(ckey)
        if isinstance(cobj, dict) and cobj.get("url_list"):
            cover_url = str(cobj["url_list"][0])
            break
    if not cover_url:
        for direct_cover in ("item_cover_url", "cover_url", "cover_img", "cover"):
            val = item.get(direct_cover)
            if isinstance(val, str) and val.startswith("http"):
                cover_url = val.strip()
                break

    raw_share = str(item.get("share_url") or item.get("item_url") or "").strip()
    if raw_share.startswith("http") and not _is_cdn_media_url(raw_share) and (
        "douyin.com/" in raw_share or "iesdouyin.com/" in raw_share
    ):
        share_url = raw_share
    else:
        share_url = f"https://www.douyin.com/video/{aweme_id}"

    author_name = str(
        author.get("nickname")
        or author.get("unique_id")
        or item.get("nick_name")
        or item.get("author_name")
        or item.get("nickname")
        or ""
    ).strip() or None

    author_followers = _first_nonzero(
        author.get("follower_count"),
        author.get("mplatform_followers_count"),
        author.get("fans_cnt"),
        item.get("fans_cnt"),
        item.get("follower_count"),
        item.get("follower_cnt"),
        item.get("author_followers"),
        item.get("author_follower_count"),
    )

    digg = _first_nonzero(
        stats.get("digg_count"),
        stats.get("like_count"),
        item.get("digg_count"),
        item.get("digg_cnt"),
        item.get("like_cnt"),
        item.get("like_count"),
    )
    comment = _first_nonzero(
        stats.get("comment_count"),
        item.get("comment_count"),
        item.get("comment_cnt"),
        item.get("reply_cnt"),
    )
    collect = _first_nonzero(
        stats.get("collect_count"),
        item.get("collect_count"),
        item.get("collect_cnt"),
        item.get("favorite_cnt"),
        item.get("fav_cnt"),
    )
    share = _first_nonzero(
        stats.get("share_count"),
        item.get("share_count"),
        item.get("share_cnt"),
        item.get("forward_cnt"),
    )
    play = _first_nonzero(
        stats.get("play_count"),
        item.get("play_count"),
        item.get("play_cnt"),
        item.get("vv"),
        item.get("hot_score"),
        item.get("score"),
    )

    extra_labels = [
        str(item.get(k) or "").strip()
        for k in ("tag_name", "first_tag", "second_tag", "category_name")
        if item.get(k)
    ]

    return {
        "aweme_id": aweme_id,
        "niche": niche,
        "source_kind": source_kind,
        "source_query": source_query or None,
        "author_sec_uid": str(author.get("sec_uid") or item.get("sec_uid") or "").strip() or None,
        "author_name": author_name,
        "author_followers": author_followers,
        "title": title,
        "hashtags": _extract_hashtags(
            title,
            item.get("text_extra") or item.get("hashtags") or item.get("tags"),
            extra_labels=extra_labels,
        ),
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


def match_content_tags(all_tags: list[dict[str, Any]], preferred_names: list[str]) -> list[dict[str, Any]]:
    """Ánh xạ danh sách tên ngách tiếng Trung sang cấu trúc `tags` chuẩn của TikHub Billboard."""
    needles = [n.strip().lower() for n in preferred_names if str(n).strip()]
    if not needles or not all_tags:
        return []

    matched: list[dict[str, Any]] = []
    seen_parent: set[Any] = set()

    for node in all_tags:
        if not isinstance(node, dict):
            continue
        p_val = node.get("value") if "value" in node else node.get("id")
        p_label = str(node.get("label") or node.get("name") or node.get("tag_name") or "").strip().lower()
        children = node.get("children") if isinstance(node.get("children"), list) else []

        parent_hit = bool(p_label and any(n in p_label or p_label in n for n in needles))
        matched_children: list[dict[str, Any]] = []
        for ch in children:
            if not isinstance(ch, dict):
                continue
            c_val = ch.get("value") if "value" in ch else ch.get("id")
            c_label = str(ch.get("label") or ch.get("name") or ch.get("tag_name") or "").strip().lower()
            if c_val is not None and (parent_hit or (c_label and any(n in c_label or c_label in n for n in needles))):
                matched_children.append({"value": c_val})

        if p_val is not None and (parent_hit or matched_children) and p_val not in seen_parent:
            seen_parent.add(p_val)
            entry: dict[str, Any] = {"value": p_val}
            if matched_children:
                entry["children"] = matched_children
            matched.append(entry)

    return matched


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
    """Client TikHub Douyin Billboard (sub_type 1004/1003/1002) + Seed Channels + Tải MP4 sạch."""

    def __init__(self, settings: DouyinSettings) -> None:
        self.settings = settings
        self.base_url = settings.tikhub_api_base
        self.api_key = settings.tikhub_api_key
        self.tags_cache_path = settings.state_dir / "douyin_tags_cache.json"
        self.channels_cache_path = settings.state_dir / "channel_ids_cache.json"
        self.channel_cursors_path = settings.state_dir / "channel_cursors.json"
        self.last_api_diagnostics: list[dict[str, Any]] = []
        self.last_channel_pagination: dict[str, dict[str, Any]] = {}
        self.run_requests_used: int = 0
        self.run_max_requests: Optional[int] = None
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
            if self.run_max_requests is not None and self.run_requests_used >= self.run_max_requests:
                raise BudgetExceededError(
                    f"Đã chạm trần request cho lượt chạy này: {self.run_requests_used}/{self.run_max_requests} request."
                )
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
            self.run_requests_used += 1
            self.budget.record(path, cost=1)
        return payload if isinstance(payload, dict) else {"data": payload}

    def get_balance_snapshot(self) -> Optional[dict[str, Any]]:
        """Đọc số dư ví thực tế từ TikHub (`get_user_info`, 0đ) để đối soát chi phí chính xác từng đợt."""
        if not self.api_key:
            return None
        try:
            info = self._request_json("GET", "/api/v1/tikhub/user/get_user_info", billable=False)
            user_data = info.get("user_data") if isinstance(info.get("user_data"), dict) else None
            data = user_data or (info.get("data") if isinstance(info.get("data"), dict) else info)
            return {
                "email": data.get("email"),
                "balance": float(data["balance"]) if data.get("balance") is not None else None,
                "free_credit": float(data["free_credit"]) if data.get("free_credit") is not None else None,
            }
        except Exception:
            return None

    def check_health(self) -> dict[str, Any]:
        """Kiểm tra TIKHUB_API_KEY, số dư ví và ngân sách request hôm nay (0đ)."""
        out: dict[str, Any] = {
            "provider": "tikhub",
            "api_base": self.base_url,
            "api_key_present": bool(self.api_key),
            "budget": self.budget.status(),
            "tags_cached": self.tags_cache_path.exists(),
            "user_info": None,
            "ok": False,
        }
        if not self.api_key:
            out["detail"] = "Chưa cấu hình TIKHUB_API_KEY."
            return out
        try:
            info = self._request_json("GET", "/api/v1/tikhub/user/get_user_info", billable=False)
            user_data = info.get("user_data") if isinstance(info.get("user_data"), dict) else None
            data = user_data or (info.get("data") if isinstance(info.get("data"), dict) else info)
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

    def fetch_content_tags(self, *, refresh: bool = False) -> list[dict[str, Any]]:
        """Lấy & cache mã ngành hàng Douyin Billboard (tốn 1 req duy nhất lần đầu, sau đó đọc từ cache 0đ)."""
        if not refresh and self.tags_cache_path.exists():
            try:
                cached = json.loads(self.tags_cache_path.read_text(encoding="utf-8"))
                if isinstance(cached, list) and cached:
                    return cached
            except Exception:
                pass
        payload = self._request_json("GET", "/api/v1/douyin/billboard/fetch_content_tag")
        tags = self._extract_items(payload)
        if tags:
            self.tags_cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.tags_cache_path.write_text(json.dumps(tags, ensure_ascii=False, indent=2), encoding="utf-8")
        return tags

    def resolve_billboard_tags(
        self,
        *,
        explicit_tags: Optional[list[Any]] = None,
        preferred_names: Optional[list[str]] = None,
    ) -> list[dict[str, Any]]:
        """Ưu tiên tags truyền tay; nếu rỗng sẽ tự map từ preferred_tag_names (ngách 1·3·5) qua cache tags."""
        if explicit_tags:
            return explicit_tags
        if not preferred_names:
            return []
        try:
            catalog = self.fetch_content_tags(refresh=False)
            return match_content_tags(catalog, preferred_names)
        except BudgetExceededError:
            raise
        except Exception:
            return []

    def search_videos(
        self,
        keyword: str,
        *,
        sort_type: str = "1",
        publish_time: str = "7",
        filter_duration: str = "1-5",
        cursor: int = 0,
        niche: str = "entertainment_series",
    ) -> list[dict[str, Any]]:
        """Search video toàn Douyin với bộ lọc thời lượng gốc (filter_duration: '1-5' = 1-5p, '5-10000' = >5p)."""
        kw = str(keyword or "").strip()
        if not kw:
            return []
        body = {
            "keyword": kw,
            "cursor": int(cursor),
            "sort_type": str(sort_type),
            "publish_time": str(publish_time),
            "filter_duration": str(filter_duration),
            "content_type": "1",
            "search_id": "",
            "backtrace": "",
        }
        endpoints = (
            "/api/v1/douyin/search/fetch_video_search_v1",
            "/api/v1/douyin/search/fetch_video_search_v2",
        )
        for path in endpoints:
            try:
                payload = self._request_json("POST", path, json_body=body)
                raw_items = self._extract_items(payload)
                if raw_items:
                    out: list[dict[str, Any]] = []
                    for raw in raw_items:
                        norm = normalize_aweme_item(
                            raw,
                            niche=niche,
                            source_kind="search",
                            source_query=f"search:{kw}:{filter_duration}:{publish_time}d",
                        )
                        if norm:
                            out.append(norm)
                    if out:
                        return out
                inner = payload.get("data") if isinstance(payload.get("data"), dict) else {}
                self.last_api_diagnostics.append(
                    {
                        "endpoint": path,
                        "keyword": kw,
                        "filter_duration": filter_duration,
                        "publish_time": publish_time,
                        "sort_type": sort_type,
                        "top_code": payload.get("code"),
                        "top_msg": payload.get("message") or payload.get("msg"),
                        "inner_keys": list(inner.keys())[:10] if isinstance(inner, dict) else [],
                    }
                )
            except BudgetExceededError:
                raise
            except Exception as exc:
                self.last_api_diagnostics.append({"endpoint": path, "keyword": kw, "error": str(exc)[:200]})
                continue
        return []

    def fetch_hot_video_billboard(
        self,
        *,
        date_window: Any = 24,
        sub_type: int = 1004,
        page: int = 1,
        page_size: int = 50,
        keyword: str = "",
        tags: Optional[list[Any]] = None,
        niche: str = "all",
    ) -> list[dict[str, Any]]:
        """Kéo bảng video hot theo sub_type (1004=Tăng Follow, 1003=Xem Hết Cao, 1002=Low-Fan, 1001=Tổng)."""
        hours = parse_window_hours(date_window)
        body: dict[str, Any] = {
            "page": max(1, int(page)),
            "page_size": max(1, min(50, int(page_size))),
            "date_window": hours,
            "sub_type": int(sub_type),
            "keyword": keyword or "",
            "tags": tags or [],
        }
        payload = self._request_json(
            "POST",
            "/api/v1/douyin/billboard/fetch_hot_total_video_list",
            json_body=body,
        )
        raw_items = self._extract_items(payload)
        if not raw_items:
            inner = payload.get("data") if isinstance(payload.get("data"), dict) else {}
            self.last_api_diagnostics.append(
                {
                    "endpoint": "fetch_hot_total_video_list",
                    "sub_type": int(sub_type),
                    "date_window": hours,
                    "tags_count": len(body["tags"]),
                    "top_code": payload.get("code"),
                    "top_msg": payload.get("message") or payload.get("msg"),
                    "inner_keys": list(inner.keys())[:10] if isinstance(inner, dict) else [],
                    "inner_code": inner.get("code") or inner.get("status_code") if isinstance(inner, dict) else None,
                    "inner_msg": inner.get("msg") or inner.get("status_msg") if isinstance(inner, dict) else None,
                }
            )
        out: list[dict[str, Any]] = []
        for raw in raw_items:
            norm = normalize_aweme_item(
                raw,
                niche=niche,
                source_kind="hot_board",
                source_query=f"video_list:{sub_type}:{hours}h:{keyword or 'tags'}",
            )
            if norm:
                out.append(norm)
        return out

    def fetch_low_fan_billboard(
        self,
        *,
        date_window: Any = 24,
        page: int = 1,
        page_size: int = 50,
        keyword: str = "",
        tags: Optional[list[Any]] = None,
        niche: str = "all",
    ) -> list[dict[str, Any]]:
        """Kéo Bảng Low-Fan Viral (低粉爆款榜) theo khung 1h / 24h / 72h / 168h."""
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
                source_query=f"low_fan:{hours}h:{keyword or 'tags'}",
            )
            if norm:
                out.append(norm)
        return out

    def fetch_rising_hot(
        self,
        *,
        page: int = 1,
        page_size: int = 50,
        niche: str = "all",
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Kéo Bảng Rising Hot (上升热点榜) — trả về cả hot_terms và các video đính kèm."""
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

    @staticmethod
    def _summarize_payload_shape(payload: Any) -> dict[str, Any]:
        """Tóm tắt cấu trúc key JSON (không lộ key nhạy cảm) để chẩn đoán ngay trong 1 request nếu TikHub đổi schema."""
        if not isinstance(payload, dict):
            return {"root_type": type(payload).__name__}
        data = payload.get("data")
        summary: dict[str, Any] = {
            "top_code": payload.get("code"),
            "top_msg": payload.get("message") or payload.get("msg"),
            "top_keys": list(payload.keys())[:10],
            "data_type": type(data).__name__,
        }
        if isinstance(data, dict):
            summary["data_keys"] = list(data.keys())[:12]
            for k in ("business_data", "user_list", "data", "list", "items", "cards"):
                v = data.get(k)
                if isinstance(v, list):
                    summary[f"len_{k}"] = len(v)
                    if v and isinstance(v[0], dict):
                        summary[f"sample_{k}_keys"] = list(v[0].keys())[:10]
                    break
                if isinstance(v, dict):
                    summary[f"keys_{k}"] = list(v.keys())[:10]
        elif isinstance(data, list):
            summary["len_data"] = len(data)
            if data and isinstance(data[0], dict):
                summary["sample_data_keys"] = list(data[0].keys())[:10]
        return summary

    def _collect_user_records(self, node: Any, *, depth: int = 0, out: Optional[list[dict[str, Any]]] = None) -> list[dict[str, Any]]:
        """Duyệt đệ quy sâu (mọi schema TikHub: user_list, business_data, data[].user_list, JSON string...) để trích sec_uid."""
        if out is None:
            out = []
        if depth > 10 or node is None:
            return out
        if isinstance(node, str):
            s = node.strip()
            if len(s) >= 2 and s[0] in ("{", "[") and ("sec_uid" in s or "sec_user_id" in s or "user_info" in s):
                try:
                    parsed_str = json.loads(s)
                    self._collect_user_records(parsed_str, depth=depth + 1, out=out)
                except Exception:
                    pass
            return out
        if isinstance(node, list):
            for el in node:
                self._collect_user_records(el, depth=depth + 1, out=out)
            return out
        if isinstance(node, dict):
            # Nếu node hiện tại là object user (có sec_uid / sec_user_id) và KHÔNG phải object video aweme trần
            sec_uid = str(node.get("sec_uid") or node.get("sec_user_id") or "").strip()
            if sec_uid and "aweme_id" not in node:
                out.append(node)
            # Tiếp tục duyệt sâu vào mọi nhánh con (user_info, user_list, business_data, data, author, account_info...)
            for k, v in node.items():
                if k in ("avatar_thumb", "avatar_medium", "avatar_larger", "avatar_168x168", "avatar_300x300", "video", "music"):
                    continue
                if isinstance(v, (dict, list, str)):
                    self._collect_user_records(v, depth=depth + 1, out=out)
        return out

    def _parse_users_from_payload(self, payload: Any, keyword: str, source_endpoint: str) -> list[dict[str, Any]]:
        """Chuẩn hóa & khử trùng danh sách kênh theo sec_user_id từ bất kỳ cấu trúc JSON nào của TikHub."""
        raw_nodes = self._collect_user_records(payload)
        by_uid: dict[str, dict[str, Any]] = {}
        for info in raw_nodes:
            sec_uid = str(info.get("sec_uid") or info.get("sec_user_id") or "").strip()
            if not sec_uid:
                continue
            nick = str(
                info.get("nickname")
                or info.get("nick_name")
                or info.get("name")
                or info.get("author_name")
                or ""
            ).strip()
            uid_str = str(info.get("unique_id") or info.get("short_id") or info.get("douyin_id") or "").strip()
            followers = _first_nonzero(
                info.get("follower_count"),
                info.get("mplatform_followers_count"),
                info.get("fans_cnt"),
                info.get("fans_count"),
            )
            sig = str(info.get("signature") or "")[:120]
            cand = {
                "nickname": nick,
                "unique_id": uid_str,
                "sec_user_id": sec_uid,
                "follower_count": followers,
                "signature": sig,
                "source_endpoint": source_endpoint,
            }
            prev = by_uid.get(sec_uid)
            if prev is None or (bool(nick) and not prev["nickname"]) or followers > prev["follower_count"]:
                by_uid[sec_uid] = cand

        parsed = list(by_uid.values())
        kw_l = keyword.lower()
        parsed.sort(
            key=lambda x: (
                2 if x["nickname"].lower() == kw_l else (1 if kw_l in x["nickname"].lower() else 0),
                x["follower_count"],
            ),
            reverse=True,
        )
        return parsed

    def find_channel(self, keyword: str) -> list[dict[str, Any]]:
        """Tìm kênh Douyin lấy `sec_user_id` — gọi ĐÚNG 1 request `fetch_user_search` (chỉ fallback Billboard nếu bị 402)."""
        kw = str(keyword or "").strip()
        if not kw:
            return []

        search_path = "/api/v1/douyin/search/fetch_user_search"
        search_body = {
            "keyword": kw,
            "cursor": 0,
            "douyin_user_fans": "",
            "douyin_user_type": "",
            "search_id": "",
        }
        need_billboard_fallback = False
        try:
            payload = self._request_json("POST", search_path, json_body=search_body)
            parsed = self._parse_users_from_payload(payload, kw, search_path)
            if parsed:
                return parsed
            diag = self._summarize_payload_shape(payload)
            diag.update({"endpoint": search_path, "keyword": kw})
            self.last_api_diagnostics.append(diag)
            # Không đốt thêm request thứ 2 trên Billboard nếu search đã trả 200 mà rỗng!
            return []
        except BudgetExceededError:
            raise
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code if exc.response is not None else 0
            self.last_api_diagnostics.append(
                {"endpoint": search_path, "keyword": kw, "http_status": status_code, "error": str(exc)[:220]}
            )
            if status_code == 402:
                need_billboard_fallback = True
            else:
                return []
        except Exception as exc:
            self.last_api_diagnostics.append({"endpoint": search_path, "keyword": kw, "error": str(exc)[:220]})
            return []

        if need_billboard_fallback:
            bb_path = "/api/v1/douyin/billboard/fetch_hot_account_search_list"
            try:
                payload = self._request_json("GET", bb_path, params={"keyword": kw, "cursor": 0})
                parsed = self._parse_users_from_payload(payload, kw, bb_path)
                if parsed:
                    return parsed
                diag = self._summarize_payload_shape(payload)
                diag.update({"endpoint": bb_path, "keyword": kw})
                self.last_api_diagnostics.append(diag)
            except BudgetExceededError:
                raise
            except Exception as exc:
                self.last_api_diagnostics.append({"endpoint": bb_path, "keyword": kw, "error": str(exc)[:220]})
        return []

    def _load_channel_cache(self) -> dict[str, dict[str, Any]]:
        if self.channels_cache_path.exists():
            try:
                data = json.loads(self.channels_cache_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
        return {}

    def _save_channel_cache(self, cache: dict[str, dict[str, Any]]) -> None:
        self.channels_cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.channels_cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")

    def resolve_channel_sec_uid(self, query: str, *, refresh: bool = False) -> Optional[str]:
        """Tra & cache vĩnh viễn sec_user_id của một kênh tủ (không gọi trùng tốn request)."""
        key = str(query or "").strip()
        if not key:
            return None
        cache = self._load_channel_cache()
        if not refresh and key in cache and cache[key].get("sec_user_id"):
            return str(cache[key]["sec_user_id"])
        hits = self.find_channel(key)
        if not hits:
            return None
        best = hits[0]
        cache[key] = best
        self._save_channel_cache(cache)
        return str(best["sec_user_id"])

    def _extract_user_items(self, payload: Any) -> list[dict[str, Any]]:
        return self._collect_user_records(payload)

    def _load_channel_cursors(self) -> dict[str, dict[str, Any]]:
        if self.channel_cursors_path.exists():
            try:
                data = json.loads(self.channel_cursors_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
        return {}

    def _save_channel_cursors(self, cursors: dict[str, dict[str, Any]]) -> None:
        self.channel_cursors_path.parent.mkdir(parents=True, exist_ok=True)
        self.channel_cursors_path.write_text(json.dumps(cursors, ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def _extract_cursor_meta(payload: Any) -> tuple[Optional[str], Optional[bool]]:
        """Trích max_cursor & has_more từ response fetch_user_post_videos (hỗ trợ cả app/v3 lẫn web)."""
        if not isinstance(payload, dict):
            return None, None
        candidates: list[dict[str, Any]] = [payload]
        data = payload.get("data")
        if isinstance(data, dict):
            candidates.insert(0, data)
            inner = data.get("data")
            if isinstance(inner, dict):
                candidates.insert(0, inner)

        next_cursor: Optional[str] = None
        has_more: Optional[bool] = None
        for obj in candidates:
            if next_cursor is None:
                for ck in ("max_cursor", "cursor", "next_cursor"):
                    val = obj.get(ck)
                    if val is not None and str(val).strip() not in ("", "0"):
                        next_cursor = str(val).strip()
                        break
            if has_more is None and "has_more" in obj and obj.get("has_more") is not None:
                raw_hm = obj.get("has_more")
                has_more = bool(raw_hm) if isinstance(raw_hm, bool) else (str(raw_hm).strip() not in ("0", "false", "False", ""))
        return next_cursor, has_more

    def fetch_user_posts(
        self,
        sec_user_id: str,
        *,
        count: int = 20,
        niche: str = "series",
        mode: str = "latest",
        sort_type: int = 0,
        max_cursor: Optional[str] = None,
        reset_cursor: bool = False,
        channel_name: str = "",
    ) -> list[dict[str, Any]]:
        """Kéo video của kênh tủ — hỗ trợ cả `latest` (mới nhất) lẫn `older` (tự động dùng max_cursor đào video cũ hơn!)."""
        if not sec_user_id:
            return []

        eff_sort = 1 if str(sort_type).strip().lower() in ("1", "hot", "popular") else 0
        eff_mode = str(mode or "latest").strip().lower()
        cursors = self._load_channel_cursors()
        ckey = f"{sec_user_id}:{eff_sort}"
        prev_state = {} if reset_cursor else dict(cursors.get(ckey) or {})

        if max_cursor is not None and str(max_cursor).strip() != "":
            req_cursor = str(max_cursor).strip()
        elif eff_mode in ("older", "backfill", "next"):
            if prev_state.get("has_more") is False:
                self.last_channel_pagination[channel_name or sec_user_id[:20]] = {
                    "mode": eff_mode,
                    "sort_type": eff_sort,
                    "cursor_used": prev_state.get("next_max_cursor"),
                    "has_more": False,
                    "skipped_exhausted": True,
                }
                return []
            req_cursor = str(prev_state.get("next_max_cursor") or "0")
        else:
            req_cursor = "0"

        safe_count = max(1, min(20, int(count)))
        for path in (
            "/api/v1/douyin/app/v3/fetch_user_post_videos",
            "/api/v1/douyin/web/fetch_user_post_videos",
        ):
            params: dict[str, Any] = {
                "sec_user_id": sec_user_id,
                "max_cursor": req_cursor,
                "count": safe_count,
            }
            if "/app/v3/" in path:
                params["sort_type"] = eff_sort
            try:
                payload = self._request_json("GET", path, params=params)
                items = self._extract_items(payload)
                next_cur, has_more = self._extract_cursor_meta(payload)
                if items:
                    out = [
                        v
                        for raw in items[:safe_count]
                        if (
                            v := normalize_aweme_item(
                                raw, niche=niche, source_kind="channel", source_query=sec_user_id
                            )
                        )
                    ]
                    if out:
                        # Lưu cursor để lượt `--older` tiếp theo đào tiếp video cũ hơn không trùng!
                        should_update_cursor = (
                            eff_mode in ("older", "backfill", "next")
                            or not prev_state.get("next_max_cursor")
                            or reset_cursor
                        )
                        if should_update_cursor and next_cur:
                            cursors[ckey] = {
                                "channel_name": channel_name,
                                "sec_user_id": sec_user_id,
                                "sort_type": eff_sort,
                                "next_max_cursor": next_cur,
                                "has_more": True if has_more is None else bool(has_more),
                                "pages_fetched": int(prev_state.get("pages_fetched", 0)) + 1,
                                "last_fetched_at": datetime.now(VN_TZ).isoformat(),
                            }
                            self._save_channel_cursors(cursors)
                        elif should_update_cursor and has_more is False:
                            cursors[ckey] = {
                                **prev_state,
                                "channel_name": channel_name,
                                "sec_user_id": sec_user_id,
                                "sort_type": eff_sort,
                                "has_more": False,
                                "last_fetched_at": datetime.now(VN_TZ).isoformat(),
                            }
                            self._save_channel_cursors(cursors)

                        self.last_channel_pagination[channel_name or sec_user_id[:20]] = {
                            "mode": eff_mode,
                            "sort_type": eff_sort,
                            "cursor_used": req_cursor,
                            "next_max_cursor": next_cur,
                            "has_more": has_more,
                            "videos_returned": len(out),
                        }
                        return out
                self.last_api_diagnostics.append(
                    {"endpoint": path, "sec_user_id": sec_user_id[:24], "max_cursor": req_cursor, "top_code": payload.get("code")}
                )
            except BudgetExceededError:
                raise
            except Exception as exc:
                self.last_api_diagnostics.append(
                    {"endpoint": path, "sec_user_id": sec_user_id[:24], "max_cursor": req_cursor, "error": str(exc)[:220]}
                )
                continue
        return []

    def fetch_one_video(self, aweme_id: str, share_url: str = "") -> Optional[dict[str, Any]]:
        """Lấy chi tiết & toàn bộ mirror link tải MP4 không logo (ưu tiên hybrid/video_data -> app/v3 -> web)."""
        canonical_url = (
            share_url
            if (share_url.startswith("http") and not _is_cdn_media_url(share_url))
            else f"https://www.douyin.com/video/{aweme_id}"
        )
        attempts = (
            ("/api/v1/hybrid/video_data", {"url": canonical_url, "minimal": "false"}),
            ("/api/v1/douyin/app/v3/fetch_one_video", {"aweme_id": aweme_id}),
            ("/api/v1/douyin/web/fetch_one_video", {"aweme_id": aweme_id}),
            ("/api/v1/douyin/web/fetch_one_video_by_share_url", {"share_url": canonical_url}),
        )
        for path, params in attempts:
            try:
                payload = self._request_json("GET", path, params=params)
                data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
                norm = normalize_aweme_item(data, source_kind="manual", source_query=f"one:{aweme_id}")
                if norm:
                    # Kèm toàn bộ mirror URL để download_video thử lần lượt nếu mirror đầu bị 403
                    item = data.get("aweme_detail") if isinstance(data.get("aweme_detail"), dict) else data
                    vobj = item.get("video") if isinstance(item, dict) and isinstance(item.get("video"), dict) else {}
                    norm["_video_urls"] = _collect_video_urls(item if isinstance(item, dict) else {}, vobj)
                    if norm.get("download_url") or norm["_video_urls"]:
                        return norm
            except BudgetExceededError:
                raise
            except Exception as exc:
                self.last_api_diagnostics.append({"endpoint": path, "aweme_id": aweme_id, "error": str(exc)[:220]})
                continue
        return None

    def _extract_items(self, payload: Any) -> list[dict[str, Any]]:
        if not isinstance(payload, dict):
            return []
        data = payload.get("data")
        if isinstance(data, list):
            return [x for x in data if isinstance(x, dict)]
        if isinstance(data, dict):
            nested = data.get("data") if isinstance(data.get("data"), dict) else data
            for container in (nested, data):
                for key in ("objs", "list", "aweme_list", "business_data", "word_list", "items", "trending_list", "tags", "data"):
                    val = container.get(key)
                    if isinstance(val, list):
                        return [x for x in val if isinstance(x, dict)]
        for key in ("objs", "list", "aweme_list", "word_list", "items", "tags"):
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
        canonical_url = (
            share_url
            if (share_url.startswith("http") and not _is_cdn_media_url(share_url))
            else f"https://www.douyin.com/video/{aweme_id}"
        )

        header_variants = (
            CDN_HEADERS,
            {"User-Agent": CDN_HEADERS["User-Agent"]},  # Một số CDN App V3 trả 403 nếu gửi Referer web
        )

        def _try_stream(url: str) -> bool:
            for hdrs in header_variants:
                try:
                    with httpx.Client(timeout=120.0, follow_redirects=True) as client:
                        with client.stream("GET", url, headers=hdrs) as resp:
                            if resp.status_code != 200:
                                continue
                            ct = resp.headers.get("content-type", "").lower()
                            if "text/html" in ct:
                                continue
                            with dest_mp4.open("wb") as fh:
                                for chunk in resp.iter_bytes(chunk_size=131072):
                                    fh.write(chunk)
                    if dest_mp4.exists() and dest_mp4.stat().st_size > 50_000:
                        return True
                except Exception:
                    continue
            return False

        # Bước 1: Thử link sẵn có (tốn 0 request TikHub!) — kể cả trường hợp DB cũ lưu nhầm link CDN ở share_url
        direct_candidates: list[str] = []
        if download_url and download_url.startswith("http"):
            direct_candidates.append(download_url)
        if share_url and _is_cdn_media_url(share_url) and share_url not in direct_candidates:
            direct_candidates.append(share_url)
        for cand_url in direct_candidates:
            if _try_stream(cand_url):
                return dest_mp4

        # Bước 2: Gọi TikHub (hybrid/video_data -> app/v3 -> web) lấy link mới nhất & thử toàn bộ mirror
        if self.api_key:
            fresh = self.fetch_one_video(aweme_id, share_url=canonical_url)
            if fresh:
                mirrors = list(fresh.get("_video_urls") or [])
                if fresh.get("download_url") and fresh["download_url"] not in mirrors:
                    mirrors.insert(0, str(fresh["download_url"]))
                for m_url in mirrors:
                    if _try_stream(m_url):
                        return dest_mp4

        # Bước 3: Fallback cuối bằng yt-dlp với URL Douyin chuẩn (không truyền link CDN)
        cmd = [
            "yt-dlp",
            "--no-playlist",
            "-f",
            "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
            "--merge-output-format",
            "mp4",
            "-o",
            str(dest_mp4),
            canonical_url,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
        if proc.returncode == 0 and dest_mp4.exists() and dest_mp4.stat().st_size > 50_000:
            return dest_mp4

        diag = f" | diagnostics={self.last_api_diagnostics[-3:]}" if self.last_api_diagnostics else ""
        raise RuntimeError(
            f"Không tải được video Douyin {aweme_id}{diag}. "
            f"Chi tiết yt-dlp: {(proc.stderr or '')[:200]}"
        )


DouyinClient = TikHubClient
