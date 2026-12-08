"""CLI Headless điều phối toàn bộ quy trình Su Studio cho GitHub Actions (0đ) và Muse AI."""

from __future__ import annotations

import argparse
import asyncio
import datetime
import html
import json
from pathlib import Path
import shutil
import sys
import uuid

from .analyzer import (
    analyze_thread_emotions,
    auto_curate_comments_with_ai,
    generate_viral_caption,
)
from .asset_manager import ensure_starter_assets, probe_media_info
from .config import JOBS_DIR, ensure_directories
from .main import _raw_to_story_card
from .models import RenderConfig, StoryboardProject
from .renderer import render_storyboard_video
from .scraper import (
    create_demo_thread_cards,
    parse_comment_usernames,
    scrape_threads_post,
    select_comments_by_usernames,
)
from .telegram_notifier import (
    send_publish_notification,
    send_telegram_message,
    send_telegram_video_report,
)
from .tts_engine import (
    VOICE_PERSONAS,
    assign_voices_with_rules,
    format_speed_label,
    resolve_speech_sps,
    resolve_voice_selection,
)


def _str2bool(v: str) -> bool:
    return str(v).strip().lower() in {"1", "true", "yes", "y", "on", "bat"}


def _parse_include_usernames(value: str) -> list[str]:
    """Chuẩn hóa chuỗi include_usernames thành danh sách username duy nhất theo thứ tự."""
    seen: set[str] = set()
    names: list[str] = []
    for u, _ in parse_comment_usernames(value):
        if u not in seen:
            seen.add(u)
            names.append(u)
    return names


def _curate_comments_for_cli(
    op_cards: list,
    comment_cards: list,
    max_comments: int,
    auto_moderate: str,
    comment_usernames: str = "",
    include_usernames: str = "",
) -> tuple[list, list[dict[str, str]], list[str], str]:
    """
    Chọn bình luận cho CLI theo 3 chế độ:
    - strict_order (comment_usernames): chỉ lấy đúng các comment của username chỉ định theo đúng thứ tự.
    - pin_and_fill (include_usernames): ghim các comment chỉ định lên đầu, phần còn lại AI/thủ công bù đủ max_comments.
    - auto: lọc tự động bình luận hay nhất hoặc cắt theo max_comments.
    """
    requested_targets = parse_comment_usernames(comment_usernames)
    include_targets = parse_comment_usernames(include_usernames)
    rejected_info: list[dict[str, str]] = []
    missing_usernames: list[str] = []

    if requested_targets:
        kept_comments, missing_usernames = select_comments_by_usernames(
            comment_cards, comment_usernames
        )
        if kept_comments:
            return kept_comments, rejected_info, missing_usernames, "strict_order"

    if include_targets:
        included_comments, missing_usernames = select_comments_by_usernames(
            comment_cards, include_usernames
        )
        seen_ids = {c.card_id for c in included_comments}
        remaining_comments = [c for c in comment_cards if c.card_id not in seen_ids]
        remaining_slots = max(0, max_comments - len(included_comments))
        if _str2bool(auto_moderate) and remaining_comments:
            main_txt = "\n".join(c.raw_text for c in op_cards)
            if remaining_slots > 0:
                ai_kept, rejected_info = auto_curate_comments_with_ai(
                    main_txt, remaining_comments, keep_count=remaining_slots
                )
            else:
                ai_kept = []
                rejected_info = [
                    {
                        "card_id": c.card_id,
                        "username": c.username,
                        "text": c.raw_text[:80],
                        "reason": "Đã đủ số lượng nhờ comment chỉ định",
                    }
                    for c in remaining_comments
                ]
            return included_comments + ai_kept, rejected_info, missing_usernames, "pin_and_fill"
        return included_comments + remaining_comments[:remaining_slots], rejected_info, missing_usernames, "pin_and_fill"

    if _str2bool(auto_moderate) and comment_cards:
        main_txt = "\n".join(c.raw_text for c in op_cards)
        kept_comments, rejected_info = auto_curate_comments_with_ai(
            main_txt, comment_cards, keep_count=max_comments
        )
        return kept_comments, rejected_info, missing_usernames, "auto"

    return comment_cards[:max_comments], rejected_info, missing_usernames, "auto"


