"""Tầng 2: Bộ chấm điểm thuần toán học (KHÔNG dùng AI lọc), mở trần điểm log, dịch tiêu đề tiếng Việt vào Supabase."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
from typing import Any, Optional

import httpx

from .config import DouyinSettings
from .supabase_store import BaseDouyinStore


def _parse_dt(val: Any) -> Optional[datetime]:
    if not val:
        return None
    if isinstance(val, datetime):
        return val if val.tzinfo else val.replace(tzinfo=timezone.utc)
    try:
        dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def compute_weighted_engagement(
    digg: int,
    comment: int,
    collect: int,
    share: int,
    weights: dict[str, float],
) -> float:
    """Tính điểm tương tác có trọng số sát thuật toán Douyin (Share > Comment > Collect > Like)."""
    return round(
        share * float(weights.get("share", 5.0))
        + comment * float(weights.get("comment", 3.0))
        + collect * float(weights.get("collect", 2.0))
        + digg * float(weights.get("digg", 1.0)),
        2,
    )


def compute_window_velocity(
    snapshots: list[dict[str, Any]],
    current_e: float,
    now: datetime,
    window_hours: float,
    published_at: Optional[datetime] = None,
) -> float:
    """Tính tốc độ tăng trưởng điểm tương tác mỗi giờ trong khung thời gian (1h / 24h / 168h)."""
    target_time = now - timedelta(hours=window_hours)

    dated: list[tuple[datetime, float]] = []
    for snap in snapshots:
        dt = _parse_dt(snap.get("captured_at"))
        if dt is None:
            continue
        dated.append((dt, float(snap.get("weighted_engagement", 0.0))))
    dated.sort(key=lambda x: x[0])

    baseline: Optional[tuple[datetime, float]] = None
    for dt, val in dated:
        if dt <= target_time:
            baseline = (dt, val)
        else:
            break
    if baseline is None and len(dated) >= 2:
        baseline = dated[0]

    if baseline is not None:
        dt_base, e_base = baseline
        delta_hours = max(0.25, (now - dt_base).total_seconds() / 3600.0)
        delta_e = max(0.0, current_e - e_base)
        return round(delta_e / delta_hours, 2)

    if published_at is not None:
        age_hours = max(0.5, (now - published_at).total_seconds() / 3600.0)
        if age_hours <= window_hours * 1.5:
            return round(current_e / age_hours, 2)
    return 0.0


def detect_breakout(snapshots: list[dict[str, Any]], current_e: float, multiplier: float = 2.5) -> bool:
    """Phát hiện video từng quét trước đó nhưng vừa phất lên gấp >= multiplier lần."""
    if len(snapshots) < 2 or current_e <= 0:
        return False
    earliest_e = float(snapshots[0].get("weighted_engagement") or 0.0)
    if earliest_e <= 0:
        return False
    return (current_e / earliest_e) >= max(1.5, float(multiplier))


def score_video(
    video: dict[str, Any],
    snapshots: list[dict[str, Any]],
    scoring_cfg: dict[str, Any],
    *,
    now: Optional[datetime] = None,
) -> dict[str, Any]:
    """Chấm điểm thuần toán học (thang log không kẹp trần 200; không giới hạn trần thời lượng)."""
    now = now or datetime.now(timezone.utc)
    weights = scoring_cfg.get("weights") or {}
    comp = scoring_cfg.get("composite_weights") or {}
    thresholds = scoring_cfg.get("thresholds") or {}

    digg = int(video.get("latest_digg_count") or 0)
    comment = int(video.get("latest_comment_count") or 0)
    collect = int(video.get("latest_collect_count") or 0)
    share = int(video.get("latest_share_count") or 0)
    play = int(video.get("latest_play_count") or 0)
    followers = int(video.get("author_followers") or 0)
    published_at = _parse_dt(video.get("published_at"))

    current_e = compute_weighted_engagement(digg, comment, collect, share, weights)
    v_1h = compute_window_velocity(snapshots, current_e, now, 1.0, published_at)
    v_24h = compute_window_velocity(snapshots, current_e, now, 24.0, published_at)
    v_7d = compute_window_velocity(snapshots, current_e, now, 168.0, published_at)

    low_fan_ratio = round(digg / max(followers, 1000), 4)
    deep_engage_ratio = round((share + comment + collect) / max(digg, 1), 4)
    breakout = detect_breakout(
        snapshots,
        current_e,
        multiplier=float(thresholds.get("breakout_multiplier", 2.5)),
    )

    # Thang log mượt KHÔNG BAO GIỜ kẹp trần hòa điểm 200 như bản cũ
    s_v1h = math.log1p(max(0.0, v_1h)) * 100.0
    s_v24h = math.log1p(max(0.0, v_24h)) * 100.0
    s_lfr = math.log1p(max(0.0, low_fan_ratio)) * 160.0
    s_der = math.log1p(max(0.0, deep_engage_ratio) * 10.0) * 140.0
    # Tín hiệu nền giúp tách hạng rõ ngay ở lượt quét đầu tiên (khi velocity chưa có 2 snapshot)
    s_base = math.log1p(max(0.0, current_e) + max(0.0, play) * 0.05) * 65.0

    # Cộng điểm nhẹ cho clip có thời lượng đầy đủ (>= 30s) để ưu tiên video có nội dung dubbing tốt
    dur = video.get("duration_seconds")
    dur_bonus = min(20.0, math.log1p(max(0, int(dur) - 25)) * 5.0) if dur and int(dur) >= 30 else 0.0

    viral_score = round(
        s_v1h * float(comp.get("velocity_1h", 0.35))
        + s_v24h * float(comp.get("velocity_24h", 0.25))
        + s_lfr * float(comp.get("low_fan_bonus", 0.20))
        + s_der * float(comp.get("deep_engage_bonus", 0.10))
        + s_base * float(comp.get("base_scale_bonus", 0.10))
        + dur_bonus
        + (75.0 if breakout else 0.0),
        2,
    )

    badges: list[str] = []
    if breakout:
        badges.append("🚀 Bùng nổ lại")
    if low_fan_ratio >= float(thresholds.get("low_fan_ratio_highlight", 0.5)):
        badges.append("🔥 Kênh nhỏ nổ view")
    if deep_engage_ratio >= float(thresholds.get("deep_engage_highlight", 0.12)):
        badges.append("💎 Tương tác sâu")
    if v_1h >= 500:
        badges.append("⚡ Đang vọt 1h")

    min_digg = int(thresholds.get("min_digg_count") or 0)
    max_age_raw = thresholds.get("max_video_age_hours")
    min_dur = int(thresholds.get("min_duration_sec") or 0)
    max_dur_raw = thresholds.get("max_duration_sec")  # None = không giới hạn trần thời lượng!
    require_duration = bool(thresholds.get("require_duration", True))
    require_title = bool(thresholds.get("require_title", True))
    lfr_min = float(thresholds.get("low_fan_ratio_min") or 0.0)
    exclude_kws = [str(k).strip().lower() for k in (thresholds.get("exclude_title_keywords") or []) if str(k).strip()]

    # Chế độ KÊNH CHỈ ĐỊNH (source_kind == "channel"): bỏ toàn bộ tiêu chí lọc gắt — kênh đã tự tay chọn là lấy thẳng!
    is_channel_video = str(video.get("source_kind") or "").strip().lower() == "channel"
    if is_channel_video:
        eligible = True
    else:
        title_ok = True
        if require_title and not (str(video.get("title") or "").strip() or str(video.get("summary_vi") or "").strip()):
            title_ok = False

        age_ok = True
        if max_age_raw is not None and published_at is not None:
            age_hours = (now - published_at).total_seconds() / 3600.0
            age_ok = age_hours <= float(max_age_raw)

        dur_ok = True
        if dur is None:
            if require_duration and min_dur > 0:
                dur_ok = False
        else:
            dur_int = int(dur)
            if dur_int < min_dur:
                dur_ok = False
            if max_dur_raw is not None and dur_int > int(max_dur_raw):
                dur_ok = False

        haystack = " ".join(
            [
                str(video.get("title") or ""),
                str(video.get("summary_vi") or ""),
                " ".join(str(t) for t in (video.get("hashtags") or [])),
            ]
        ).lower()
        blocked_kw = any(kw in haystack for kw in exclude_kws)

        eligible = title_ok and (not blocked_kw) and digg >= min_digg and low_fan_ratio >= lfr_min and age_ok and dur_ok

    return {
        "weighted_engagement": current_e,
        "velocity_1h": v_1h,
        "velocity_24h": v_24h,
        "velocity_7d": v_7d,
        "low_fan_ratio": low_fan_ratio,
        "deep_engage_ratio": deep_engage_ratio,
        "viral_score": viral_score,
        "breakout": breakout,
        "badges": badges,
        "eligible": eligible,
    }


def translate_titles_batch(
    videos: list[dict[str, Any]],
    settings: DouyinSettings,
) -> dict[str, str]:
    """CHỈ dịch nghĩa tiêu đề Trung -> Việt vào summary_vi trên Supabase (TUYỆT ĐỐI KHÔNG lọc hay chấm điểm)."""
    if not videos or not settings.gemini_api_key:
        return {}
    need = [
        {"aweme_id": str(v["aweme_id"]), "title": str(v.get("title") or "").strip()[:200]}
        for v in videos
        if not v.get("summary_vi") and str(v.get("title") or "").strip()
    ]
    if not need:
        return {}

    translated_all: dict[str, str] = {}
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.gemini_model}:generateContent"
    )
    # Chia batch 30 câu/lần để bản dịch đầy đủ, không bị cắt JSON
    for start in range(0, len(need), 30):
        chunk = need[start : start + 30]
        prompt = (
            "Dịch chính xác các tiêu đề video Douyin sau từ tiếng Trung sang tiếng Việt tự nhiên, ngắn gọn.\n"
            "Chỉ dịch nguyên nghĩa, KHÔNG bỏ bớt mục nào, KHÔNG đánh giá hay bình luận.\n"
            'Trả về DUY NHẤT một JSON object dạng {"<aweme_id>": "<tiêu đề tiếng Việt>"}.\n'
            f"Danh sách:\n{json.dumps(chunk, ensure_ascii=False)}"
        )
        try:
            with httpx.Client(timeout=45.0) as client:
                resp = client.post(
                    url,
                    params={"key": settings.gemini_api_key},
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
                    },
                )
                resp.raise_for_status()
                body = resp.json()
            raw_text = (
                body.get("candidates", [{}])[0]
                .get("content", {})
                .get("parts", [{}])[0]
                .get("text", "{}")
            )
            parsed = json.loads(raw_text)
            if isinstance(parsed, dict):
                for k, v in parsed.items():
                    if str(v).strip():
                        translated_all[str(k)] = str(v).strip()[:240]
        except Exception:
            continue
    return translated_all


def recompute_scores_and_shortlist(
    store: BaseDouyinStore,
    settings: DouyinSettings,
    *,
    shortlist_limit: Optional[int] = None,
    batch_aweme_ids: Optional[set[str]] = None,
) -> list[dict[str, Any]]:
    """Chấm điểm thuần toán học cho toàn bộ ứng viên; chỉ dịch tiếng Việt vào summary_vi, không dùng AI lọc."""
    now = datetime.now(timezone.utc)
    since_7d = (now - timedelta(days=8)).isoformat()
    short_cfg = settings.scoring_cfg.get("shortlist") or {}
    only_batch = bool(short_cfg.get("only_current_batch", True)) and (batch_aweme_ids is not None)
    if only_batch and not batch_aweme_ids:
        return []

    candidates = store.list_videos(
        statuses=["discovered", "shortlisted", "awaiting_review"],
        limit=300,
    )

    pool: list[dict[str, Any]] = []
    all_updated: list[dict[str, Any]] = []
    for video in candidates:
        aweme_id = str(video["aweme_id"])
        if only_batch and batch_aweme_ids is not None and aweme_id not in batch_aweme_ids:
            continue
        snaps = store.get_snapshots_since(aweme_id, since_7d)
        metrics = score_video(video, snaps, settings.scoring_cfg, now=now)
        patch = {
            "weighted_engagement": metrics["weighted_engagement"],
            "velocity_1h": metrics["velocity_1h"],
            "velocity_24h": metrics["velocity_24h"],
            "velocity_7d": metrics["velocity_7d"],
            "low_fan_ratio": metrics["low_fan_ratio"],
            "deep_engage_ratio": metrics["deep_engage_ratio"],
            "viral_score": metrics["viral_score"],
        }
        updated = store.update_video_fields(aweme_id, patch) or {**video, **patch}
        updated["_badges"] = metrics["badges"]
        updated["_breakout"] = metrics["breakout"]
        all_updated.append(updated)

        status = str(updated.get("status") or "discovered")
        if metrics["eligible"] and (status == "discovered" or (status == "awaiting_review" and metrics["breakout"])):
            pool.append(updated)

    # Nếu toàn bộ pool là video từ kênh chỉ định -> xếp theo mới nhất trước (không cần lọc điểm gắt)
    if pool and all(str(x.get("source_kind") or "") == "channel" for x in pool):
        pool.sort(
            key=lambda x: (str(x.get("published_at") or ""), float(x.get("weighted_engagement") or 0)),
            reverse=True,
        )
    else:
        pool.sort(key=lambda x: float(x.get("viral_score") or 0), reverse=True)
    top_n = shortlist_limit or int(short_cfg.get("top_n", 5))
    selected = pool[:top_n]

    # Chỉ dịch nghĩa tiêu đề sang tiếng Việt lưu vào summary_vi trên Supabase (để Dashboard đọc tiếng Việt)
    if bool(short_cfg.get("translate_titles", True)):
        to_translate = all_updated if bool(short_cfg.get("translate_all_crawled", True)) else selected
        vi_map = translate_titles_batch(to_translate, settings)
        for item in to_translate:
            aid = str(item["aweme_id"])
            if aid in vi_map:
                store.update_video_fields(aid, {"summary_vi": vi_map[aid]})
                item["summary_vi"] = vi_map[aid]

    newly_shortlisted: list[dict[str, Any]] = []
    for item in selected:
        upd = store.update_video_fields(str(item["aweme_id"]), {"status": "shortlisted"}) or item
        upd["_badges"] = item.get("_badges", [])
        upd["_breakout"] = item.get("_breakout", False)
        newly_shortlisted.append(upd)
    return newly_shortlisted


def generate_period_report(
    store: BaseDouyinStore,
    settings: DouyinSettings,
    *,
    window: str = "daily",
    out_dir: Optional[Path] = None,
) -> dict[str, Any]:
    """Tạo báo cáo phân tích video / kênh / dạng content đang hot theo khung hourly / daily / weekly."""
    now = datetime.now(timezone.utc)
    hours_map = {"hourly": 2, "daily": 24, "weekly": 168}
    hours = hours_map.get(window, 24)
    since_iso = (now - timedelta(hours=hours)).isoformat()

    all_videos = store.list_videos(limit=300)
    vel_key = {"hourly": "velocity_1h", "daily": "velocity_24h", "weekly": "velocity_7d"}.get(
        window, "velocity_24h"
    )
    ranked = sorted(
        all_videos,
        key=lambda v: (float(v.get("viral_score") or 0), float(v.get(vel_key) or 0)),
        reverse=True,
    )
    top_n = max(10, int((settings.scoring_cfg.get("shortlist") or {}).get("top_n", 5)))
    top_videos = ranked[:top_n]

    niche_counter: Counter[str] = Counter()
    tag_counter: Counter[str] = Counter()
    author_scores: dict[str, dict[str, Any]] = {}
    for v in ranked[:60]:
        niche_counter[str(v.get("niche") or "all")] += 1
        for tag in v.get("hashtags") or []:
            tag_counter[str(tag)] += 1
        author = str(v.get("author_name") or "unknown")
        entry = author_scores.setdefault(
            author,
            {
                "author_name": author,
                "followers": int(v.get("author_followers") or 0),
                "video_count": 0,
                "max_lfr": 0.0,
                "sum_viral": 0.0,
            },
        )
        entry["video_count"] += 1
        entry["max_lfr"] = max(entry["max_lfr"], float(v.get("low_fan_ratio") or 0))
        entry["sum_viral"] = round(entry["sum_viral"] + float(v.get("viral_score") or 0), 2)

    top_creators = sorted(
        author_scores.values(), key=lambda x: (x["max_lfr"], x["sum_viral"]), reverse=True
    )[:8]

    hot_terms = store.list_hot_terms_since(since_iso)
    seen_words: list[dict[str, Any]] = []
    seen_set: set[str] = set()
    for t in hot_terms:
        w = str(t.get("word") or "")
        if w and w not in seen_set:
            seen_set.add(w)
            seen_words.append(t)
        if len(seen_words) >= 15:
            break

    report = {
        "window": window,
        "generated_at": now.isoformat(),
        "total_tracked_videos": len(all_videos),
        "top_videos": top_videos,
        "top_creators": top_creators,
        "top_niches": niche_counter.most_common(8),
        "top_hashtags": tag_counter.most_common(15),
        "hot_terms": seen_words,
    }

    target_dir = out_dir or (settings.workspace_dir / "reports")
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = now.strftime("%Y%m%d_%H%M")
    md_lines = [
        f"# Douyin Viral Report ({window.upper()}) · {now.strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        f"- Tổng video đang theo dõi: **{len(all_videos)}**",
        f"- Top ngách nổi bật: {', '.join(f'`{k}` ({c})' for k, c in report['top_niches']) or 'Chưa có'}",
        f"- Top hashtag: {', '.join(f'#{k} ({c})' for k, c in report['top_hashtags'][:10]) or 'Chưa có'}",
        "",
        "## Top Video Chuẩn Thuật Toán",
        "",
        "| Mã duyệt | Điểm Viral | Tốc độ | LFR (Kênh nhỏ) | Tim / Share | Thời lượng | Trạng thái | Tiêu đề (VI) |",
        "|---|---:|---:|---:|---|---:|---|---|",
    ]
    for v in top_videos:
        title = str(v.get("summary_vi") or v.get("title") or "").replace("|", " ").replace("\n", " ")[:65]
        md_lines.append(
            f"| `{v.get('short_code')}` | {v.get('viral_score', 0):.1f} | "
            f"{v.get(vel_key, 0):.0f}/h | {v.get('low_fan_ratio', 0):.2f} | "
            f"{v.get('latest_digg_count', 0):,} / {v.get('latest_share_count', 0):,} | "
            f"{v.get('duration_seconds') or '-'}s | `{v.get('status')}` | "
            f"[{title or v.get('aweme_id')}]({v.get('share_url')}) |"
        )

    md_path = target_dir / f"douyin_{window}_{stamp}.md"
    json_path = target_dir / f"douyin_{window}_{stamp}.json"
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    report["markdown_path"] = str(md_path)
    report["json_path"] = str(json_path)
    return report
