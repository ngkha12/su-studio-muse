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

DEFAULT_CLUSTERS: dict[str, dict[str, Any]] = {
    "food": {
        "id": "food",
        "label": "Ẩm thực · Chợ quê & Cổng trường",
        "emoji": "🍜",
        "color": "#FFDC58",
        "description": "Bán đồ ăn mỗi ngày 1 món ở thị trấn, cổng trường, nấu ăn nông thôn & review quán ăn.",
        "sub_niches": {
            "stall": "Bày sạp",
            "countryside_food": "Đồng quê",
            "street_review": "Quán phố",
        },
    },
    "life_aff": {
        "id": "life_aff",
        "label": "Dọn nhà · Review đồ & Đời sống Aff",
        "emoji": "🧹",
        "color": "#88AAEE",
        "description": "Dọn nhà kinh khủng, test đồ thật–giả, unbox công nghệ, chế tạo hài & shipper khám phá.",
        "sub_niches": {
            "extreme_clean": "Dọn nhà",
            "review_unbox": "Review/Unbox",
            "creative_fun": "Chế tạo/Hài",
            "shipper_city": "Shipper",
        },
    },
    "pets": {
        "id": "pets",
        "label": "Thú cưng & Chữa lành",
        "emoji": "🐶",
        "color": "#FF9F9F",
        "description": "Chó mèo đồng quê hài hước, đời sống nhẹ nhàng dễ thương, giải trí chữa lành.",
        "sub_niches": {
            "funny_pets": "Thú hài",
            "cozy_healing": "Chữa lành",
        },
    },
}

router = APIRouter(prefix="/douyin")
_AUTH_TOKEN_CACHE: tuple[str, float] = ("", 0.0)
_TIKHUB_LIVE_CACHE: tuple[dict[str, Any], float] = ({}, 0.0)
_DOTENV_LOADED = False


def _fetch_tikhub_live(*, force_refresh: bool = False) -> dict[str, Any]:
    """Kéo trực tiếp số dư & thống kê sử dụng thật từ TikHub API (cache 3 phút để tránh gọi dày khi F5)."""
    global _TIKHUB_LIVE_CACHE
    _load_dotenv_if_needed()
    api_key = os.getenv("TIKHUB_API_KEY", "").strip()
    base_url = os.getenv("TIKHUB_API_BASE", "https://api.tikhub.io").strip().rstrip("/")
    if not api_key:
        return {"ok": False, "reason": "missing_api_key"}

    now = time.time()
    if not force_refresh and _TIKHUB_LIVE_CACHE[0] and _TIKHUB_LIVE_CACHE[1] > now:
        return _TIKHUB_LIVE_CACHE[0]

    headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}
    out: dict[str, Any] = {
        "ok": False,
        "balance": None,
        "free_credit": None,
        "email": None,
        "api_key_name": None,
        "daily_date": None,
        "daily_usage_usd": None,
        "daily_balance_spend_usd": None,
        "daily_free_credit_spend_usd": None,
        "daily_requests": None,
        "daily_paid_requests": None,
        "last_request_at": None,
        "endpoints": [],
        "fetched_at": now,
    }
    try:
        with httpx.Client(base_url=base_url, headers=headers, timeout=12.0) as client:
            r_info = client.get("/api/v1/tikhub/user/get_user_info")
            if r_info.status_code == 200:
                j_info = r_info.json() or {}
                ud = j_info.get("user_data") if isinstance(j_info.get("user_data"), dict) else (j_info.get("data") or {})
                kd = j_info.get("api_key_data") if isinstance(j_info.get("api_key_data"), dict) else {}
                if ud.get("balance") is not None:
                    out["balance"] = round(float(ud["balance"]), 4)
                if ud.get("free_credit") is not None:
                    out["free_credit"] = round(float(ud["free_credit"]), 4)
                out["email"] = ud.get("email")
                out["api_key_name"] = kd.get("api_key_name")
                out["ok"] = True

            r_usage = client.get("/api/v1/tikhub/user/get_user_daily_usage")
            if r_usage.status_code == 200:
                j_u = r_usage.json() or {}
                du = j_u.get("data") if isinstance(j_u.get("data"), dict) else {}
                out["daily_date"] = du.get("date")
                if du.get("usage") is not None:
                    out["daily_usage_usd"] = round(float(du["usage"]), 4)
                if du.get("balance_usage") is not None:
                    out["daily_balance_spend_usd"] = round(float(du["balance_usage"]), 4)
                if du.get("free_credit_usage") is not None:
                    out["daily_free_credit_spend_usd"] = round(float(du["free_credit_usage"]), 4)
                if du.get("total_request_per_day") is not None:
                    out["daily_requests"] = int(du["total_request_per_day"])
                if du.get("paid_request_per_day") is not None:
                    out["daily_paid_requests"] = int(du["paid_request_per_day"])
                out["last_request_at"] = du.get("last_requests_time")
                uri_counts = du.get("uri_counts") if isinstance(du.get("uri_counts"), dict) else {}
                out["endpoints"] = [
                    {"endpoint": ep, "calls": int(cnt)}
                    for ep, cnt in sorted(uri_counts.items(), key=lambda kv: int(kv[1]), reverse=True)
                ]
                out["ok"] = True
    except Exception as exc:
        out["error"] = str(exc)[:180]

    if out["ok"]:
        _TIKHUB_LIVE_CACHE = (out, now + 180.0)
    return out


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
                    headers={"apikey": pub, "Authorization": f"Bearer {connector_key}"},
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