def _build_telegram_messages(
    manifest: dict,
    release_url: str = "",
    publish_note: str = "",
) -> tuple[str, str]:
    """Tạo cặp (caption_ngắn_dưới_1000_ký_tự, báo_cáo_chi_tiết) gửi về Telegram."""
    op_user = manifest.get("op_username", "threads")
    dur = manifest.get("duration", 0)
    caption_ai = manifest.get("caption", "")
    kept = manifest.get("kept_comments", [])
    rejected = manifest.get("rejected_comments", [])
    src_url = manifest.get("source_url", "")

    voice_cfg = manifest.get("voice_config") or {}
    voice_summary = ""
    if voice_cfg:
        v_mode = voice_cfg.get("voice_mode", "mix_rule")
        v_allowed = voice_cfg.get("allowed_voices") or []
        v_op = voice_cfg.get("op_voice") or ""
        v_spd = voice_cfg.get("voice_speed_label") or ""
        parts = [f"Chế độ: <code>{html.escape(str(v_mode))}</code>"]
        if v_allowed:
            parts.append(f"Giọng dùng: <code>{html.escape(', '.join(v_allowed))}</code>")
        if v_op:
            parts.append(f"Giọng chủ tus: <code>{html.escape(str(v_op))}</code>")
        if v_spd:
            parts.append(f"Tốc độ: <b>{html.escape(str(v_spd))}</b>")
        voice_summary = "\n🎙 <b>Cấu hình giọng:</b> " + " · ".join(parts)

    comment_sel = manifest.get("comment_selection") or {}
    sel_requested = comment_sel.get("requested_usernames") or []
    sel_missing = comment_sel.get("missing_usernames") or []
    comment_sel_summary = ""
    if sel_requested:
        order_str = " → ".join(f"@{u}" for u in sel_requested)
        comment_sel_summary = f"\n🎯 <b>Thứ tự comment chỉ định:</b> <code>{html.escape(order_str)}</code>"
        if sel_missing:
            miss_str = ", ".join(f"@{u}" for u in sel_missing)
            comment_sel_summary += f" (Không thấy: <code>{html.escape(miss_str)}</code>)"

    caption_html = (
        f"🎬 <b>SU STUDIO ĐÃ XUẤT XONG VIDEO MỚI!</b>\n"
        f"👤 Chủ tus: <code>@{html.escape(op_user)}</code> · ⏱ {dur}s · 💬 {len(kept)} bình luận cấp 1"
        f"{voice_summary}{comment_sel_summary}\n\n"
        f"📝 <b>Caption gợi ý đăng bài:</b>\n<code>{html.escape(caption_ai[:550])}</code>"
    )
    if publish_note:
        caption_html += f"\n\n🤖 <b>Muse AI:</b> {html.escape(publish_note[:160])}"

    detail_lines = ["📋 <b>CHI TIẾT KIỂM DUYỆT & LINK TẢI (MUSE AI)</b>"]
    if voice_summary:
        detail_lines.append(voice_summary.lstrip("\n"))
    if comment_sel_summary:
        detail_lines.append(comment_sel_summary.lstrip("\n"))
    if src_url:
        detail_lines.append(f"• <b>Bài Threads gốc:</b> {html.escape(src_url)}")
    if release_url:
        detail_lines.append(f"• <b>Link tải MP4 cho Muse AI:</b> {html.escape(release_url)}")

    if kept:
        detail_lines.append(f"\n✅ <b>Đã giữ ({len(kept)} bình luận cấp 1):</b>")
        for idx, item in enumerate(kept, 1):
            detail_lines.append(
                f"{idx}. <code>@{html.escape(item['username'])}</code> ({html.escape(item['emotion'])}) — {html.escape(item['text'][:75])}"
            )

    if rejected:
        detail_lines.append(f"\n🗑 <b>AI đã tự loại ({len(rejected)} bình luận rác/nhạt):</b>")
        for item in rejected[:6]:
            detail_lines.append(
                f"• <code>@{html.escape(item['username'])}</code>: {html.escape(item['reason'])}"
            )

    return caption_html, "\n".join(detail_lines)


