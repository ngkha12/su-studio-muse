"""CLI điều phối pipeline Douyin (TikHub-first -> Supabase -> Telegram 1 chạm -> Pre-Dubbing -> Muse AI)."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any, Optional

from .analyzer import (
    compute_weighted_engagement,
    generate_period_report,
    recompute_scores_and_shortlist,
)
from .config import DouyinSettings, parse_window_hours
from .douyin_client import BudgetExceededError, TikHubClient
from .ocr_mask import detect_burned_text_mask, render_masked_video, rescue_whisper_gaps_with_ocr
from .predub import prepare_predub_bundle, split_predub_bundle, translate_and_compress_segments, write_srt
from .studio_editor import (
    build_default_edit_spec,
    get_studio_catalog,
    render_studio_video,
)
from .supabase_store import BaseDouyinStore, build_store
from .telegram_approval import (
    poll_approval_commands,
    send_preview_video,
    send_quick_review_list,
)


def _load_json_overrides(args: argparse.Namespace) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    if getattr(args, "config_file", None):
        raw = Path(args.config_file).read_text(encoding="utf-8")
        loaded = json.loads(raw)
        if isinstance(loaded, dict):
            merged.update(loaded)
    if getattr(args, "config_json", None):
        loaded = json.loads(args.config_json)
        if isinstance(loaded, dict):
            merged.update(loaded)
    return merged


def _resolve_video(store: BaseDouyinStore, identifier: str) -> dict[str, Any]:
    raw = identifier.strip()
    rec = store.get_video(raw) if raw.isdigit() else None
    if rec is None:
        rec = store.get_video_by_short_code(raw)
    if rec is None:
        raise ValueError(f"Không tìm thấy video Douyin khớp mã/ID: {identifier}")
    return rec


def _download_one(
    store: BaseDouyinStore,
    client: TikHubClient,
    settings: DouyinSettings,
    record: dict[str, Any],
) -> Path:
    aweme_id = str(record["aweme_id"])
    short_code = str(record.get("short_code") or aweme_id)
    day_folder = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    dest_dir = settings.workspace_dir / "inbox" / day_folder / short_code
    dest_mp4 = dest_dir / "source.mp4"

    if dest_mp4.exists() and dest_mp4.stat().st_size > 50_000:
        store.update_video_fields(aweme_id, {"local_dir": str(dest_dir)})
        return dest_mp4

    prev_status = str(record.get("status") or "shortlisted")
    store.update_video_fields(aweme_id, {"status": "downloading", "error_message": None})
    try:
        saved = client.download_video(
            aweme_id=aweme_id,
            share_url=str(record.get("share_url") or ""),
            download_url=record.get("download_url"),
            dest_mp4=dest_mp4,
        )
        next_status = "approved" if prev_status == "approved" else "shortlisted"
        store.update_video_fields(
            aweme_id,
            {"status": next_status, "local_dir": str(dest_dir), "error_message": None},
        )
        return saved
    except Exception as exc:
        store.update_video_fields(
            aweme_id,
            {"status": "failed", "error_message": str(exc)[:500]},
        )
        raise


def _trigger_muse_hook(settings: DouyinSettings, bundles: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """Tùy chọn gọi ngay lệnh đánh thức Muse AI (MUSE_TRIGGER_CMD) khi có bundle predub_ready mới."""
    if not bundles or not settings.muse_trigger_cmd:
        return None
    env = dict(**__import__("os").environ)
    env["DOUYIN_READY_BUNDLES_JSON"] = json.dumps(bundles, ensure_ascii=False)
    env["DOUYIN_READY_CODES"] = ",".join(str(b.get("short_code") or "") for b in bundles)
    proc = subprocess.run(
        settings.muse_trigger_cmd,
        shell=True,
        capture_output=True,
        text=True,
        env=env,
        timeout=120,
    )
    return {
        "cmd": settings.muse_trigger_cmd,
        "returncode": proc.returncode,
        "stdout": (proc.stdout or "")[:300],
        "stderr": (proc.stderr or "")[:300],
    }


def cmd_healthcheck(args: argparse.Namespace, settings: DouyinSettings, _overrides: dict[str, Any]) -> dict[str, Any]:
    client = TikHubClient(settings)
    health = client.check_health()
    health["store_configured"] = "supabase" if settings.has_supabase_creds else "sqlite_fallback"
    health["telegram_configured"] = bool(settings.telegram_bot_token and settings.telegram_chat_id)
    health["groq_configured"] = bool(settings.groq_api_key)
    health["gemini_configured"] = bool(settings.gemini_api_key)
    return health


def cmd_budget(_args: argparse.Namespace, settings: DouyinSettings, _overrides: dict[str, Any]) -> dict[str, Any]:
    client = TikHubClient(settings)
    return client.budget.status()


def cmd_tags(args: argparse.Namespace, settings: DouyinSettings, _overrides: dict[str, Any]) -> dict[str, Any]:
    client = TikHubClient(settings)
    tags = client.fetch_content_tags(refresh=bool(getattr(args, "refresh", False)))
    tk_cfg = settings.keywords_cfg.get("tikhub") or {}
    preferred = tk_cfg.get("preferred_tag_names") or []
    matched = client.resolve_billboard_tags(preferred_names=preferred)
    return {
        "total_catalog_tags": len(tags),
        "matched_for_niches": matched,
        "budget": client.budget.status(),
        "tags": tags,
    }


def _resolve_crawl_plan(
    args: argparse.Namespace, settings: DouyinSettings, overrides: dict[str, Any]
) -> dict[str, Any]:
    slots = settings.keywords_cfg.get("slots") or {}
    tk_cfg = settings.keywords_cfg.get("tikhub") or {}
    slot_name = str(overrides.get("slot") or getattr(args, "slot", "") or "").strip().lower()
    slot_cfg = slots.get(slot_name) if slot_name in slots else {}

    raw_windows = overrides.get("windows")
    if raw_windows is None and "date_window" in overrides:
        raw_windows = [overrides["date_window"]]
    if raw_windows is None and getattr(args, "window", None):
        raw_windows = [args.window]
    if raw_windows is None:
        raw_windows = slot_cfg.get("windows") or ["24h"]
    if not isinstance(raw_windows, list):
        raw_windows = [raw_windows]
    windows = [parse_window_hours(w) for w in raw_windows]

    raw_boards = overrides.get("billboards") or slot_cfg.get("billboards") or ["channels"]
    if not isinstance(raw_boards, list):
        raw_boards = [raw_boards]
    billboards = [str(b).strip().lower() for b in raw_boards if str(b).strip()]

    channel_slot = str(
        overrides.get("channel_slot")
        or slot_cfg.get("channel_slot")
        or slot_name
        or "all"
    ).strip().lower()
    raw_ch_names = overrides.get("channel_names")
    channel_names = [str(x).strip() for x in raw_ch_names if str(x).strip()] if isinstance(raw_ch_names, list) else []

    raw_subs = overrides.get("sub_types")
    if raw_subs is None and "sub_type" in overrides:
        raw_subs = [overrides["sub_type"]]
    if raw_subs is None:
        raw_subs = slot_cfg.get("sub_types") or [1004, 1003]
    if not isinstance(raw_subs, list):
        raw_subs = [raw_subs]
    sub_types = [int(s) for s in raw_subs]

    # Giải quyết danh sách search_keywords + bộ lọc duration/sort/publish_time cho chế độ `search`
    has_explicit_preset = bool(overrides.get("preset") or getattr(args, "preset", None))
    if "search_keywords" in overrides and isinstance(overrides["search_keywords"], list):
        search_keywords = [str(k).strip() for k in overrides["search_keywords"] if str(k).strip()]
    elif overrides.get("keyword"):
        search_keywords = [str(overrides["keyword"]).strip()]
    elif has_explicit_preset and tk_cfg.get("search_keywords"):
        search_keywords = [str(k).strip() for k in tk_cfg["search_keywords"] if str(k).strip()]
    elif slot_cfg.get("search_keywords"):
        search_keywords = [str(k).strip() for k in slot_cfg["search_keywords"] if str(k).strip()]
    else:
        search_keywords = [str(k).strip() for k in (tk_cfg.get("search_keywords") or []) if str(k).strip()]

    filter_duration = str(
        overrides.get("filter_duration")
        or (tk_cfg.get("filter_duration") if has_explicit_preset else None)
        or slot_cfg.get("filter_duration")
        or tk_cfg.get("filter_duration")
        or "1-5"
    )
    sort_type = str(
        overrides.get("sort_type")
        or (tk_cfg.get("sort_type") if has_explicit_preset else None)
        or slot_cfg.get("sort_type")
        or tk_cfg.get("sort_type")
        or "1"
    )
    publish_time = str(
        overrides.get("publish_time")
        or (tk_cfg.get("publish_time") if has_explicit_preset else None)
        or slot_cfg.get("publish_time")
        or tk_cfg.get("publish_time")
        or "7"
    )

    slot_tags: Optional[list[Any]] = None
    if not has_explicit_preset and "tags" not in overrides:
        if isinstance(slot_cfg.get("tags"), list) and slot_cfg["tags"]:
            slot_tags = slot_cfg["tags"]

    preset_label = str(overrides.get("preset") or getattr(args, "preset", "") or "").strip()
    run_label = preset_label or slot_name or (f"search:{search_keywords[0]}" if "search" in billboards and search_keywords else f"{windows[0]}h")
    return {
        "windows": windows,
        "billboards": billboards,
        "sub_types": sub_types,
        "search_keywords": search_keywords,
        "filter_duration": filter_duration,
        "sort_type": sort_type,
        "publish_time": publish_time,
        "slot_tags": slot_tags,
        "channel_slot": channel_slot,
        "channel_names": channel_names,
        "run_label": run_label,
    }


def cmd_crawl(args: argparse.Namespace, settings: DouyinSettings, overrides: dict[str, Any]) -> dict[str, Any]:
    if getattr(args, "preset", None):
        settings.apply_json_overrides({"preset": args.preset})
    store = build_store(settings)
    client = TikHubClient(settings)
    _apply_client_run_cap(client, overrides)
    weights = settings.scoring_cfg.get("weights") or {}
    tk_cfg = settings.keywords_cfg.get("tikhub") or {}
    short_cfg = settings.scoring_cfg.get("shortlist") or {}

    plan = _resolve_crawl_plan(args, settings, overrides)
    windows = plan["windows"]
    billboards = plan["billboards"]
    sub_types = plan["sub_types"]
    search_keywords = plan["search_keywords"]
    filter_duration = plan["filter_duration"]
    sort_type = plan["sort_type"]
    publish_time = plan["publish_time"]
    slot_tags = plan["slot_tags"]
    run_label = plan["run_label"]

    page_size = int(tk_cfg.get("page_size", 50))
    keyword = str(tk_cfg.get("keyword") or "")
    niche = str(settings.keywords_cfg.get("default_niche") or "entertainment_series")

    seen_map: dict[str, dict[str, Any]] = {}
    hot_saved = 0
    budget_hit = False
    resolved_tags: list[Any] = []
    bal_before_snap = client.get_balance_snapshot()
    bal_before = bal_before_snap.get("balance") if isinstance(bal_before_snap, dict) else None

    try:
        if "search" in billboards:
            for kw in search_keywords:
                vids = client.search_videos(
                    kw,
                    sort_type=sort_type,
                    publish_time=publish_time,
                    filter_duration=filter_duration,
                    niche=niche,
                )
                for v in vids:
                    seen_map[str(v["aweme_id"])] = v

        if "video_list" in billboards or "low_fan" in billboards:
            explicit = slot_tags if slot_tags is not None else (tk_cfg.get("tags") or [])
            resolved_tags = client.resolve_billboard_tags(
                explicit_tags=explicit,
                preferred_names=tk_cfg.get("preferred_tag_names") or [],
            )

        if "video_list" in billboards:
            for hours in windows:
                for st in sub_types:
                    vids = client.fetch_hot_video_billboard(
                        date_window=hours,
                        sub_type=st,
                        page=1,
                        page_size=page_size,
                        keyword=keyword,
                        tags=resolved_tags,
                        niche=niche,
                    )
                    for v in vids:
                        seen_map[str(v["aweme_id"])] = v

        if "low_fan" in billboards:
            for hours in windows:
                vids = client.fetch_low_fan_billboard(
                    date_window=hours,
                    page=1,
                    page_size=page_size,
                    keyword=keyword,
                    tags=resolved_tags,
                    niche=niche,
                )
                for v in vids:
                    seen_map[str(v["aweme_id"])] = v

        if "rising" in billboards:
            terms, vids = client.fetch_rising_hot(page=1, page_size=page_size, niche=niche)
            hot_saved += store.insert_hot_terms(terms)
            for v in vids:
                seen_map[str(v["aweme_id"])] = v

        # Chế độ CHANNEL-FIRST: kéo tập mới (hoặc đào tập cũ hơn qua --older / channel_mode="older") từ kênh tủ
        if "channels" in billboards:
            ch_slot = plan["channel_slot"]
            ch_filter_names = set(plan["channel_names"])
            ch_mode = (
                "older"
                if getattr(args, "older", False)
                else str(overrides.get("channel_mode") or "latest").strip().lower()
            )
            ch_sort = (
                1
                if getattr(args, "sort_hot", False)
                else overrides.get("channel_sort", 0)
            )
            ch_count_ov = getattr(args, "count", None) or overrides.get("channel_count")
            ch_cursor_ov = overrides.get("max_cursor")
            ch_reset_cursor = bool(overrides.get("reset_cursor", False))
            consecutive_misses = 0
            for ch in settings.channels_cfg.get("channels") or []:
                if not ch.get("active"):
                    continue
                ch_name = str(ch.get("name") or "").strip()
                if ch_filter_names and ch_name not in ch_filter_names:
                    continue
                if not ch_filter_names and ch_slot not in ("", "all") and str(ch.get("slot") or "").lower() != ch_slot:
                    continue
                sec_uid = str(ch.get("sec_user_id") or "").strip()
                if not sec_uid:
                    sec_uid = client.resolve_channel_sec_uid(str(ch.get("query") or ch_name)) or ""
                if not sec_uid:
                    consecutive_misses += 1
                    if consecutive_misses >= 2:
                        client.last_api_diagnostics.append(
                            {"abort": "circuit_breaker", "reason": "2 kênh liên tiếp không tra được sec_user_id — dừng để bảo vệ budget"}
                        )
                        break
                    continue
                consecutive_misses = 0
                vids = client.fetch_user_posts(
                    sec_uid,
                    count=int(ch_count_ov or ch.get("max_videos", 20)),
                    niche=str(ch.get("niche") or niche),
                    mode=ch_mode,
                    sort_type=ch_sort,
                    max_cursor=str(ch_cursor_ov) if ch_cursor_ov is not None else None,
                    reset_cursor=ch_reset_cursor,
                    channel_name=ch_name,
                )
                for v in vids:
                    seen_map[str(v["aweme_id"])] = v
    except BudgetExceededError:
        budget_hit = True

    # Lưu snapshot chỉ cho các video chưa bị rejected/published
    for v in seen_map.values():
        existing = store.get_video(str(v["aweme_id"]))
        if existing and existing.get("status") in ("rejected", "published"):
            continue
        e_score = compute_weighted_engagement(
            int(v.get("latest_digg_count", 0)),
            int(v.get("latest_comment_count", 0)),
            int(v.get("latest_collect_count", 0)),
            int(v.get("latest_share_count", 0)),
            weights,
        )
        v["weighted_engagement"] = e_score
        store.upsert_video(v)
        store.insert_snapshot(
            {
                "aweme_id": v["aweme_id"],
                "digg_count": v.get("latest_digg_count", 0),
                "comment_count": v.get("latest_comment_count", 0),
                "collect_count": v.get("latest_collect_count", 0),
                "share_count": v.get("latest_share_count", 0),
                "play_count": v.get("latest_play_count", 0),
                "author_followers": v.get("author_followers", 0),
                "weighted_engagement": e_score,
            }
        )

    top_n = getattr(args, "limit", None) or int(short_cfg.get("top_n", 5))
    shortlisted = recompute_scores_and_shortlist(
        store,
        settings,
        shortlist_limit=top_n,
        batch_aweme_ids=set(seen_map.keys()),
    )

    preview_mode = str(short_cfg.get("preview_mode", "video"))
    lazy_dl = bool(short_cfg.get("lazy_download_after_approval", False))
    should_download = getattr(args, "download_shortlist", False) or (preview_mode == "video" and not lazy_dl)

    downloaded_codes: list[str] = []
    if should_download and shortlisted:
        refreshed: list[dict[str, Any]] = []
        for item in shortlisted:
            try:
                _download_one(store, client, settings, item)
                downloaded_codes.append(str(item.get("short_code")))
                updated = store.get_video(str(item["aweme_id"])) or item
                updated["_badges"] = item.get("_badges", [])
                updated["_breakout"] = item.get("_breakout", False)
                refreshed.append(updated)
            except BudgetExceededError:
                budget_hit = True
                refreshed.append(item)
                break
            except Exception:
                refreshed.append(item)
        shortlisted = refreshed

    send_tg_override = overrides.get("send_telegram")
    default_send_tg = bool(short_cfg.get("send_telegram_on_crawl", False))
    send_review = (
        bool(send_tg_override)
        if send_tg_override is not None
        else (True if getattr(args, "send_review", False) else default_send_tg)
    )
    tg_result: Optional[dict[str, Any]] = None
    if send_review and shortlisted:
        tg_result = send_quick_review_list(
            store,
            settings,
            videos=shortlisted,
            window=run_label,
            preview_mode=preview_mode,
        )

    run_kind = "weekly" if run_label == "weekly" else ("daily" if 24 in windows else "hourly")
    run_status = "partial" if budget_hit else ("ok" if (seen_map or hot_saved > 0) else "partial")
    bal_after_snap = client.get_balance_snapshot()
    bal_after = bal_after_snap.get("balance") if isinstance(bal_after_snap, dict) else None
    cost_note = ""
    if bal_before is not None and bal_after is not None:
        real_cost = max(0.0, round(bal_before - bal_after, 4))
        cost_note = f"; cost={real_cost:.4f}; bal={bal_after:.4f}"
    store.log_crawl_run(
        run_kind=run_kind,
        status=run_status,
        videos_seen=len(seen_map),
        shortlisted_count=len(shortlisted),
        notes=(
            f"slot={run_label}; req={client.run_requests_used}{cost_note}; "
            f"windows={windows}; hot={hot_saved}; dl={len(downloaded_codes)}; mode={preview_mode}"
        ),
    )

    return {
        "store": store.backend_name,
        "slot": run_label,
        "billboards": billboards,
        "search_keywords": search_keywords if "search" in billboards else [],
        "filter_duration": filter_duration if "search" in billboards else None,
        "windows_hours": windows,
        "sub_types": sub_types,
        "resolved_tags_count": len(resolved_tags),
        "hot_terms_saved": hot_saved,
        "videos_crawled": len(seen_map),
        "channel_pagination": client.last_channel_pagination,
        "shortlisted": [str(v.get("short_code")) for v in shortlisted],
        "downloaded": downloaded_codes,
        "telegram_review": tg_result,
        "api_diagnostics": client.last_api_diagnostics,
        "budget": client.budget.status(),
        "budget_hit": budget_hit,
    }


def cmd_report(args: argparse.Namespace, settings: DouyinSettings, _overrides: dict[str, Any]) -> dict[str, Any]:
    store = build_store(settings)
    report = generate_period_report(store, settings, window=args.window)
    return {
        "store": store.backend_name,
        "window": args.window,
        "total_tracked_videos": report["total_tracked_videos"],
        "top_count": len(report["top_videos"]),
        "markdown_path": report["markdown_path"],
        "json_path": report["json_path"],
    }


def cmd_download(args: argparse.Namespace, settings: DouyinSettings, _overrides: dict[str, Any]) -> dict[str, Any]:
    store = build_store(settings)
    client = TikHubClient(settings)
    rec = _resolve_video(store, args.target)
    mp4_path = _download_one(store, client, settings, rec)
    return {
        "aweme_id": rec["aweme_id"],
        "short_code": rec.get("short_code"),
        "mp4_path": str(mp4_path),
        "budget": client.budget.status(),
    }


def cmd_approval_send(args: argparse.Namespace, settings: DouyinSettings, _overrides: dict[str, Any]) -> dict[str, Any]:
    store = build_store(settings)
    client = TikHubClient(settings)
    short_cfg = settings.scoring_cfg.get("shortlist") or {}
    limit = args.limit or int(short_cfg.get("top_n", 5))
    preview_mode = args.preview_mode or str(short_cfg.get("preview_mode", "video"))

    videos = store.list_videos(statuses=["shortlisted"], limit=limit)
    if not videos and getattr(args, "include_discovered", False):
        # Đẩy luôn các video kênh tủ đã kéo nằm ở trạng thái discovered (0 req TikHub!)
        discovered = [
            v for v in store.list_videos(statuses=["discovered"], limit=60)
            if str(v.get("source_kind") or "") == "channel"
        ]
        discovered.sort(key=lambda x: str(x.get("published_at") or ""), reverse=True)
        selected = discovered[:limit]
        if selected and bool(short_cfg.get("translate_titles", True)):
            from .analyzer import translate_titles_batch
            vi_map = translate_titles_batch(selected, settings)
            for item in selected:
                aid = str(item["aweme_id"])
                if aid in vi_map:
                    store.update_video_fields(aid, {"summary_vi": vi_map[aid]})
                    item["summary_vi"] = vi_map[aid]
        videos = [store.update_video_fields(str(v["aweme_id"]), {"status": "shortlisted"}) or v for v in selected]

    if (args.download_first or preview_mode == "video") and videos:
        refreshed = []
        for v in videos:
            try:
                _download_one(store, client, settings, v)
                refreshed.append(store.get_video(str(v["aweme_id"])) or v)
            except Exception:
                refreshed.append(v)
        videos = refreshed
    if not videos:
        return {"sent": 0, "message": "Không có video nào ở trạng thái shortlisted."}
    res = send_quick_review_list(store, settings, videos=videos, window=args.window, preview_mode=preview_mode)
    return {**res, "codes": [v.get("short_code") for v in videos]}


def cmd_approval_poll(args: argparse.Namespace, settings: DouyinSettings, _overrides: dict[str, Any]) -> dict[str, Any]:
    store = build_store(settings)
    if args.watch:
        while True:
            try:
                res = poll_approval_commands(store, settings, notify=not args.no_notify, long_poll_timeout=25)
                if res["approved"] or res["rejected"]:
                    print(json.dumps(res, ensure_ascii=False), flush=True)
            except KeyboardInterrupt:
                return {"status": "stopped"}
            except Exception as exc:
                print(json.dumps({"poll_error": str(exc)}, ensure_ascii=False), file=sys.stderr, flush=True)
                time.sleep(5)
    return poll_approval_commands(store, settings, notify=not args.no_notify, long_poll_timeout=0)


def _run_predub_for_record(
    store: BaseDouyinStore,
    client: TikHubClient,
    settings: DouyinSettings,
    rec: dict[str, Any],
    *,
    generate_draft_tts: bool = True,
) -> dict[str, Any]:
    aweme_id = str(rec["aweme_id"])
    source_mp4: Optional[Path] = None
    if rec.get("local_dir"):
        cand = Path(str(rec["local_dir"])) / "source.mp4"
        if cand.exists() and cand.stat().st_size > 50_000:
            source_mp4 = cand
    if source_mp4 is None:
        source_mp4 = _download_one(store, client, settings, rec)

    res = prepare_predub_bundle(
        source_mp4=source_mp4,
        video_record=rec,
        settings=settings,
        generate_draft_tts=generate_draft_tts,
    )
    meta = res["meta"]
    store.update_video_fields(
        aweme_id,
        {
            "status": "predub_ready",
            "local_dir": res["bundle_dir"],
            "hook_vi": meta.get("hook_vi") or None,
            "summary_vi": meta.get("summary_vi") or None,
            "error_message": None,
        },
    )
    return res


def cmd_predub(args: argparse.Namespace, settings: DouyinSettings, _overrides: dict[str, Any]) -> dict[str, Any]:
    store = build_store(settings)
    client = TikHubClient(settings)
    rec = _resolve_video(store, args.target)
    return _run_predub_for_record(
        store, client, settings, rec, generate_draft_tts=not args.no_draft_tts
    )


def cmd_split(args: argparse.Namespace, settings: DouyinSettings, overrides: dict[str, Any]) -> dict[str, Any]:
    """Cắt một gói video (ready_for_dub/<DY-CODE> hoặc đường dẫn thư mục) thành nhiều phần độc lập cho Muse AI."""
    target_path = Path(args.target)
    if target_path.is_dir() and (target_path / "source.mp4").exists():
        bundle_dir = target_path
    else:
        store = build_store(settings)
        rec = _resolve_video(store, args.target)
        short_code = str(rec.get("short_code") or rec["aweme_id"])
        ready_dir = settings.workspace_dir / "ready_for_dub" / short_code
        if (ready_dir / "source.mp4").exists():
            bundle_dir = ready_dir
        elif rec.get("local_dir") and (Path(str(rec["local_dir"])) / "source.mp4").exists():
            bundle_dir = Path(str(rec["local_dir"]))
        else:
            raise FileNotFoundError(
                f"Chưa có source.mp4 cho {short_code}. Hãy chạy `predub {short_code}` hoặc `download {short_code}` trước."
            )

    parts = overrides.get("parts") if isinstance(overrides.get("parts"), list) else None
    auto_split = bool(args.auto or overrides.get("auto_split", False))
    target_sec = float(overrides.get("target_part_sec") or args.target_sec)
    min_part_sec = float(overrides.get("min_part_sec") or args.min_sec)
    no_draft = bool(args.no_draft_tts or overrides.get("no_draft_tts", False))

    return split_predub_bundle(
        bundle_dir=bundle_dir,
        settings=settings,
        parts=parts,
        auto_split=auto_split,
        target_part_sec=target_sec,
        min_part_sec=min_part_sec,
        generate_draft_tts=not no_draft,
    )


def cmd_run_approved(args: argparse.Namespace, settings: DouyinSettings, _overrides: dict[str, Any]) -> dict[str, Any]:
    store = build_store(settings)
    client = TikHubClient(settings)

    poll_result: dict[str, list[str]] = {"approved": [], "rejected": []}
    if not args.skip_poll and settings.telegram_bot_token and settings.telegram_chat_id:
        try:
            poll_result = poll_approval_commands(store, settings, notify=True)
        except Exception:
            pass

    approved = store.list_videos(statuses=["approved"], limit=args.limit)
    bundles: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for rec in approved:
        try:
            res = _run_predub_for_record(
                store, client, settings, rec, generate_draft_tts=not args.no_draft_tts
            )
            bundles.append(
                {
                    "short_code": rec.get("short_code"),
                    "aweme_id": rec["aweme_id"],
                    "bundle_dir": res["bundle_dir"],
                    "meta_path": res["meta_path"],
                }
            )
        except Exception as exc:
            store.update_video_fields(
                str(rec["aweme_id"]),
                {"status": "failed", "error_message": str(exc)[:500]},
            )
            errors.append({"short_code": str(rec.get("short_code")), "error": str(exc)})

    hook_res = _trigger_muse_hook(settings, bundles)
    return {
        "polled": poll_result,
        "ready_for_dub": bundles,
        "muse_hook": hook_res,
        "errors": errors,
        "budget": client.budget.status(),
    }


def cmd_preview_send(args: argparse.Namespace, settings: DouyinSettings, _overrides: dict[str, Any]) -> dict[str, Any]:
    store = build_store(settings)
    rec = _resolve_video(store, args.target)
    mp4 = Path(args.mp4)
    send_preview_video(mp4, rec, settings, note=args.note or "")
    store.update_video_fields(str(rec["aweme_id"]), {"status": "preview_sent"})
    return {
        "short_code": rec.get("short_code"),
        "status": "preview_sent",
        "mp4": str(mp4),
    }


def _apply_client_run_cap(client: TikHubClient, overrides: dict[str, Any]) -> None:
    if overrides.get("run_max_requests") is not None:
        client.run_max_requests = max(1, int(overrides["run_max_requests"]))


def cmd_find_channel(args: argparse.Namespace, settings: DouyinSettings, overrides: dict[str, Any]) -> dict[str, Any]:
    """Tìm kênh Douyin lấy `sec_user_id` — tốn ĐÚNG 1 request fetch_user_search & tự lưu cache nếu tìm thấy."""
    client = TikHubClient(settings)
    _apply_client_run_cap(client, overrides)
    hits = client.find_channel(args.query)
    cached = False
    if hits:
        cache = client._load_channel_cache()
        cache[str(args.query).strip()] = hits[0]
        client._save_channel_cache(cache)
        cached = True
    return {
        "query": args.query,
        "count": len(hits),
        "cached": cached,
        "requests_used_this_run": client.run_requests_used,
        "channels": hits[:8],
        "api_diagnostics": client.last_api_diagnostics,
        "budget": client.budget.status(),
    }


def cmd_resolve_channels(args: argparse.Namespace, settings: DouyinSettings, overrides: dict[str, Any]) -> dict[str, Any]:
    """Tra và lưu cache `sec_user_id` cho các kênh trong seed_channels.yaml (có cầu chì dừng ngay nếu 2 kênh liên tiếp miss)."""
    client = TikHubClient(settings)
    _apply_client_run_cap(client, overrides)
    slot_filter = str(args.slot or "all").strip().lower()
    resolved: list[dict[str, Any]] = []
    missing: list[str] = []
    budget_hit = False
    aborted_reason: Optional[str] = None
    consecutive_misses = 0

    for ch in settings.channels_cfg.get("channels") or []:
        if not ch.get("active"):
            continue
        if slot_filter != "all" and str(ch.get("slot") or "").lower() != slot_filter:
            continue
        name = str(ch.get("name") or "")
        query = str(ch.get("query") or name)
        sec_uid = str(ch.get("sec_user_id") or "").strip()
        try:
            if not sec_uid:
                sec_uid = client.resolve_channel_sec_uid(query, refresh=bool(args.refresh)) or ""
        except BudgetExceededError:
            budget_hit = True
            missing.append(name)
            break
        if sec_uid:
            consecutive_misses = 0
            resolved.append({"name": name, "slot": ch.get("slot"), "niche": ch.get("niche"), "sec_user_id": sec_uid})
        else:
            missing.append(name)
            consecutive_misses += 1
            if consecutive_misses >= 2:
                aborted_reason = "Dừng sớm sau 2 kênh liên tiếp không parse được sec_user_id để tránh đốt budget."
                break

    return {
        "slot": slot_filter,
        "resolved_count": len(resolved),
        "missing": missing,
        "resolved": resolved,
        "requests_used_this_run": client.run_requests_used,
        "aborted_reason": aborted_reason,
        "api_diagnostics": client.last_api_diagnostics,
        "budget": client.budget.status(),
        "budget_hit": budget_hit,
    }


def cmd_ocr_mask(args: argparse.Namespace, settings: DouyinSettings, overrides: dict[str, Any]) -> dict[str, Any]:
    """Chạy OCR siết lọc UI -> xuất ocr_mask.json + ocr_mask_preview.jpg (hộp trắng bo tròn sát khung đỏ) + tùy chọn render."""
    target_path = Path(args.target)
    if target_path.is_file():
        video_path = target_path
        out_dir = target_path.parent
    elif target_path.is_dir() and (target_path / "source.mp4").exists():
        video_path = target_path / "source.mp4"
        out_dir = target_path
    else:
        store = build_store(settings)
        rec = _resolve_video(store, args.target)
        short_code = str(rec.get("short_code") or rec["aweme_id"])
        ready_dir = settings.workspace_dir / "ready_for_dub" / short_code
        if (ready_dir / "source.mp4").exists():
            video_path = ready_dir / "source.mp4"
            out_dir = ready_dir
        elif rec.get("local_dir") and (Path(str(rec["local_dir"])) / "source.mp4").exists():
            video_path = Path(str(rec["local_dir"])) / "source.mp4"
            out_dir = Path(str(rec["local_dir"]))
        else:
            raise FileNotFoundError(f"Chưa tìm thấy source.mp4 cho {short_code}.")

    meta_path = out_dir / "meta.json"
    meta_doc: dict[str, Any] = {}
    segments: list[dict[str, Any]] = []
    if meta_path.exists():
        try:
            meta_doc = json.loads(meta_path.read_text(encoding="utf-8"))
            segments = list(meta_doc.get("segments") or [])
        except Exception:
            pass

    style_ov = overrides.get("textbox_style") if isinstance(overrides.get("textbox_style"), dict) else overrides
    res = detect_burned_text_mask(
        video_path=video_path,
        out_dir=out_dir,
        segments=segments,
        sample_fps=float(args.fps),
        style_overrides=style_ov,
        gemini_api_key=settings.gemini_api_key,
        gemini_model=settings.gemini_model,
    )
    data = res.get("data") or {}

    # Tùy chọn `--rescue-gaps`: cứu các câu Whisper bỏ sót trong bundle/part bằng chữ OCR đọc được -> dịch sang tiếng Việt & cập nhật SRT + meta.json!
    rescued_count = 0
    if getattr(args, "rescue_gaps", False) and res.get("aligned_detections"):
        eff_fps = float(data.get("effective_fps") or args.fps or 1.5)
        vid_dur = float((data.get("video") or {}).get("duration_seconds") or 0.0)
        merged_zh, rescued_count = rescue_whisper_gaps_with_ocr(
            segments,
            res["aligned_detections"],
            video_duration=vid_dur,
            sample_fps=eff_fps,
        )
        if rescued_count > 0:
            # Chỉ gọi Gemini dịch riêng các câu mới được cứu hộ (giữ nguyên 100% câu Việt cũ đã có!)
            to_translate = [s for s in merged_zh if s.get("ocr_rescued")]
            if to_translate and settings.gemini_api_key:
                tr = translate_and_compress_segments(
                    to_translate,
                    {"title": meta_doc.get("title_vi") or meta_doc.get("title_zh") or out_dir.name},
                    settings,
                )
                vi_map = {int(s["id"]): str(s.get("text_vi") or s["text_zh"]) for s in tr.get("segments") or []}
                for s in merged_zh:
                    if s.get("ocr_rescued"):
                        s["text_vi"] = vi_map.get(int(s["id"]), s["text_zh"])
            else:
                for s in merged_zh:
                    if not s.get("text_vi"):
                        s["text_vi"] = s["text_zh"]
            write_srt(merged_zh, out_dir / "script_zh.srt", text_key="text_zh")
            write_srt(merged_zh, out_dir / "script_vi.srt", text_key="text_vi")
            meta_doc["segments"] = merged_zh
            meta_doc["ocr_rescued_cues"] = int(meta_doc.get("ocr_rescued_cues") or 0) + rescued_count
            meta_path.write_text(json.dumps(meta_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    masked_mp4: Optional[str] = None
    sub_box = data.get("subtitle_zone_box")
    render_box = sub_box or data.get("header_zone_box") or ((data.get("red_box_covers") or [None])[0])
    if args.render_masked and render_box:
        dst = out_dir / f"source_masked_{args.render_masked}.mp4"
        render_masked_video(
            src_mp4=video_path,
            dst_mp4=dst,
            box=render_box,
            style=args.render_masked,
            textbox_style=data.get("textbox_style"),
            cues=data.get("per_cue_boxes") or None,
            static_boxes=data.get("red_box_covers") or None,
        )
        masked_mp4 = str(dst)

    return {
        "mask_path": res["mask_path"],
        "preview_path": res["preview_path"],
        "masked_mp4": masked_mp4,
        "status": data.get("status"),
        "sampled_frames": data.get("sampled_frames"),
        "effective_fps": data.get("effective_fps"),
        "chinese_blur_spans_count": len(data.get("chinese_blur_spans") or []),
        "dynamic_y_jumps": (data.get("whisper_alignment") or {}).get("dynamic_y_jumps", 0),
        "ocr_rescued_cues": rescued_count,
        "textbox_style": data.get("textbox_style"),
        "red_box_covers": data.get("red_box_covers") or [],
        "subtitle_zone_box": sub_box,
        "header_zone_box": data.get("header_zone_box"),
    }


def _resolve_studio_bundle(target: str, settings: DouyinSettings) -> tuple[Path, Path, str, Optional[dict[str, Any]]]:
    """Xác định (bundle_dir, source_mp4, label, db_record) từ mã DY-XXXXXX, thư mục bundle hoặc file MP4."""
    p = Path(target)
    if p.is_file():
        return p.parent, p, p.stem, None
    if p.is_dir() and (p / "source.mp4").exists():
        return p, p / "source.mp4", p.name, None
    store = build_store(settings)
    rec = _resolve_video(store, target)
    code = str(rec.get("short_code") or rec["aweme_id"])
    ready_dir = settings.workspace_dir / "ready_for_dub" / code
    if (ready_dir / "source.mp4").exists():
        return ready_dir, ready_dir / "source.mp4", code, rec
    if rec.get("local_dir") and (Path(str(rec["local_dir"])) / "source.mp4").exists():
        ld = Path(str(rec["local_dir"]))
        return ld, ld / "source.mp4", code, rec
    raise FileNotFoundError(f"Chưa thấy source.mp4 cho {code}. Hãy chạy `run-approved` hoặc `predub {code}` trước.")


def cmd_studio_catalog(_args: argparse.Namespace, _settings: DouyinSettings, _overrides: dict[str, Any]) -> dict[str, Any]:
    """Liệt kê đủ 6 giọng đọc giống Threads + font + BGM + SFX của Phòng Studio Edit (0 req TikHub)."""
    return get_studio_catalog()


def cmd_studio_init(args: argparse.Namespace, settings: DouyinSettings, overrides: dict[str, Any]) -> dict[str, Any]:
    """Tạo sẵn edit_spec.json chuẩn phòng dựng từ bundle ready_for_dub (tự nạp SRT, OCR, BGM) để Muse chỉnh."""
    bundle_dir, video_path, label, _ = _resolve_studio_bundle(args.target, settings)
    spec = build_default_edit_spec(
        bundle_dir=bundle_dir,
        video_path=video_path,
        target_label=label,
        overrides=overrides,
    )
    out_spec = Path(args.out) if args.out else (bundle_dir / "edit_spec.json")
    out_spec.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "status": "ok",
        "target": label,
        "spec_path": str(out_spec),
        "cues_count": len(spec.get("cues") or []),
        "ocr_static_boxes": len((spec.get("ocr_mask") or {}).get("static_boxes") or []),
        "ocr_per_cue_boxes": len((spec.get("ocr_mask") or {}).get("per_cue_boxes") or []),
        "voice_mode": (spec.get("voice") or {}).get("mode"),
    }


def cmd_studio_render(args: argparse.Namespace, settings: DouyinSettings, overrides: dict[str, Any]) -> dict[str, Any]:
    """Phòng Studio Edit: dựng video thành phẩm 1080x1920 từ edit_spec.json (giữ video gốc sạch, OCR, 6 giọng Threads, auto-ducking)."""
    bundle_dir, video_path, label, rec = _resolve_studio_bundle(args.target, settings)
    spec_path = Path(args.spec) if args.spec else (bundle_dir / "edit_spec.json")
    if spec_path.exists():
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        if overrides:
            from .studio_editor import _deep_merge_dict
            _deep_merge_dict(spec, overrides)
    else:
        spec = build_default_edit_spec(
            bundle_dir=bundle_dir,
            video_path=video_path,
            target_label=label,
            overrides=overrides,
        )
        spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")

    # Shortcut CLI overrides tiện cho Muse
    if args.voice:
        spec.setdefault("voice", {})["mode"] = args.voice
    if getattr(args, "voice_pitch", None) is not None:
        spec.setdefault("voice", {})["pitch"] = float(args.voice_pitch)
    if args.bgm:
        spec.setdefault("audio", {})["bgm_track"] = args.bgm
    if args.speed is not None:
        spec.setdefault("output", {})["speed"] = float(args.speed)
    if args.no_ocr:
        spec.setdefault("ocr_mask", {})["enabled"] = False
    if getattr(args, "no_tts_cache", False):
        spec.setdefault("voice", {})["force_refresh"] = True
    if args.banner:
        hb = spec.setdefault("header_banner", {})
        hb["enabled"] = True
        hb["title"] = args.banner
    if args.badge:
        hb = spec.setdefault("header_banner", {})
        hb["enabled"] = True
        hb["badge"] = args.badge

    if getattr(args, "no_blur_chinese", False):
        spec.setdefault("ocr_mask", {}).setdefault("blur_chinese_layer", {})["enabled"] = False
    if getattr(args, "blur_strength", None) is not None:
        spec.setdefault("ocr_mask", {}).setdefault("blur_chinese_layer", {})["blur_strength"] = int(args.blur_strength)
    if getattr(args, "no_split_cues", False):
        spec.setdefault("ocr_mask", {})["split_long_cues"] = False
        spec.setdefault("ocr_mask", {}).setdefault("global_optimize", {})["split_long_cues"] = False
    if getattr(args, "split_max_chars", None) is not None:
        mc = max(18, int(args.split_max_chars))
        spec.setdefault("ocr_mask", {})["max_chars_per_cue"] = mc
        spec.setdefault("ocr_mask", {}).setdefault("global_optimize", {})["max_chars_per_cue"] = mc

    # Global Optimization cho video narrative: cùng cỡ chữ (mặc định 42px), cùng độ cao, cùng trục Y & cùng màu (KHÔNG ép rộng width!)
    if (
        getattr(args, "optimize_boxes", False)
        or getattr(args, "box_font_size", None) is not None
        or getattr(args, "box_height", None) is not None
        or getattr(args, "box_y", None) is not None
        or getattr(args, "box_bg", None) is not None
        or getattr(args, "box_color", None) is not None
        or getattr(args, "lock_box_width", False)
    ):
        gopt = spec.setdefault("ocr_mask", {}).setdefault("global_optimize", {})
        gopt["enabled"] = True
        if getattr(args, "box_font_size", None) is not None:
            gopt["font_size"] = int(args.box_font_size)
        if getattr(args, "box_height", None) is not None:
            gopt["h"] = int(args.box_height)
        if getattr(args, "box_y", None) is not None:
            gopt["y"] = int(args.box_y)
        if getattr(args, "box_bg", None):
            gopt["bg_color"] = str(args.box_bg)
        if getattr(args, "box_color", None):
            gopt["text_color"] = str(args.box_color)
        if getattr(args, "lock_box_width", False):
            gopt["lock_width"] = True
            gopt["tight_width"] = False

    # Chế độ test nhanh: cắt tùy ý thời điểm & thời lượng video trước khi render (không ghi đè bản _final.mp4!)
    test_start = getattr(args, "test_start", None)
    test_dur = getattr(args, "test_duration", None)
    test_end = getattr(args, "test_end", None)
    if test_start is not None or test_dur is not None or test_end is not None:
        ts_cfg: dict[str, Any] = {"enabled": True, "start": test_start if test_start is not None else 0}
        if test_end is not None:
            ts_cfg["end"] = test_end
        elif test_dur is not None:
            ts_cfg["duration"] = test_dur
        else:
            ts_cfg["duration"] = 15
        spec["test_slice"] = ts_cfg

    # Đọc meta.json trong bundle (và kế thừa từ meta.json cha nếu đây là thư mục split parts/part_XX_PX!)
    bundle_meta: dict[str, Any] = {}
    meta_file = bundle_dir / "meta.json"
    if meta_file.exists():
        try:
            bundle_meta = json.loads(meta_file.read_text(encoding="utf-8"))
        except Exception:
            bundle_meta = {}
    parent_meta_file = bundle_dir.parent.parent / "meta.json"
    if (
        bundle_dir.parent.name == "parts"
        and parent_meta_file.exists()
        and not bundle_meta.get("author_name")
        and not bundle_meta.get("author_sec_uid")
    ):
        try:
            pmeta = json.loads(parent_meta_file.read_text(encoding="utf-8"))
            for mk in ("author_name", "author_sec_uid", "source_query", "niche", "short_code"):
                if pmeta.get(mk) and not bundle_meta.get(mk):
                    bundle_meta[mk] = pmeta[mk]
        except Exception:
            pass

    # Đặt tên file rõ ràng theo mã video gốc + phần (vd DY-2XA4DE_P1_final.mp4 thay vì part_01_P1_final.mp4 dễ đè nhau!)
    parent_code = str(bundle_meta.get("parent_short_code") or "").strip()
    part_lbl = str(bundle_meta.get("part_label") or "").strip()
    file_label = f"{parent_code}_{part_lbl}" if (parent_code and part_lbl and not label.startswith(parent_code)) else label

    is_test_slice = bool((spec.get("test_slice") or {}).get("enabled")) or (
        (spec.get("test_slice") or {}).get("duration") is not None
        or (spec.get("test_slice") or {}).get("end") is not None
    )
    if is_test_slice:
        ts_c = spec.get("test_slice") or {}
        tag_s = str(ts_c.get("start", 0)).replace(":", "m")
        tag_d = str(ts_c.get("duration") or ts_c.get("end") or "15").replace(":", "m")
        default_filename = f"{file_label}_test_{tag_s}_{tag_d}.mp4"
    else:
        default_filename = f"{file_label}_final.mp4"

    flat_output = bool(getattr(args, "flat_output", False))
    route_info: Optional[dict[str, Optional[str]]] = None
    if args.out:
        raw_out = str(args.out).strip()
        p_out = Path(raw_out).expanduser()
        if raw_out.endswith(("/", os.sep)) or p_out.is_dir() or p_out.suffix.lower() != ".mp4":
            if flat_output:
                out_mp4 = p_out / default_filename
            else:
                routed_dir, route_info = settings.resolve_categorized_output_dir(
                    base_dir=p_out, record=rec, meta=bundle_meta, is_test_slice=is_test_slice
                )
                out_mp4 = routed_dir / default_filename
        else:
            out_mp4 = p_out
    else:
        base_out_dir: Optional[Path] = None
        if getattr(args, "out_dir", None):
            base_out_dir = Path(str(args.out_dir)).expanduser()
        elif overrides.get("output_dir"):
            base_out_dir = Path(str(overrides["output_dir"])).expanduser()
        if flat_output:
            out_mp4 = (base_out_dir or settings.done_dir) / default_filename
        else:
            routed_dir, route_info = settings.resolve_categorized_output_dir(
                base_dir=base_out_dir, record=rec, meta=bundle_meta, is_test_slice=is_test_slice
            )
            out_mp4 = routed_dir / default_filename
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    manifest = render_studio_video(
        spec,
        out_mp4=out_mp4,
        work_dir=bundle_dir,
        gemini_api_key=settings.gemini_api_key,
        gemini_model=settings.gemini_model,
    )
    manifest["spec_path"] = str(spec_path)
    if route_info is not None:
        manifest["output_routing"] = route_info

    # KHÔNG tự động ép status='preview_sent' khi render (tránh sai lệch nếu bản dựng nháp/lỗi).
    # Muse AI chủ động chạy `cli.py mark-rendered <DY-CODE>` sau khi kiểm tra thành phẩm đạt chuẩn!
    manifest["supabase_status"] = str(rec.get("status") or "") if rec else None
    manifest["next_step_hint"] = f"Nếu video đạt chuẩn, chạy: .venv/bin/python -m douyin.src.cli mark-rendered {label}"

    if args.send_telegram:
        tg_rec = rec or {"short_code": label, "title": (spec.get("header_banner") or {}).get("title") or label}
        send_preview_video(out_mp4, tg_rec, settings, note=args.note or "Thành phẩm từ Phòng dựng")
        manifest["telegram_sent"] = True

    return manifest


def cmd_mark_rendered(args: argparse.Namespace, settings: DouyinSettings, _overrides: dict[str, Any]) -> dict[str, Any]:
    """Muse chủ động cập nhật video sang trạng thái 'Đã dựng' (preview_sent) trên Supabase sau khi kiểm tra thành phẩm."""
    store = build_store(settings)
    rec = _resolve_video(store, args.target)
    cur_status = str(rec.get("status") or "")
    target_status = "published" if cur_status == "published" else "preview_sent"
    updated = store.update_video_fields(str(rec["aweme_id"]), {"status": target_status})
    return {
        "short_code": rec.get("short_code"),
        "aweme_id": rec.get("aweme_id"),
        "status": target_status,
        "record": updated,
    }


def cmd_pick(args: argparse.Namespace, settings: DouyinSettings, _overrides: dict[str, Any]) -> dict[str, Any]:
    """Phương án A: Bốc nhanh video mới nhất chưa render theo Chủ đề (--cluster) hoặc Kênh (--channel) từ kho Supabase (0 req TikHub!)."""
    store = build_store(settings)
    cluster_filter = str(args.cluster or "").strip().lower()
    channel_filter = str(args.channel or "").strip().lower()
    channels_cfg = list(settings.channels_cfg.get("channels") or [])

    matched_uids: set[str] = set()
    matched_names: set[str] = set()
    for ch in channels_cfg:
        ch_cluster = str(ch.get("cluster") or "").strip().lower()
        ch_name = str(ch.get("name") or "").strip()
        ch_vi = str(ch.get("name_vi") or "").strip()
        ch_uid = str(ch.get("sec_user_id") or "").strip()
        if cluster_filter and ch_cluster != cluster_filter:
            continue
        if channel_filter and not (
            channel_filter in ch_name.lower()
            or channel_filter in ch_vi.lower()
            or channel_filter == ch_uid.lower()
        ):
            continue
        if ch_uid:
            matched_uids.add(ch_uid)
        if ch_name:
            matched_names.add(ch_name.lower())

    statuses = ["discovered", "shortlisted", "awaiting_review", "approved", "predub_ready"]
    if args.include_rejected:
        statuses.append("rejected")
    rows = store.list_videos(statuses=statuses, limit=300)

    candidates: list[dict[str, Any]] = []
    for r in rows:
        uid = str(r.get("author_sec_uid") or r.get("source_query") or "").strip()
        aname = str(r.get("author_name") or "").strip().lower()
        if (cluster_filter or channel_filter) and not (uid in matched_uids or aname in matched_names):
            continue
        candidates.append(r)

    candidates.sort(key=lambda x: str(x.get("published_at") or x.get("first_seen_at") or ""), reverse=True)
    picked = candidates[: max(1, int(args.limit or 1))]
    if args.approve:
        for item in picked:
            store.update_video_fields(str(item["aweme_id"]), {"status": "approved"})
            item["status"] = "approved"

    return {
        "cluster": cluster_filter or "all",
        "channel": channel_filter or "all",
        "include_rejected": bool(args.include_rejected),
        "picked_count": len(picked),
        "videos": [
            {
                "short_code": v.get("short_code"),
                "aweme_id": v.get("aweme_id"),
                "author_name": v.get("author_name"),
                "summary_vi": v.get("summary_vi") or v.get("title"),
                "duration_seconds": v.get("duration_seconds"),
                "published_at": v.get("published_at"),
                "status": v.get("status"),
                "share_url": v.get("share_url"),
            }
            for v in picked
        ],
    }


def cmd_clear_stale(args: argparse.Namespace, settings: DouyinSettings, _overrides: dict[str, Any]) -> dict[str, Any]:
    """Đánh dấu rejected toàn bộ video tồn đọng ở discovered/shortlisted/awaiting_review (0 req TikHub) để làm sạch hàng đợi."""
    store = build_store(settings)
    statuses = ["discovered", "shortlisted"]
    if args.include_awaiting:
        statuses.append("awaiting_review")
    rows = store.list_videos(statuses=statuses, limit=300)
    cleared = 0
    for row in rows:
        store.update_video_fields(str(row["aweme_id"]), {"status": "rejected"})
        cleared += 1
    return {"store": store.backend_name, "cleared_count": cleared, "statuses": statuses}


def cmd_mark_published(args: argparse.Namespace, settings: DouyinSettings, _overrides: dict[str, Any]) -> dict[str, Any]:
    store = build_store(settings)
    rec = _resolve_video(store, args.target)
    tid = str(args.tiktok_video_id).strip()
    if not tid.isdigit() or tid.startswith("0"):
        raise ValueError("tiktok_video_id phải là chuỗi chữ số TikTok hợp lệ.")
    updated = store.update_video_fields(
        str(rec["aweme_id"]),
        {"status": "published", "tiktok_video_id": tid},
    )
    return {
        "short_code": rec.get("short_code"),
        "status": "published",
        "tiktok_video_id": tid,
        "record": updated,
    }


def cmd_run_slot(args: argparse.Namespace, settings: DouyinSettings, overrides: dict[str, Any]) -> dict[str, Any]:
    """Chạy trọn 1 đợt trong lịch 3 video/ngày (morning / noon / afternoon / weekly)."""
    approved_res = cmd_run_approved(
        argparse.Namespace(limit=5, skip_poll=False, no_draft_tts=args.no_draft_tts),
        settings,
        overrides,
    )
    crawl_res = cmd_crawl(
        argparse.Namespace(
            slot=args.slot,
            window=None,
            limit=None,
            download_shortlist=False,
            send_review=bool(getattr(args, "send_review", False)) and not args.no_telegram,
        ),
        settings,
        overrides,
    )
    report_res = None
    if args.slot in ("morning", "afternoon", "weekly"):
        win = "weekly" if args.slot == "weekly" else "daily"
        report_res = cmd_report(argparse.Namespace(window=win), settings, overrides)

    return {
        "slot": args.slot,
        "approved_processed": approved_res,
        "crawl": crawl_res,
        "report": report_res,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m douyin.src.cli",
        description="Pipeline săn trend Douyin (TikHub-first -> Supabase -> Telegram 1 chạm -> Pre-Dubbing cho Muse AI)",
    )
    parser.add_argument(
        "--config-json",
        default=None,
        help="Chuỗi JSON ghi đè mọi thiết lập mặc định (vd '{\"top_n\":10,\"max_duration_sec\":null}')",
    )
    parser.add_argument(
        "--config-file",
        default=None,
        help="Đường dẫn file JSON ghi đè thiết lập cho lượt chạy này",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("healthcheck", help="Kiểm tra TIKHUB_API_KEY, số dư, ngân sách ngày & cấu hình")
    sub.add_parser("budget", help="Xem số request TikHub đã dùng và còn lại hôm nay")
    p_tg = sub.add_parser("tags", help="Lấy & cache danh sách mã ngành hàng (tags) của Douyin Billboard")
    p_tg.add_argument("--refresh", action="store_true", help="Bỏ qua cache, gọi lại TikHub lấy bảng tags mới")

    p_cr = sub.add_parser("crawl", help="Tầng 1 & 2: Kéo video từ các kênh tủ (hoặc search/billboard), lưu Supabase & gửi duyệt")
    p_cr.add_argument("--slot", choices=["all", "morning", "noon", "afternoon", "weekly"], default=None)
    p_cr.add_argument(
        "--preset",
        default=None,
        help="Chạy đích danh 1 dòng series trong keywords.yaml (hoarder_clean, extreme_clean, street_food_stall, food_vlog, shipper_explore, tech_unbox, beauty_style)",
    )
    p_cr.add_argument("--window", default=None, help="Khung giờ tùy chọn: 1h, 24h, 72h, 168h")
    p_cr.add_argument("--limit", type=int, default=None, help="Ghi đè top_n video gửi duyệt")
    p_cr.add_argument("--count", type=int, default=None, help="Số video kéo mỗi kênh trong 1 request (1..20)")
    p_cr.add_argument("--older", action="store_true", help="Đào video CŨ HƠN của kênh tủ bằng max_cursor đã lưu")
    p_cr.add_argument("--sort-hot", action="store_true", help="Kéo theo video HOT NHẤT mọi thời đại của kênh (sort_type=1)")
    p_cr.add_argument("--download-shortlist", action="store_true", help="Ép tải MP4 trước khi gửi duyệt")
    p_cr.add_argument("--send-review", action="store_true", help="Gửi thẻ/video duyệt nhanh lên Telegram")

    p_sl = sub.add_parser("run-slot", help="Chạy trọn 1 đợt: xử lý video đã duyệt (run-approved) + kéo video kênh tủ theo slot")
    p_sl.add_argument("slot", choices=["all", "morning", "noon", "afternoon", "weekly"])
    p_sl.add_argument("--send-review", action="store_true", help="Bật gửi thẻ Telegram (mặc định tắt theo Phương án A)")
    p_sl.add_argument("--no-telegram", action="store_true")
    p_sl.add_argument("--no-draft-tts", action="store_true")

    p_rp = sub.add_parser("report", help="Xuất báo cáo phân tích video/kênh/format theo khung giờ-ngày-tuần")
    p_rp.add_argument("--window", choices=["hourly", "daily", "weekly"], default="daily")

    p_dl = sub.add_parser("download", help="Tầng 3: Tải MP4 gốc không logo cho một mã DY-XXXXXX / aweme_id")
    p_dl.add_argument("target")

    p_as = sub.add_parser("approval-send", help="Gửi danh sách video shortlisted lên Telegram kèm nút bấm")
    p_as.add_argument("--window", default="morning")
    p_as.add_argument("--limit", type=int, default=None)
    p_as.add_argument("--preview-mode", choices=["video", "card", "text"], default=None)
    p_as.add_argument("--download-first", action="store_true")
    p_as.add_argument("--include-discovered", action="store_true", help="Đẩy luôn video kênh tủ ở trạng thái discovered (0 req TikHub)")

    p_ap = sub.add_parser("approval-poll", help="Đọc nút bấm 1 chạm & lệnh /ok, /skip từ Telegram")
    p_ap.add_argument("--no-notify", action="store_true")
    p_ap.add_argument("--watch", action="store_true", help="Lắng nghe liên tục (long-polling, phản hồi sau 1-2 giây)")

    p_pd = sub.add_parser("predub", help="Tầng 4: Tách BGM + bóc thoại + dịch nén câu SRT cho một video")
    p_pd.add_argument("target")
    p_pd.add_argument("--no-draft-tts", action="store_true")

    p_sp = sub.add_parser(
        "split",
        help="Cắt video dài thành nhiều phần độc lập (source.mp4 + bgm.wav + SRT dời về 00:00) theo JSON `parts` hoặc `--auto`",
    )
    p_sp.add_argument("target", help="Mã DY-XXXXXX, aweme_id hoặc đường dẫn thư mục chứa source.mp4")
    p_sp.add_argument("--auto", action="store_true", help="Tự động chia theo ranh giới câu trong SRT")
    p_sp.add_argument("--target-sec", type=float, default=60.0, help="Độ dài mục tiêu mỗi phần khi --auto (mặc định 60s)")
    p_sp.add_argument("--min-sec", type=float, default=20.0, help="Độ dài tối thiểu mỗi phần để tránh đuôi cụt (mặc định 20s)")
    p_sp.add_argument("--no-draft-tts", action="store_true")

    p_ra = sub.add_parser("run-approved", help="Poll duyệt Telegram và chạy Tầng 4 cho mọi video approved")
    p_ra.add_argument("--limit", type=int, default=5)
    p_ra.add_argument("--skip-poll", action="store_true")
    p_ra.add_argument("--no-draft-tts", action="store_true")

    p_ps = sub.add_parser("preview-send", help="Tầng 5: Đẩy video thành phẩm lên Telegram cho chủ kênh preview")
    p_ps.add_argument("target")
    p_ps.add_argument("mp4")
    p_ps.add_argument("--note", default="")

    p_mr = sub.add_parser("mark-rendered", help="Muse chủ động cập nhật video sang trạng thái Đã dựng trên Supabase & Dashboard")
    p_mr.add_argument("target", help="Mã DY-XXXXXX hoặc aweme_id")

    p_mp = sub.add_parser("mark-published", help="Gắn TikTok video_id sau khi đã đăng thật")
    p_mp.add_argument("target")
    p_mp.add_argument("tiktok_video_id")

    p_cs = sub.add_parser("clear-stale", help="Dọn sạch video rác đợt cũ đang tồn ở discovered/shortlisted (0 req TikHub)")
    p_cs.add_argument("--include-awaiting", action="store_true", help="Dọn cả video awaiting_review chưa duyệt")

    p_fc = sub.add_parser("find-channel", help="Tra sec_user_id của một kênh Douyin theo tên")
    p_fc.add_argument("query", help="Tên kênh Douyin (vd '李想要理想')")

    p_rc = sub.add_parser("resolve-channels", help="Tự động tra & cache sec_user_id cho các kênh trong seed_channels.yaml")
    p_rc.add_argument("--slot", choices=["morning", "noon", "afternoon", "all"], default="all")
    p_rc.add_argument("--refresh", action="store_true")

    p_ocr = sub.add_parser("ocr-mask", help="OCR nhận diện vùng chữ cháy dày 1.5fps + Dynamic-Y + tùy chọn cứu câu Whisper sót")
    p_ocr.add_argument("target", help="Mã DY-XXXXXX, thư mục bundle/part hoặc file .mp4")
    p_ocr.add_argument("--fps", type=float, default=1.5, help="Tần suất lấy mẫu frame/giây (mặc định 1.5)")
    p_ocr.add_argument("--rescue-gaps", action="store_true", help="Tự cứu các đoạn Whisper bỏ sót bằng chữ OCR đọc được, dịch Việt & cập nhật SRT/meta.json")
    p_ocr.add_argument("--render-masked", choices=["rounded", "solid", "frosted"], default=None, help="Xuất sẵn video đã đè hộp che (mặc định nên dùng rounded)")

    sub.add_parser("studio-catalog", help="Xem danh mục 6 giọng đọc giống Threads, font, BGM & SFX của Phòng Studio Edit")

    p_si = sub.add_parser("studio-init", help="Tạo edit_spec.json chuẩn phòng dựng từ bundle ready_for_dub (0 req TikHub)")
    p_si.add_argument("target", help="Mã DY-XXXXXX, thư mục bundle hoặc file .mp4")
    p_si.add_argument("--out", default=None, help="Đường dẫn lưu edit_spec.json tùy chọn")

    p_sr = sub.add_parser("studio-render", help="Phòng Studio Edit: dựng video thành phẩm 1080x1920 từ edit_spec.json")
    p_sr.add_argument("target", help="Mã DY-XXXXXX, thư mục bundle hoặc file .mp4")
    p_sr.add_argument("--spec", default=None, help="Đường dẫn edit_spec.json tùy chỉnh")
    p_sr.add_argument("--out", default=None, help="Đường dẫn file _final.mp4 hoặc thư mục gốc lưu thành phẩm")
    p_sr.add_argument("--out-dir", default=None, help="Thư mục gốc cục bộ lưu video (tự động phân vào <Kênh TikTok>/<Kênh Douyin>/)")
    p_sr.add_argument("--flat-output", action="store_true", help="Lưu phẳng trực tiếp vào thư mục đích, không chia subfolder theo kênh")
    p_sr.add_argument("--voice", default=None, help="Ghi đè nhanh giọng đọc (nam_hong_bien, nu_ke_chuyen, chi_google_speed, ba_hang_xom, khua_tau_hai, ong_chu_tram_cam, mix_rule, no_tts)")
    p_sr.add_argument("--voice-pitch", type=float, default=None, help="Nâng/hạ cao độ giọng (0.75..1.40; chi_google_speed mặc định 1.12 nghe chìa, 1.0 là giọng gốc, 1.16-1.20 siêu nhây)")
    p_sr.add_argument("--bgm", default=None, help="Trộn thêm nhạc nền từ assets/bgm/ (vd wii_shop_chill_story)")
    p_sr.add_argument("--speed", type=float, default=None, help="Tốc độ video (vd 1.08)")
    p_sr.add_argument("--banner", default=None, help="Bật tiêu đề ghim trên đầu video")
    p_sr.add_argument("--badge", default=None, help="Gắn nhãn tập trên banner (vd 'PHẦN 1')")
    p_sr.add_argument("--no-ocr", action="store_true", help="Tắt lớp che chữ cháy OCR")
    p_sr.add_argument("--no-tts-cache", action="store_true", help="Bỏ qua cache TTS cục bộ và gọi tổng hợp lại toàn bộ giọng đọc")
    p_sr.add_argument("--optimize-boxes", action="store_true", help="Global Optimization (Hướng A): đồng bộ cỡ chữ 42px, độ cao, trục Y & màu toàn video; KHÔNG ép rộng width (hộp Việt luôn ôm sát chữ!)")
    p_sr.add_argument("--box-font-size", type=int, default=None, help="Cỡ chữ cố định toàn cục khi bật Global Optimization (mặc định 42)")
    p_sr.add_argument("--box-height", type=int, default=None, help="Độ cao textbox cố định toàn cục (px trên 1080x1920, vd 78)")
    p_sr.add_argument("--box-y", type=int, default=None, help="Tọa độ Y cố định toàn cục (px trên 1080x1920, vd 1440)")
    p_sr.add_argument("--box-bg", default=None, help="Màu nền textbox toàn cục (vd '#FFFFFF' hoặc '#111827')")
    p_sr.add_argument("--box-color", default=None, help="Màu chữ textbox toàn cục (vd '#111827' hoặc '#FFFFFF')")
    p_sr.add_argument("--lock-box-width", action="store_true", help="Khóa chiều rộng cố định toàn cục (chỉ dùng khi cố tình muốn thanh ngang bằng nhau; mặc định tắt để hộp ôm sát chữ)")
    p_sr.add_argument("--split-max-chars", type=int, default=None, help="Trần ký tự mỗi nhịp khi tự tách câu dài theo thời gian (mặc định 38)")
    p_sr.add_argument("--no-split-cues", action="store_true", help="Tắt tự tách câu tiếng Việt quá dài theo thời gian")
    p_sr.add_argument("--no-blur-chinese", action="store_true", help="Tắt Lớp 1 làm mờ chọn lọc vùng chữ Trung phụ đề")
    p_sr.add_argument("--blur-strength", type=int, default=None, help="Độ mờ Lớp 1 che chữ Trung (4..30, mặc định 14)")
    p_sr.add_argument("--test-start", default=None, help="Chế độ test nhanh: mốc bắt đầu cắt video (giây hoặc MM:SS, vd 30 hoặc 0:30)")
    p_sr.add_argument("--test-duration", default=None, help="Chế độ test nhanh: thời lượng đoạn cắt tính bằng giây (vd 15)")
    p_sr.add_argument("--test-end", default=None, help="Chế độ test nhanh: mốc kết thúc đoạn cắt (giây hoặc MM:SS, thay cho --test-duration)")
    p_sr.add_argument("--send-telegram", action="store_true", help="Dựng xong đẩy thẳng lên Telegram preview")
    p_sr.add_argument("--note", default="", help="Ghi chú kèm khi gửi Telegram")

    p_pk = sub.add_parser("pick", help="Phương án A: Bốc nhanh video mới nhất chưa render theo chủ đề (--cluster) hoặc kênh (--channel) (0 req TikHub)")
    p_pk.add_argument("--cluster", choices=["food", "life_aff", "pets"], default=None, help="Lọc theo cụm nội dung (food / life_aff / pets)")
    p_pk.add_argument("--channel", default=None, help="Lọc theo tên kênh tiếng Trung hoặc tiếng Việt")
    p_pk.add_argument("--limit", type=int, default=1, help="Số video muốn bốc (mặc định 1)")
    p_pk.add_argument("--include-rejected", action="store_true", help="Cho phép bốc cả video đang gắn nhãn rejected trong kho")
    p_pk.add_argument("--approve", action="store_true", help="Tự động chuyển sang status=approved để chạy run-approved ngay")

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = DouyinSettings()
    overrides = _load_json_overrides(args)
    settings.apply_json_overrides(overrides)
    settings.ensure_dirs()

    handlers = {
        "healthcheck": cmd_healthcheck,
        "budget": cmd_budget,
        "tags": cmd_tags,
        "crawl": cmd_crawl,
        "run-slot": cmd_run_slot,
        "report": cmd_report,
        "download": cmd_download,
        "approval-send": cmd_approval_send,
        "approval-poll": cmd_approval_poll,
        "predub": cmd_predub,
        "split": cmd_split,
        "run-approved": cmd_run_approved,
        "preview-send": cmd_preview_send,
        "mark-rendered": cmd_mark_rendered,
        "mark-published": cmd_mark_published,
        "clear-stale": cmd_clear_stale,
        "find-channel": cmd_find_channel,
        "resolve-channels": cmd_resolve_channels,
        "ocr-mask": cmd_ocr_mask,
        "studio-catalog": cmd_studio_catalog,
        "studio-init": cmd_studio_init,
        "studio-render": cmd_studio_render,
        "pick": cmd_pick,
    }
    try:
        output = handlers[args.command](args, settings, overrides)
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
