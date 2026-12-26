"""API Dashboard cho Phòng Dựng & Kho Video Douyin (đọc manifest 15 kênh + Supabase + chi phí TikHub, 0 req TikHub)."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Optional

import httpx
import yaml
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

REPO_ROOT = Path(__file__).resolve().parents[2]
DOUYIN_DIR = REPO_ROOT / "douyin"
SEED_YAML = DOUYIN_DIR / "config" / "seed_channels.yaml"
SCORING_YAML = DOUYIN_DIR / "config" / "scoring.yaml"
BUDGET_JSON = DOUYIN_DIR / "state" / "tikhub_budget.json"
CURSORS_JSON = DOUYIN_DIR / "state" / "channel_cursors.json"
SQLITE_PATH = DOUYIN_DIR / "state" / "douyin_local.sqlite3"

TIKHUB_UNIT_COST_USD = 0.001  # ~$0.001 / request TikHub chuẩn

DEFAULT_CLUSTERS: dict[str, dict[str, str]] = {
    "food": {
        "id": "food",
        "label": "Ẩm thực · Chợ quê & Cổng trường",
        "emoji": "🍜",
        "color": "#FFDC58",
        "description": "Bán đồ ăn mỗi ngày 1 món ở thị trấn, cổng trường, nấu ăn nông thôn & review quán ăn.",
    },
    "life_aff": {
        "id": "life_aff",
        "label": "Dọn nhà · Review đồ & Đời sống Aff",
        "emoji": "🧹",
        "color": "#88AAEE",
        "description": "Dọn nhà kinh khủng, test đồ thật–giả, unbox công nghệ, chế tạo hài & shipper khám phá.",
    },
    "pets": {
        "id": "pets",
        "label": "Thú cưng & Chữa lành",
        "emoji": "🐶",
        "color": "#FF9F9F",
        "description": "Chó mèo đồng quê hài hước, đời sống nhẹ nhàng dễ thương, giải trí chữa lành.",
    },
}

router = APIRouter(prefix="/douyin")
_AUTH_TOKEN_CACHE: tuple[str, float] = ("", 0.0)
_DOTENV_LOADED = False


def _load_dotenv_if_needed() -> None:
    """Nạp biến môi trường từ .env và douyin/.env khi chạy local (không ghi đè env đã set trên Vercel)."""
    global _DOTENV_LOADED
    if _DOTENV_LOADED:
        return
    _DOTENV_LOADED = True
    for env_path in (REPO_ROOT / ".env", DOUYIN_DIR / ".env"):
        if not env_path.exists():
            continue
        try:
            for line in env_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k and k not in os.environ:
                    os.environ[k] = v
        except Exception:
            pass


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _bucket_for_status(status: str) -> str:
    """Gom toàn bộ trạng thái về đúng 3 section gọn: rendered | inbox | rejected."""
    s = (status or "").strip().lower()
    if s in ("preview_sent", "published"):
        return "rendered"
    if s == "rejected":
        return "rejected"
    return "inbox"


def _get_supabase_jwt() -> tuple[str, str, str]:
    """Đăng nhập Supabase bằng publishable key + credential Muse (TUYỆT ĐỐI không dùng service_role)."""
    global _AUTH_TOKEN_CACHE
    _load_dotenv_if_needed()
    url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    pub = os.getenv("SUPABASE_PUBLISHABLE_KEY", "").strip()
    if not url or not pub:
        return "", "", ""

    now = time.time()
    if _AUTH_TOKEN_CACHE[0] and _AUTH_TOKEN_CACHE[1] > now + 30:
        return url, pub, _AUTH_TOKEN_CACHE[0]

    connector_key = os.getenv("MUSE_CONNECTOR_KEY", "").strip()
    email = os.getenv("MUSE_EMAIL", "").strip()
    password = os.getenv("MUSE_PASSWORD", "").strip()

    try:
        with httpx.Client(timeout=15.0) as client:
            if connector_key:
                resp = client.post(
                    f"{url}/functions/v1/muse-auth",
                    headers={"apikey": pub, "x-muse-key": connector_key, "Content-Type": "application/json"},
                    json={},
                )
                if resp.status_code == 200:
                    data = resp.json()
                    tok = str(data.get("access_token") or (data.get("session") or {}).get("access_token") or "")
                    if tok:
                        _AUTH_TOKEN_CACHE = (tok, now + 1800.0)
                        return url, pub, tok
            if email and password:
                resp = client.post(
                    f"{url}/auth/v1/token?grant_type=password",
                    headers={"apikey": pub, "Content-Type": "application/json"},
                    json={"email": email, "password": password},
                )
                if resp.status_code == 200:
                    tok = str(resp.json().get("access_token") or "")
                    if tok:
                        _AUTH_TOKEN_CACHE = (tok, now + 1800.0)
                        return url, pub, tok
    except Exception:
        pass
    return url, pub, ""


def _fetch_from_supabase() -> tuple[list[dict[str, Any]], list[dict[str, Any]], str]:
    url, pub, jwt = _get_supabase_jwt()
    if not url or not pub or not jwt:
        return [], [], "unconfigured"
    headers = {"apikey": pub, "Authorization": f"Bearer {jwt}", "Accept": "application/json"}
    try:
        with httpx.Client(timeout=20.0) as client:
            rv = client.get(
                f"{url}/rest/v1/douyin_videos",
                headers=headers,
                params={
                    "select": "aweme_id,short_code,niche,source_kind,source_query,author_sec_uid,author_name,author_followers,title,summary_vi,hook_vi,duration_seconds,published_at,share_url,cover_url,latest_digg_count,status,tiktok_video_id,first_seen_at,updated_at",
                    "order": "published_at.desc.nullslast,first_seen_at.desc",
                    "limit": "600",
                },
            )
            rv.raise_for_status()
            videos = rv.json() if isinstance(rv.json(), list) else []

            rr = client.get(
                f"{url}/rest/v1/douyin_crawl_runs",
                headers=headers,
                params={
                    "select": "id,run_kind,status,videos_seen,shortlisted_count,notes,started_at,finished_at",
                    "order": "started_at.desc",
                    "limit": "200",
                },
            )
            runs = rr.json() if rr.status_code == 200 and isinstance(rr.json(), list) else []
            return videos, runs, "supabase"
    except Exception as exc:
        return [], [], f"supabase_error:{str(exc)[:120]}"


def _fetch_from_sqlite() -> tuple[list[dict[str, Any]], list[dict[str, Any]], str]:
    if not SQLITE_PATH.exists():
        return [], [], "empty"
    try:
        conn = sqlite3.connect(str(SQLITE_PATH))
        conn.row_factory = sqlite3.Row
        videos = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM douyin_videos ORDER BY COALESCE(published_at, first_seen_at) DESC LIMIT 600"
            ).fetchall()
        ]
        runs = [
            dict(r)
            for r in conn.execute("SELECT * FROM douyin_crawl_runs ORDER BY started_at DESC LIMIT 200").fetchall()
        ]
        conn.close()
        return videos, runs, "sqlite"
    except Exception:
        return [], [], "empty"


def _parse_req_count_from_notes(notes: Any) -> int:
    m = re.search(r"\breq=(\d+)\b", str(notes or ""))
    return int(m.group(1)) if m else 0


def build_douyin_dashboard_payload() -> dict[str, Any]:
    """Tổng hợp toàn bộ dữ liệu cho Tab 4 Douyin Studio (Manifest + 3 cụm chủ đề + 3 section kho video + chi phí TikHub)."""
    seed_cfg = _load_yaml(SEED_YAML)
    scoring_cfg = _load_yaml(SCORING_YAML)
    budget_file = _load_json(BUDGET_JSON)
    cursors_file = _load_json(CURSORS_JSON)

    raw_clusters = seed_cfg.get("clusters") if isinstance(seed_cfg.get("clusters"), dict) else {}
    clusters_meta: dict[str, dict[str, Any]] = {}
    for cid, meta in (raw_clusters or DEFAULT_CLUSTERS).items():
        base = DEFAULT_CLUSTERS.get(cid, {})
        clusters_meta[cid] = {
            "id": cid,
            "label": str(meta.get("label") or base.get("label") or cid),
            "emoji": str(meta.get("emoji") or base.get("emoji") or "🎬"),
            "color": str(meta.get("color") or base.get("color") or "#FFDC58"),
            "description": str(meta.get("description") or base.get("description") or ""),
        }

    raw_channels = [c for c in (seed_cfg.get("channels") or []) if isinstance(c, dict) and c.get("active", True)]

    videos, runs, source_backend = _fetch_from_supabase()
    if source_backend != "supabase":
        sq_v, sq_r, sq_src = _fetch_from_sqlite()
        if sq_v or sq_r:
            videos, runs, source_backend = sq_v, sq_r, sq_src

    # Map nhanh sec_user_id & tên kênh -> metadata manifest
    ch_by_uid: dict[str, dict[str, Any]] = {}
    ch_by_name: dict[str, dict[str, Any]] = {}
    channel_rows: list[dict[str, Any]] = []
    for ch in raw_channels:
        sec_uid = str(ch.get("sec_user_id") or "").strip()
        name = str(ch.get("name") or "").strip()
        cluster_id = str(ch.get("cluster") or "life_aff").strip()
        if cluster_id not in clusters_meta:
            clusters_meta[cluster_id] = {
                "id": cluster_id,
                "label": cluster_id,
                "emoji": "🎬",
                "color": "#C4A1FF",
                "description": "",
            }
        cur_info = cursors_file.get(f"{sec_uid}:0") or {}
        entry = {
            "id": sec_uid or name,
            "name": name,
            "name_vi": str(ch.get("name_vi") or name),
            "cluster": cluster_id,
            "niche": str(ch.get("niche") or ""),
            "content_summary_vi": str(ch.get("content_summary_vi") or ""),
            "voice_hint": str(ch.get("voice_hint") or "nam_hong_bien"),
            "slot": str(ch.get("slot") or ""),
            "sec_user_id": sec_uid,
            "douyin_url": f"https://www.douyin.com/user/{sec_uid}" if sec_uid else "",
            "max_videos": int(ch.get("max_videos") or 20),
            "pages_fetched": int(cur_info.get("pages_fetched") or 0),
            "has_more": cur_info.get("has_more", True),
            "rendered_count": 0,
            "inbox_count": 0,
            "rejected_count": 0,
            "total_count": 0,
        }
        channel_rows.append(entry)
        if sec_uid:
            ch_by_uid[sec_uid] = entry
        if name:
            ch_by_name[name.lower()] = entry

    # Chuẩn hóa từng video & gắn về đúng kênh + đúng 1 trong 3 bucket (rendered / inbox / rejected)
    norm_videos: list[dict[str, Any]] = []
    totals = {"rendered": 0, "inbox": 0, "rejected": 0}
    for v in videos:
        uid = str(v.get("author_sec_uid") or v.get("source_query") or "").strip()
        aname = str(v.get("author_name") or "").strip()
        matched_ch = ch_by_uid.get(uid) or ch_by_name.get(aname.lower())
        bucket = _bucket_for_status(str(v.get("status") or "discovered"))
        totals[bucket] += 1

        if matched_ch is not None:
            matched_ch["total_count"] += 1
            matched_ch[f"{bucket}_count"] += 1

        aweme_id = str(v.get("aweme_id") or "")
        share_url = str(v.get("share_url") or "").strip()
        if not share_url and aweme_id:
            share_url = f"https://www.douyin.com/video/{aweme_id}"
        tiktok_id = str(v.get("tiktok_video_id") or "").strip()

        norm_videos.append(
            {
                "aweme_id": aweme_id,
                "short_code": str(v.get("short_code") or aweme_id),
                "bucket": bucket,
                "status": str(v.get("status") or "discovered"),
                "channel_id": matched_ch["id"] if matched_ch else (uid or aname),
                "channel_name": matched_ch["name"] if matched_ch else (aname or "Khác"),
                "channel_name_vi": matched_ch["name_vi"] if matched_ch else (aname or "Nguồn ngoài manifest"),
                "cluster": matched_ch["cluster"] if matched_ch else "other",
                "title": str(v.get("title") or ""),
                "summary_vi": str(v.get("summary_vi") or v.get("hook_vi") or v.get("title") or "Chưa có tiêu đề"),
                "duration_seconds": v.get("duration_seconds"),
                "published_at": v.get("published_at") or v.get("first_seen_at"),
                "share_url": share_url,
                "cover_url": v.get("cover_url"),
                "latest_digg_count": int(v.get("latest_digg_count") or 0),
                "tiktok_video_id": tiktok_id or None,
                "tiktok_url": f"https://www.tiktok.com/@_/video/{tiktok_id}" if tiktok_id else None,
            }
        )

    # Gom kênh theo cụm chủ đề (Khối 2+3 gộp gọn -> bấm expand cụm ra thẳng các kênh!)
    cluster_list: list[dict[str, Any]] = []
    for cid, cmeta in clusters_meta.items():
        ch_in_cluster = [c for c in channel_rows if c["cluster"] == cid]
        cluster_list.append(
            {
                **cmeta,
                "channel_count": len(ch_in_cluster),
                "rendered_count": sum(c["rendered_count"] for c in ch_in_cluster),
                "inbox_count": sum(c["inbox_count"] for c in ch_in_cluster),
                "rejected_count": sum(c["rejected_count"] for c in ch_in_cluster),
                "total_count": sum(c["total_count"] for c in ch_in_cluster),
                "channels": ch_in_cluster,
            }
        )

    # Tính chi phí & request TikHub đã dùng (tổng hợp cả Supabase crawl_runs + local tikhub_budget.json)
    runs_req_sum = sum(_parse_req_count_from_notes(r.get("notes")) for r in runs)
    today_used = int(budget_file.get("used") or 0)
    today_date = str(budget_file.get("date") or "")
    daily_max = int((scoring_cfg.get("budget") or {}).get("daily_max_requests", 30))
    total_requests = max(runs_req_sum, today_used)
    est_cost_usd = round(total_requests * TIKHUB_UNIT_COST_USD, 3)
    today_cost_usd = round(today_used * TIKHUB_UNIT_COST_USD, 3)
    last_crawl_at = runs[0].get("started_at") if runs else None

    return {
        "source": source_backend,
        "updated_at": time.time(),
        "kpis": {
            "total_channels": len(channel_rows),
            "total_clusters": len(cluster_list),
            "rendered_videos": totals["rendered"],
            "inbox_videos": totals["inbox"],
            "rejected_videos": totals["rejected"],
            "total_videos": len(norm_videos),
            "requests_total": total_requests,
            "requests_today": today_used,
            "daily_max_requests": daily_max,
            "budget_date": today_date,
            "estimated_cost_usd": est_cost_usd,
            "today_cost_usd": today_cost_usd,
            "unit_cost_usd": TIKHUB_UNIT_COST_USD,
            "last_crawl_at": last_crawl_at,
        },
        "clusters": cluster_list,
        "videos": norm_videos,
    }


@router.get("")
async def get_douyin_dashboard():
    return await asyncio.to_thread(build_douyin_dashboard_payload)


class StatusUpdateBody(BaseModel):
    status: str


def _update_video_status_sync(aweme_id: str, new_status: str) -> dict[str, Any]:
    allowed = {"discovered", "rejected", "preview_sent", "published", "approved"}
    st = new_status.strip().lower()
    if st not in allowed:
        raise HTTPException(422, f"Trạng thái không hợp lệ: {new_status}")

    url, pub, jwt = _get_supabase_jwt()
    if url and pub and jwt:
        headers = {
            "apikey": pub,
            "Authorization": f"Bearer {jwt}",
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        }
        with httpx.Client(timeout=15.0) as client:
            resp = client.patch(
                f"{url}/rest/v1/douyin_videos",
                headers=headers,
                params={"aweme_id": f"eq.{aweme_id}"},
                json={"status": st},
            )
            if resp.status_code >= 400:
                raise HTTPException(502, f"Không cập nhật được Supabase: {resp.text[:160]}")
        return {"ok": True, "aweme_id": aweme_id, "status": st, "bucket": _bucket_for_status(st)}

    if SQLITE_PATH.exists():
        conn = sqlite3.connect(str(SQLITE_PATH))
        conn.execute("UPDATE douyin_videos SET status = ? WHERE aweme_id = ?", (st, aweme_id))
        conn.commit()
        conn.close()
        return {"ok": True, "aweme_id": aweme_id, "status": st, "bucket": _bucket_for_status(st)}

    raise HTTPException(503, "Chưa kết nối kho Supabase hoặc SQLite Douyin.")


@router.patch("/videos/{aweme_id}/status")
async def patch_douyin_video_status(aweme_id: str, body: StatusUpdateBody):
    return await asyncio.to_thread(_update_video_status_sync, aweme_id, body.status)