async def _run_produce(args: argparse.Namespace) -> int:
    ensure_directories()
    ensure_starter_assets()

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    job_id = f"ci_{uuid.uuid4().hex[:8]}"
    job_dir = JOBS_DIR / job_id

    comment_usernames_raw = getattr(args, "comment_usernames", "")
    include_usernames_raw = getattr(args, "include_usernames", "")
    requested_targets = parse_comment_usernames(comment_usernames_raw)
    include_targets = parse_comment_usernames(include_usernames_raw)
    combined_target_raw = ",".join(
        part for part in (comment_usernames_raw, include_usernames_raw) if str(part or "").strip()
    )
    scrape_limit = max(1, args.max_comments, len(requested_targets), len(include_targets))

    use_demo = args.demo or not (args.threads_url or "").strip()
    if use_demo:
        source_url = "demo://su-studio-sample"
        op_username, raw_cards = await create_demo_thread_cards(job_dir)
    else:
        source_url = args.threads_url.strip()
        op_username, raw_cards = await scrape_threads_post(
            source_url,
            job_dir=job_dir,
            max_comments=scrape_limit,
            reserve_extra=8,
            scroll_rounds=6,
            target_usernames=combined_target_raw,
        )

    all_models = [_raw_to_story_card(rc) for rc in raw_cards]
    op_cards = [c for c in all_models if c.role in {"main_post", "author_chain"}]
    comment_cards = [c for c in all_models if c.role == "comment"]

    kept_comments, rejected_info, missing_usernames, selection_mode = _curate_comments_for_cli(
        op_cards=op_cards,
        comment_cards=comment_cards,
        max_comments=args.max_comments,
        auto_moderate=args.auto_moderate,
        comment_usernames=comment_usernames_raw,
        include_usernames=include_usernames_raw,
    )

    resolved_mode, allowed_voices, resolved_op_voice = resolve_voice_selection(
        args.voice_mode, args.voices, args.op_voice
    )
    resolved_sps = resolve_speech_sps(args.voice_speed, args.speech_sps)
    speed_label = format_speed_label(resolved_sps)

    active_cards = op_cards + kept_comments
    op_gender, analyzed_cards, _, gemini_note = analyze_thread_emotions(active_cards)
    voiced_cards = assign_voices_with_rules(
        analyzed_cards,
        op_gender_guess=op_gender,
        voice_mode=resolved_mode,
        allowed_voices=allowed_voices,
        op_voice=resolved_op_voice,
    )

    render_cfg = RenderConfig(
        bg_category=args.bg_category or "random",
        bg_fit_mode="cover_9_16",
        bg_zoom=1.0,
        bg_speed=1.25,
        bg_dim=0.38,
        voice_mode=resolved_mode,
        allowed_voices=allowed_voices,
        op_voice=resolved_op_voice,
        speech_sps=resolved_sps,
        meme_duration_limit=1.4,
        bgm_enabled=True,
        bgm_volume=float(args.bgm_volume),
    )

    project = StoryboardProject(
        job_id=job_id,
        source_url=source_url,
        op_username=op_username,
        op_gender_guess=op_gender,
        cards=voiced_cards,
        render_config=render_cfg,
        created_at=datetime.datetime.now().isoformat(timespec="seconds"),
    )

    caption_viral = generate_viral_caption(project)
    manifest: dict = {
        "job_id": job_id,
        "action": args.action,
        "source_url": source_url,
        "op_username": op_username,
        "analysis_note": gemini_note,
        "voice_config": {
            "voice_mode": resolved_mode,
            "allowed_voices": allowed_voices,
            "op_voice": resolved_op_voice,
            "speech_sps": resolved_sps,
            "voice_speed_label": speed_label,
            "available_voices": [
                {"id": vid, "label": info["label"]} for vid, info in VOICE_PERSONAS.items()
            ],
        },
        "include_usernames": [u for u, _ in include_targets],
        "comment_selection": {
            "mode": selection_mode,
            "requested_usernames": [u for u, _ in (requested_targets or include_targets)],
            "matched_usernames": [c.username for c in kept_comments],
            "missing_usernames": missing_usernames,
        },
        "all_scraped_comments": [
            {"username": c.username, "text": c.raw_text}
            for c in comment_cards
        ],
        "caption": caption_viral,
        "kept_comments": [
            {
                "username": c.username,
                "text": c.raw_text,
                "voice_id": c.voice_id,
                "voice_label": c.voice_label,
                "emotion": c.meme.emotion,
                "confidence": c.meme.confidence,
                "meme": c.meme.meme_name,
                "sfx": c.meme.selected_sfx_name,
            }
            for c in voiced_cards
            if c.role == "comment"
        ],
        "rejected_comments": rejected_info,
        "release_url": args.release_url or "",
    }

    if args.action == "scrape_preview":
        manifest_path = out_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"PREVIEW_MANIFEST={manifest_path}")
        return 0

    out_mp4 = await render_storyboard_video(
        project,
        progress_cb=lambda pct, msg: print(f"[{pct}%] {msg}", flush=True),
    )
    info = probe_media_info(out_mp4)
    duration_sec = round(float(info.get("duration") or 0.0), 1)
    size_mb = round(out_mp4.stat().st_size / (1024 * 1024), 2)

    final_mp4 = out_dir / "su_studio_output.mp4"
    shutil.copy2(str(out_mp4), str(final_mp4))

    manifest["video_file"] = str(final_mp4)
    manifest["duration"] = duration_sec
    manifest["size_mb"] = size_mb

    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"RENDER_DONE={final_mp4} ({duration_sec}s, {size_mb}MB)")

    if _str2bool(args.send_telegram):
        try:
            cap_html, detail_html = _build_telegram_messages(
                manifest,
                release_url=args.release_url or "",
                publish_note=args.publish_note or "",
            )
            send_telegram_video_report(final_mp4, cap_html, detail_message_html=detail_html)
            print("TELEGRAM_SENT=ok")
        except Exception as exc:
            print(f"TELEGRAM_WARN={exc}", file=sys.stderr)

    return 0