def _format_run_scope_vi(run: dict[str, Any]) -> str:
    """Chuyển ghi chú đợt quét TikHub sang nhãn tiếng Việt dễ đọc cho bảng theo dõi."""
    notes = str(run.get("notes") or "")
    m = re.search(r"slot=([^;]+)", notes)
    raw_slot = m.group(1).strip() if m else str(run.get("run_kind") or "daily")
    mapping = {
        "all": "Quét toàn bộ 15 kênh",
        "morning": "Quét nhóm Sáng (5 kênh)",
        "noon": "Quét nhóm Trưa (5 kênh)",
        "afternoon": "Quét nhóm Chiều (5 kênh)",
        "weekly": "Quét định kỳ tuần",
        "24h": "Quét bảng xếp hạng 24h",
        "1h": "Quét bảng xếp hạng 1h",
    }
    if raw_slot in mapping:
        return mapping[raw_slot]
    if raw_slot.startswith("search:"):
        return f"Tìm kiếm: {raw_slot[7:].strip()}"
    return f"Đợt quét ({raw_slot})"


def _estimate_run_requests(run: dict[str, Any]) -> int:
    """Đọc chính xác req=<N> trong notes; với các lượt quét cũ chưa có req=, ước tính hợp lý từ videos_seen."""
    notes = str(run.get("notes") or "")
    m = re.search(r"\breq=(\d+)\b", notes)
    if m:
        return int(m.group(1))
    seen = int(run.get("videos_seen") or 0)
    if seen > 0:
        if "slot=all" in notes and seen >= 100:
            return max(15, (seen + 19) // 20)
        return max(1, (seen + 19) // 20)
    return 1 if str(run.get("status") or "").lower() == "ok" else 0


def _pick_newest_diverse(videos: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Chọn video mới nhất theo vòng tròn kênh (tối đa 1 video/kênh mỗi lượt để đảm bảo đa dạng)."""
    ordered = sorted(videos, key=lambda v: str(v.get("published_at") or ""), reverse=True)
    by_channel: dict[str, list[dict[str, Any]]] = {}
    channel_order: list[str] = []
    for v in ordered:
        cid = str(v.get("channel_id") or v.get("channel_name") or "")
        if cid not in by_channel:
            by_channel[cid] = []
            channel_order.append(cid)
        by_channel[cid].append(v)

    picked: list[dict[str, Any]] = []
    while len(picked) < limit and any(by_channel.values()):
        progressed = False
        for cid in channel_order:
            bucket = by_channel[cid]
            if bucket:
                picked.append(bucket.pop(0))
                progressed = True
                if len(picked) >= limit:
                    break
        if not progressed:
            break
    return picked


def _build_proposed_posts(
    cluster_list: list[dict[str, Any]],
    norm_videos: list[dict[str, Any]],
) -> dict[str, Any]:
    """Đề xuất đăng (Proposed Posts): chỉ lấy video MỚI NHẤT trong kho manifest & đảm bảo TÍNH ĐA DẠNG.

    - Ưu tiên cụm nội dung đang có ÍT video đã render nhất (vd đã nhiều thú cưng -> ưu tiên ẩm thực / đời sống).
    - Trải đều từng sub-nội dung & xoay vòng kênh khác nhau, không dồn nhiều tập cùng 1 kênh.
    """
    cluster_by_id = {c["id"]: c for c in cluster_list}
    inbox_manifest = [
        v for v in norm_videos if v.get("bucket") == "inbox" and v.get("cluster") in cluster_by_id
    ]

    # Sắp xếp 3 cụm ưu tiên từ cụm có ít bài đã render nhất -> nhiều nhất (cân bằng tỷ lệ đăng!)
    rendered_counts = {c["id"]: int(c.get("rendered_count") or 0) for c in cluster_list}
    max_rendered = max(rendered_counts.values(), default=0)
    min_rendered = min(rendered_counts.values(), default=0)
    most_rendered_cluster = max(cluster_list, key=lambda c: int(c.get("rendered_count") or 0)) if cluster_list else None

    ranked_clusters = sorted(
        cluster_list,
        key=lambda c: (
            int(c.get("rendered_count") or 0),
            -int(c.get("inbox_count") or 0),
        ),
    )

    by_cluster: list[dict[str, Any]] = []
    per_cluster_queues: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []

    for rank_idx, cl in enumerate(ranked_clusters, start=1):
        cid = cl["id"]
        cl_rendered = int(cl.get("rendered_count") or 0)
        cl_inbox = [v for v in inbox_manifest if v.get("cluster") == cid]

        if max_rendered > min_rendered and cl_rendered < max_rendered and most_rendered_cluster:
            reason = (
                f"Ưu tiên cân bằng · {cl['label'].split('·')[0].strip()} mới dựng {cl_rendered} "
                f"({most_rendered_cluster['label'].split('·')[0].strip()} đã {max_rendered})"
            )
            short_badge = f"⚖️ Ưu tiên cân bằng (đã dựng: {cl_rendered})"
        else:
            reason = "Mới nhất & trải đều từng nhánh nội dung"
            short_badge = "🆕 Mới nhất · Đa dạng"

        sub_meta: dict[str, str] = cl.get("sub_niches") or {}
        sub_order = list(sub_meta.keys())
        for v in cl_inbox:
            sn = str(v.get("sub_niche") or "other")
            if sn not in sub_order:
                sub_order.append(sn)

        sub_entries: list[dict[str, Any]] = []
        sub_queues: list[list[dict[str, Any]]] = []
        for sn in sub_order:
            sn_label = sub_meta.get(sn) or sn
            sn_vids = [v for v in cl_inbox if str(v.get("sub_niche") or "other") == sn]
            sn_picks = _pick_newest_diverse(sn_vids, limit=4)
            annotated = [
                {
                    **item,
                    "cluster_label": cl["label"],
                    "cluster_emoji": cl["emoji"],
                    "cluster_color": cl["color"],
                    "proposal_reason": reason,
                    "proposal_badge": short_badge,
                    "split_hint": bool((item.get("duration_seconds") or 0) >= 120),
                }
                for item in sn_picks
            ]
            sub_entries.append(
                {
                    "id": sn,
                    "label": sn_label,
                    "inbox_count": len(sn_vids),
                    "videos": annotated,
                }
            )
            if annotated:
                sub_queues.append(list(annotated))

        # Trải đều video của cụm theo vòng tròn các sub-nội dung
        cluster_diverse_queue: list[dict[str, Any]] = []
        while any(sub_queues):
            progressed = False
            for q in sub_queues:
                if q:
                    cluster_diverse_queue.append(q.pop(0))
                    progressed = True
            if not progressed:
                break

        per_cluster_queues.append((cl, cluster_diverse_queue))
        by_cluster.append(
            {
                "id": cid,
                "label": cl["label"],
                "emoji": cl["emoji"],
                "color": cl["color"],
                "priority_rank": rank_idx,
                "rendered_count": cl_rendered,
                "inbox_count": len(cl_inbox),
                "balance_note": reason,
                "sub_niches": sub_entries,
                "top_videos": cluster_diverse_queue[:6],
            }
        )

    # Danh sách tổng hợp Cân bằng (Top 9): rút vòng tròn từ cụm ít render nhất trước, tránh trùng kênh
    balanced: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    # Lượt 1: ưu tiên rút 2 bài từ cụm đang thiếu nhất (nếu chênh lệch >= 1), sau đó xoay vòng đều 3 cụm
    if max_rendered > min_rendered and per_cluster_queues:
        top_cl, top_q = per_cluster_queues[0]
        if int(top_cl.get("rendered_count") or 0) == min_rendered and top_q:
            first_item = top_q.pop(0)
            balanced.append(first_item)
            seen_ids.add(first_item["aweme_id"])

    while len(balanced) < 9 and any(q for _, q in per_cluster_queues):
        progressed = False
        for _, q in per_cluster_queues:
            while q and q[0]["aweme_id"] in seen_ids:
                q.pop(0)
            if q:
                item = q.pop(0)
                balanced.append(item)
                seen_ids.add(item["aweme_id"])
                progressed = True
                if len(balanced) >= 9:
                    break
        if not progressed:
            break

    top_priority = ranked_clusters[0] if ranked_clusters else None
    if max_rendered > min_rendered and top_priority and most_rendered_cluster:
        summary_note = (
            f"⚖️ Gợi ý ưu tiên {top_priority['emoji']} {top_priority['label'].split('·')[0].strip()} "
            f"(mới dựng {top_priority['rendered_count']} bài) để cân bằng với "
            f"{most_rendered_cluster['emoji']} {most_rendered_cluster['label'].split('·')[0].strip()} "
            f"(đã dựng {most_rendered_cluster['rendered_count']} bài)."
        )
    else:
        summary_note = "⚖️ Cả 3 chủ đề đang cân bằng — đề xuất tập mới nhất trải đều từng nhánh nội dung và kênh."

    return {
        "summary_note": summary_note,
        "recommended_cluster": top_priority["id"] if top_priority else None,
        "balanced": balanced,
        "by_cluster": by_cluster,
    }


def _parse_exact_cost_from_notes(notes: Any) -> Optional[float]:
    m = re.search(r"\bcost=(\d+(?:\.\d+)?)\b", str(notes or ""))
    return round(float(m.group(1)), 4) if m else None


def build_douyin_dashboard_payload(*, refresh_tikhub: bool = False) -> dict[str, Any]:
    """Tổng hợp toàn bộ dữ liệu cho Tab 4 Douyin Studio (Manifest + 3 cụm chủ đề + 3 section kho video + Proposed Posts + chi phí TikHub)."""
    seed_cfg = _load_yaml(SEED_YAML)
    scoring_cfg = _load_yaml(SCORING_YAML)
    budget_file = _load_json(BUDGET_JSON)
    cursors_file = _load_json(CURSORS_JSON)

    raw_clusters = seed_cfg.get("clusters") if isinstance(seed_cfg.get("clusters"), dict) else {}
    clusters_meta: dict[str, dict[str, Any]] = {}
    for cid, meta in (raw_clusters or DEFAULT_CLUSTERS).items():
        base = DEFAULT_CLUSTERS.get(cid, {})
        raw_sub = meta.get("sub_niches") if isinstance(meta.get("sub_niches"), dict) else (base.get("sub_niches") or {})
        clusters_meta[cid] = {
            "id": cid,
            "label": str(meta.get("label") or base.get("label") or cid),
            "emoji": str(meta.get("emoji") or base.get("emoji") or "🎬"),
            "color": str(meta.get("color") or base.get("color") or "#FFDC58"),
            "description": str(meta.get("description") or base.get("description") or ""),
            "sub_niches": {str(k): str(v) for k, v in raw_sub.items()},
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
                "sub_niches": {},
            }
        sub_niche_id = str(ch.get("sub_niche") or ch.get("niche") or "other").strip()
        sub_niche_label = (clusters_meta[cluster_id].get("sub_niches") or {}).get(sub_niche_id) or sub_niche_id
        cur_info = cursors_file.get(f"{sec_uid}:0") or {}
        entry = {
            "id": sec_uid or name,
            "name": name,
            "name_vi": str(ch.get("name_vi") or name),
            "cluster": cluster_id,
            "sub_niche": sub_niche_id,
            "sub_niche_label": sub_niche_label,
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
                "channel_name_vi": matched_ch["name_vi"] if matched_ch else (aname or "Nguồn ngoài danh sách"),
                "cluster": matched_ch["cluster"] if matched_ch else "other",
                "cluster_emoji": (clusters_meta.get(matched_ch["cluster"]) or {}).get("emoji", "🎬") if matched_ch else "🎬",
                "cluster_color": (clusters_meta.get(matched_ch["cluster"]) or {}).get("color", "#E2E8F0") if matched_ch else "#E2E8F0",
                "sub_niche": matched_ch["sub_niche"] if matched_ch else "other",
                "sub_niche_label": matched_ch["sub_niche_label"] if matched_ch else "Khác",
                "voice_hint": matched_ch["voice_hint"] if matched_ch else "nam_hong_bien",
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

    # Kéo số dư & chi tiêu THẬT trực tiếp từ TikHub API (fallback sang ước tính chỉ khi chưa cấu hình TIKHUB_API_KEY)
    tikhub_live = _fetch_tikhub_live(force_refresh=refresh_tikhub)

    # Tính chi phí & request TikHub (ưu tiên số liệu thật từ TikHub API; log crawl_runs hiển thị lịch sử từng đợt)
    runs_req_sum = sum(_estimate_run_requests(r) for r in runs)
    today_vn = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 7 * 3600))
    runs_today_sum = sum(
        _estimate_run_requests(r)
        for r in runs
        if str(r.get("started_at") or "").startswith(today_vn)
    )
    today_used = (
        int(tikhub_live["daily_requests"])
        if tikhub_live.get("ok") and tikhub_live.get("daily_requests") is not None
        else max(int(budget_file.get("used") or 0), runs_today_sum)
    )
    today_date = str(tikhub_live.get("daily_date") or budget_file.get("date") or today_vn)
    daily_max = int((scoring_cfg.get("budget") or {}).get("daily_max_requests", 30))
    total_requests = max(runs_req_sum, today_used)
    est_cost_usd = round(total_requests * TIKHUB_UNIT_COST_USD, 4)
    today_cost_usd = (
        float(tikhub_live["daily_balance_spend_usd"])
        if tikhub_live.get("ok") and tikhub_live.get("daily_balance_spend_usd") is not None
        else round(today_used * TIKHUB_UNIT_COST_USD, 4)
    )
    last_crawl_at = runs[0].get("started_at") if runs else None

    # Danh sách lịch sử chạy TikHub phục vụ bảng Theo dõi TikHub (expand/collapse)
    tikhub_runs: list[dict[str, Any]] = []
    for idx, r in enumerate(runs[:40]):
        req_n = _estimate_run_requests(r)
        exact_cost = _parse_exact_cost_from_notes(r.get("notes"))
        raw_st = str(r.get("status") or "ok").strip().lower()
        st_vi = "Thành công" if raw_st == "ok" else ("Một phần" if raw_st == "partial" else "Lỗi")
        tikhub_runs.append(
            {
                "id": str(r.get("id") or f"run-{idx}"),
                "started_at": r.get("started_at"),
                "scope_vi": _format_run_scope_vi(r),
                "status": raw_st,
                "status_vi": st_vi,
                "requests": req_n,
                "exact_req": bool(re.search(r"\breq=\d+\b", str(r.get("notes") or ""))),
                "exact_cost": exact_cost is not None,
                "videos_seen": int(r.get("videos_seen") or 0),
                "cost_usd": exact_cost if exact_cost is not None else round(req_n * TIKHUB_UNIT_COST_USD, 4),
            }
        )

    proposed_posts = _build_proposed_posts(cluster_list, norm_videos)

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
            "tikhub_live": bool(tikhub_live.get("ok")),
            "tikhub_balance_usd": tikhub_live.get("balance"),
            "tikhub_free_credit_usd": tikhub_live.get("free_credit"),
            "tikhub_daily_spend_usd": tikhub_live.get("daily_balance_spend_usd"),
            "tikhub_daily_requests": tikhub_live.get("daily_requests"),
            "unit_cost_usd": TIKHUB_UNIT_COST_USD,
            "last_crawl_at": last_crawl_at,
        },
        "clusters": cluster_list,
        "tikhub_live": tikhub_live,
        "tikhub_runs": tikhub_runs,
        "proposed_posts": proposed_posts,
        "videos": norm_videos,
    }


@router.get("")
async def get_douyin_dashboard(refresh: int = 0):
    return await asyncio.to_thread(build_douyin_dashboard_payload, refresh_tikhub=bool(refresh))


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
