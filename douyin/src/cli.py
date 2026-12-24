"""CLI điều phối toàn bộ pipeline Douyin (Tầng 1 -> 4 + giao diện cho Muse AI Tầng 5)."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any, Optional

from .analyzer import (
    compute_weighted_engagement,
    generate_period_report,
    recompute_scores_and_shortlist,
)
from .config import DouyinSettings
from .douyin_client import DouyinClient
from .predub import prepare_predub_bundle
from .supabase_store import BaseDouyinStore, build_store
from .telegram_approval import (
    poll_approval_commands,
    send_cookie_expired_alert,
    send_preview_video,
    send_quick_review_list,
)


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
    client: DouyinClient,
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
        # Trả về đúng trạng thái hợp lý sau khi tải xong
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


def cmd_healthcheck(args: argparse.Namespace, settings: DouyinSettings) -> dict[str, Any]:
    client = DouyinClient(settings)
    health = client.check_health()
    if args.alert_telegram and not health.get("cookie_valid"):
        shot = Path(args.screenshot) if args.screenshot else None
        try:
            send_cookie_expired_alert(settings, health.get("detail") or "Cookie không hợp lệ.", screenshot_path=shot)
            health["telegram_alert_sent"] = True
        except Exception as exc:
            health["telegram_alert_error"] = str(exc)
    return health


def cmd_crawl(args: argparse.Namespace, settings: DouyinSettings) -> dict[str, Any]:
    store = build_store(settings)
    client = DouyinClient(settings)
    weights = settings.scoring_cfg.get("weights") or {}

    hot_saved = 0
    for board in settings.keywords_cfg.get("trending_boards") or ["hot"]:
        terms = client.fetch_hot_board(str(board))
        hot_saved += store.insert_hot_terms(terms)

    seen_map: dict[str, dict[str, Any]] = {}
    for kw in settings.keywords_cfg.get("keywords") or []:
        query = str(kw.get("query") or "").strip()
        if not query:
            continue
        videos = client.search_videos(
            query,
            niche=str(kw.get("niche") or settings.keywords_cfg.get("default_niche", "general")),
            publish_time=int(kw.get("publish_time", 7)),
            sort_type=int(kw.get("sort_type", 0)),
            limit=int(kw.get("limit", 20)),
        )
        for v in videos:
            seen_map[str(v["aweme_id"])] = v

    for ch in settings.channels_cfg.get("channels") or []:
        if not ch.get("active"):
            continue
        sec_uid = str(ch.get("sec_user_id") or "").strip()
        if not sec_uid:
            continue
        videos = client.fetch_channel_videos(
            sec_uid,
            niche=str(ch.get("niche") or "general"),
            limit=int(ch.get("max_videos", 15)),
        )
        for v in videos:
            seen_map[str(v["aweme_id"])] = v

    for v in seen_map.values():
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

    shortlist_limit = args.limit or int(
        (settings.scoring_cfg.get("shortlist") or {}).get(f"{args.kind}_top_n", 5)
    )
    shortlisted = recompute_scores_and_shortlist(store, settings, shortlist_limit=shortlist_limit)

    downloaded_codes: list[str] = []
    auto_dl = args.download_shortlist or bool(
        (settings.scoring_cfg.get("shortlist") or {}).get("auto_download_shortlist", False)
    )
    if auto_dl and shortlisted:
        refreshed: list[dict[str, Any]] = []
        for item in shortlisted:
            try:
                _download_one(store, client, settings, item)
                downloaded_codes.append(str(item.get("short_code")))
                refreshed.append(store.get_video(str(item["aweme_id"])) or item)
            except Exception:
                refreshed.append(item)
        shortlisted = refreshed

    tg_sent = False
    if args.send_review and shortlisted:
        send_quick_review_list(store, settings, videos=shortlisted, window=args.kind)
        tg_sent = True

    run_status = "ok" if (seen_map or hot_saved > 0) else "partial"
    store.log_crawl_run(
        run_kind=args.kind,
        status=run_status,
        videos_seen=len(seen_map),
        shortlisted_count=len(shortlisted),
        notes=f"hot_terms={hot_saved}; downloaded={len(downloaded_codes)}; tg_review={tg_sent}",
    )

    return {
        "store": store.backend_name,
        "kind": args.kind,
        "hot_terms_saved": hot_saved,
        "videos_crawled": len(seen_map),
        "shortlisted": [str(v.get("short_code")) for v in shortlisted],
        "downloaded": downloaded_codes,
        "telegram_review_sent": tg_sent,
    }


def cmd_report(args: argparse.Namespace, settings: DouyinSettings) -> dict[str, Any]:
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


def cmd_download(args: argparse.Namespace, settings: DouyinSettings) -> dict[str, Any]:
    store = build_store(settings)
    client = DouyinClient(settings)
    rec = _resolve_video(store, args.target)
    mp4_path = _download_one(store, client, settings, rec)
    return {
        "aweme_id": rec["aweme_id"],
        "short_code": rec.get("short_code"),
        "mp4_path": str(mp4_path),
    }


def cmd_approval_send(args: argparse.Namespace, settings: DouyinSettings) -> dict[str, Any]:
    store = build_store(settings)
    client = DouyinClient(settings)
    videos = store.list_videos(statuses=["shortlisted"], limit=args.limit)
    if args.download_first:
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
    send_quick_review_list(store, settings, videos=videos, window=args.window)
    return {"sent": len(videos), "codes": [v.get("short_code") for v in videos]}


def cmd_approval_poll(args: argparse.Namespace, settings: DouyinSettings) -> dict[str, Any]:
    store = build_store(settings)
    return poll_approval_commands(store, settings, notify=not args.no_notify)


def _run_predub_for_record(
    store: BaseDouyinStore,
    client: DouyinClient,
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


def cmd_predub(args: argparse.Namespace, settings: DouyinSettings) -> dict[str, Any]:
    store = build_store(settings)
    client = DouyinClient(settings)
    rec = _resolve_video(store, args.target)
    return _run_predub_for_record(
        store, client, settings, rec, generate_draft_tts=not args.no_draft_tts
    )


def cmd_run_approved(args: argparse.Namespace, settings: DouyinSettings) -> dict[str, Any]:
    store = build_store(settings)
    client = DouyinClient(settings)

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

    return {
        "polled": poll_result,
        "ready_for_dub": bundles,
        "errors": errors,
    }


def cmd_preview_send(args: argparse.Namespace, settings: DouyinSettings) -> dict[str, Any]:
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


def cmd_mark_published(args: argparse.Namespace, settings: DouyinSettings) -> dict[str, Any]:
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


def cmd_run_cycle(args: argparse.Namespace, settings: DouyinSettings) -> dict[str, Any]:
    """Chu kỳ tự động khép kín cho Muse AI: check cookie -> duyệt lệnh -> chạy Tầng 4 -> quét mới -> tải Tầng 3 -> gửi list duyệt."""
    health = cmd_healthcheck(
        argparse.Namespace(alert_telegram=args.alert_cookie, screenshot=None),
        settings,
    )
    approved_res = cmd_run_approved(
        argparse.Namespace(limit=5, skip_poll=False, no_draft_tts=args.no_draft_tts),
        settings,
    )
    crawl_res = cmd_crawl(
        argparse.Namespace(
            kind=args.window,
            limit=None,
            download_shortlist=True,
            send_review=not args.no_telegram,
        ),
        settings,
    )
    report_res = cmd_report(argparse.Namespace(window=args.window), settings)
    return {
        "health": health,
        "approved_processed": approved_res,
        "crawl": crawl_res,
        "report": report_res,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m douyin.src.cli",
        description="Pipeline săn trend Douyin -> Supabase -> Duyệt Telegram -> Pre-Dubbing cho Muse AI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_hc = sub.add_parser("healthcheck", help="Kiểm tra local Douyin API và độ tươi Cookie")
    p_hc.add_argument("--alert-telegram", action="store_true")
    p_hc.add_argument("--screenshot", default=None, help="Đường dẫn ảnh QR GUI gửi kèm cảnh báo")

    p_cr = sub.add_parser("crawl", help="Tầng 1 & 2: Quét hot/từ khóa/kênh, lưu snapshot và chấm điểm")
    p_cr.add_argument("--kind", choices=["hourly", "daily", "weekly", "manual"], default="hourly")
    p_cr.add_argument("--limit", type=int, default=None)
    p_cr.add_argument("--download-shortlist", action="store_true", help="Tự tải MP4 không logo cho Top shortlist")
    p_cr.add_argument("--send-review", action="store_true", help="Gửi list duyệt nhanh lên Telegram")

    p_rp = sub.add_parser("report", help="Xuất báo cáo phân tích video/kênh/format theo khung giờ-ngày-tuần")
    p_rp.add_argument("--window", choices=["hourly", "daily", "weekly"], default="daily")

    p_dl = sub.add_parser("download", help="Tầng 3: Tải MP4 gốc không logo cho một mã DY-XXXXXX / aweme_id")
    p_dl.add_argument("target")

    p_as = sub.add_parser("approval-send", help="Gửi danh sách video shortlisted lên Telegram để duyệt nhanh")
    p_as.add_argument("--window", choices=["hourly", "daily", "weekly"], default="hourly")
    p_as.add_argument("--limit", type=int, default=5)
    p_as.add_argument("--download-first", action="store_true")

    p_ap = sub.add_parser("approval-poll", help="Đọc lệnh /ok và /skip từ Telegram để cập nhật Supabase")
    p_ap.add_argument("--no-notify", action="store_true")

    p_pd = sub.add_parser("predub", help="Tầng 4: Tách BGM + bóc thoại + dịch nén câu SRT cho một video")
    p_pd.add_argument("target")
    p_pd.add_argument("--no-draft-tts", action="store_true")

    p_ra = sub.add_parser("run-approved", help="Poll duyệt Telegram và chạy Tầng 4 cho mọi video approved")
    p_ra.add_argument("--limit", type=int, default=5)
    p_ra.add_argument("--skip-poll", action="store_true")
    p_ra.add_argument("--no-draft-tts", action="store_true")

    p_ps = sub.add_parser("preview-send", help="Tầng 5: Đẩy video thành phẩm lên Telegram cho chủ kênh preview")
    p_ps.add_argument("target")
    p_ps.add_argument("mp4")
    p_ps.add_argument("--note", default="")

    p_mp = sub.add_parser("mark-published", help="Gắn TikTok video_id sau khi đã đăng thật")
    p_mp.add_argument("target")
    p_mp.add_argument("tiktok_video_id")

    p_cy = sub.add_parser("run-cycle", help="Chạy trọn chu kỳ tự động cho cron của Muse AI")
    p_cy.add_argument("--window", choices=["hourly", "daily", "weekly"], default="hourly")
    p_cy.add_argument("--alert-cookie", action="store_true")
    p_cy.add_argument("--no-telegram", action="store_true")
    p_cy.add_argument("--no-draft-tts", action="store_true")

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = DouyinSettings()
    settings.ensure_dirs()

    handlers = {
        "healthcheck": cmd_healthcheck,
        "crawl": cmd_crawl,
        "report": cmd_report,
        "download": cmd_download,
        "approval-send": cmd_approval_send,
        "approval-poll": cmd_approval_poll,
        "predub": cmd_predub,
        "run-approved": cmd_run_approved,
        "preview-send": cmd_preview_send,
        "mark-published": cmd_mark_published,
        "run-cycle": cmd_run_cycle,
    }
    try:
        output = handlers[args.command](args, settings)
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