def _run_send_telegram_from_manifest(args: argparse.Namespace) -> int:
    """Đọc manifest.json vừa xuất + link Release (nếu có) để gửi video & thông báo lên Telegram."""
    out_dir = Path(args.out_dir).resolve()
    manifest_path = out_dir / "manifest.json"
    video_path = out_dir / "su_studio_output.mp4"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Không tìm thấy {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if args.release_url:
        manifest["release_url"] = args.release_url

    cap_html, detail_html = _build_telegram_messages(
        manifest,
        release_url=args.release_url or manifest.get("release_url", ""),
        publish_note=args.publish_note or "",
    )
    if video_path.exists():
        send_telegram_video_report(video_path, cap_html, detail_message_html=detail_html)
    else:
        send_telegram_message(detail_html)
    print("TELEGRAM_DISPATCH_OK=true")
    return 0


def _run_notify_published(args: argparse.Namespace) -> int:
    """Gửi thông báo xác nhận Muse AI đã đăng video thành công lên Telegram."""
    send_publish_notification(
        platform=args.platform or "TikTok / Reels",
        published_url=args.published_url or "",
        source_url=args.threads_url or "",
        note=args.publish_note or "",
        video_title=args.video_title or "",
    )
    print("TELEGRAM_PUBLISH_NOTIFY=ok")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Su Studio Headless CLI cho GitHub Actions & Muse AI")
    parser.add_argument(
        "--action",
        default="auto_produce",
        choices=["auto_produce", "scrape_preview", "notify_published", "send_telegram_manifest"],
    )
    parser.add_argument("--threads-url", default="")
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--max-comments", type=int, default=5)
    parser.add_argument("--comment-usernames", default="")
    parser.add_argument(
        "--include-usernames",
        default="",
        help="comma-separated usernames to pin first in order, AI fills the remaining slots up to --max-comments",
    )
    parser.add_argument("--auto-moderate", default="true")
    parser.add_argument("--bg-category", default="random")
    parser.add_argument("--voice-mode", default="mix_rule")
    parser.add_argument("--voices", default="")
    parser.add_argument("--op-voice", default="")
    parser.add_argument("--voice-speed", default="")
    parser.add_argument("--speech-sps", default="")
    parser.add_argument("--bgm-volume", type=float, default=0.09)
    parser.add_argument("--out-dir", default="ci_output")
    parser.add_argument("--send-telegram", default="true")
    parser.add_argument("--release-url", default="")
    parser.add_argument("--platform", default="TikTok / Reels")
    parser.add_argument("--published-url", default="")
    parser.add_argument("--publish-note", default="")
    parser.add_argument("--video-title", default="")

    args = parser.parse_args()

    if args.action == "notify_published":
        return _run_notify_published(args)
    if args.action == "send_telegram_manifest":
        return _run_send_telegram_from_manifest(args)
    return asyncio.run(_run_produce(args))


if __name__ == "__main__":
    raise SystemExit(main())
