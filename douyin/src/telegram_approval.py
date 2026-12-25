"""Cầu nối Telegram: gửi Video Preview / Thẻ duyệt kèm nút bấm 1 chạm (✅ Duyệt làm / ⏭️ Bỏ qua), nhận callback_query & lệnh tay."""

from __future__ import annotations

import html
import json
from pathlib import Path
import re
import subprocess
from typing import Any, Optional

import httpx

from .config import DouyinSettings
from .supabase_store import BaseDouyinStore

TELEGRAM_API_BASE = "https://api.telegram.org"


def _short(text: Any, limit: int) -> str:
    clean = " ".join(str(text or "").split())
    return clean if len(clean) <= limit else clean[: limit - 1].rstrip() + "…"


def _require_tg(settings: DouyinSettings) -> tuple[str, str]:
    tok = settings.telegram_bot_token
    cid = settings.telegram_chat_id
    if not tok or not cid:
        raise ValueError("Thiếu TELEGRAM_BOT_TOKEN hoặc TELEGRAM_CHAT_ID trong .env.")
    return tok, cid


def _review_keyboard(short_code: str) -> dict[str, Any]:
    return {
        "inline_keyboard": [
            [
                {"text": f"✅ Duyệt làm ({short_code})", "callback_data": f"approve:{short_code}"},
                {"text": "⏭️ Bỏ qua", "callback_data": f"reject:{short_code}"},
            ]
        ]
    }


def _resolved_keyboard(status_label: str) -> dict[str, Any]:
    return {"inline_keyboard": [[{"text": status_label, "callback_data": "noop"}]]}


def send_message(
    text_html: str,
    settings: DouyinSettings,
    *,
    disable_preview: bool = True,
    reply_markup: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    tok, cid = _require_tg(settings)
    body: dict[str, Any] = {
        "chat_id": cid,
        "text": text_html,
        "parse_mode": "HTML",
        "disable_web_page_preview": disable_preview,
    }
    if reply_markup is not None:
        body["reply_markup"] = reply_markup
    with httpx.Client(timeout=25.0) as client:
        resp = client.post(f"{TELEGRAM_API_BASE}/bot{tok}/sendMessage", json=body)
        data = resp.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram sendMessage lỗi: {data.get('description', resp.text)}")
    return data


def format_video_review_caption(v: dict[str, Any], *, index: int = 1, total: int = 1, trimmed_preview: bool = False) -> str:
    """Tạo caption ngắn gọn cho từng thẻ video preview trên Telegram (dưới ngưỡng 1024 ký tự)."""
    code = str(v.get("short_code") or v.get("aweme_id"))
    title_vi = _short(v.get("summary_vi") or v.get("title") or "Không có tiêu đề", 150)
    author = _short(v.get("author_name") or "creator", 28)
    followers = int(v.get("author_followers") or 0)
    digg = int(v.get("latest_digg_count") or 0)
    share = int(v.get("latest_share_count") or 0)
    comment = int(v.get("latest_comment_count") or 0)
    lfr = float(v.get("low_fan_ratio") or 0.0)
    dur = v.get("duration_seconds")
    dur_label = f"{dur}s" if dur else "?"
    url = str(v.get("share_url") or "")

    badges: list[str] = []
    if v.get("_breakout"):
        badges.append("🚀 Bùng nổ lại")
    if lfr >= 0.5:
        badges.append("🔥 Low-Fan")
    if float(v.get("deep_engage_ratio") or 0) >= 0.12:
        badges.append("💎 Share cao")
    if float(v.get("velocity_1h") or 0) >= 500:
        badges.append("⚡ Vọt 1h")
    badge_line = f" {' · '.join(badges)}" if badges else ""

    lines = [
        f"<b>[{index}/{total}] <code>{html.escape(code)}</code></b> · {dur_label} · Điểm <b>{float(v.get('viral_score') or 0):.0f}</b>{badge_line}",
        html.escape(title_vi),
        f"👤 {html.escape(author)} ({followers:,} flw) · ❤️ {digg:,} · 💬 {comment:,} · 🔁 {share:,} · LFR {lfr:.2f}",
    ]
    if trimmed_preview:
        lines.append("<i>ℹ️ Bản preview 60s đầu (video gốc đầy đủ đã lưu trên VM).</i>")
    if url:
        lines.append(f'<a href="{html.escape(url)}">Link gốc Douyin</a>')
    return "\n".join(lines)


def format_quick_review_message(videos: list[dict[str, Any]], *, window: str = "morning") -> str:
    """Tạo tin nhắn dạng chữ gọn (chế độ preview_mode='text' hoặc tin mở đầu đợt)."""
    label_map = {
        "morning": "ĐỢT SÁNG (24H)",
        "noon": "ĐỢT TRƯA (1H)",
        "afternoon": "ĐỢT CHIỀU (1H + 72H)",
        "hourly": "1 GIỜ QUA",
        "daily": "24 GIỜ QUA",
        "weekly": "TUẦN QUA",
    }
    label = label_map.get(window, window.upper())
    lines = [
        f"🔥 <b>DOUYIN HOT LIST · {html.escape(label)}</b> ({len(videos)} kèo)",
        "<i>Bấm nút ✅ Duyệt làm dưới video hoặc reply lệnh tay:</i>",
        "",
    ]
    for idx, v in enumerate(videos, start=1):
        code = str(v.get("short_code") or v.get("aweme_id"))
        title = _short(v.get("summary_vi") or v.get("title") or "Không có tiêu đề", 85)
        author = _short(v.get("author_name") or "creator", 24)
        followers = int(v.get("author_followers") or 0)
        digg = int(v.get("latest_digg_count") or 0)
        share = int(v.get("latest_share_count") or 0)
        lfr = float(v.get("low_fan_ratio") or 0.0)
        dur = v.get("duration_seconds") or "?"
        url = str(v.get("share_url") or "")
        badges = []
        if v.get("_breakout"):
            badges.append("🚀Bùng nổ lại")
        if lfr >= 0.5:
            badges.append("🔥Low-Fan")
        if float(v.get("deep_engage_ratio") or 0) >= 0.12:
            badges.append("💎Share cao")
        badge_str = f" {' '.join(badges)}" if badges else ""

        lines.append(
            f"<b>{idx}. <code>{html.escape(code)}</code></b> · {dur}s · Điểm <b>{float(v.get('viral_score') or 0):.0f}</b>{badge_str}"
        )
        lines.append(f"   {html.escape(title)}")
        lines.append(
            f"   👤 {html.escape(author)} ({followers:,} flw) · ❤️ {digg:,} · 🔁 {share:,} · LFR {lfr:.2f}"
        )
        if url:
            lines.append(f'   <a href="{html.escape(url)}">Xem gốc Douyin</a>')
        lines.append("")

    codes_sample = " ".join(str(v.get("short_code")) for v in videos[:2])
    lines.append(f"✅ Duyệt nhanh: <code>/ok {html.escape(codes_sample)}</code> hoặc <code>/ok all</code>")
    lines.append(f"⏭️ Bỏ qua: <code>/skip {html.escape(str(videos[0].get('short_code')))}</code>")
    return "\n".join(lines).strip()


def _prepare_telegram_mp4(video_path: Path) -> tuple[Path, Optional[Path], bool]:
    """Đảm bảo video nằm dưới 49MB để gửi Telegram: nén nhẹ trước, nếu clip quá dài thì cắt 60s preview (không sửa file gốc)."""
    if video_path.stat().st_size <= 47 * 1024 * 1024:
        return video_path, None, False

    cand = video_path.with_name(f"{video_path.stem}_tg.mp4")
    res = subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(video_path),
            "-vf", "scale='min(720,iw)':-2",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
            "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart",
            str(cand),
        ],
        capture_output=True,
        timeout=240,
    )
    if res.returncode == 0 and cand.exists() and cand.stat().st_size <= 49 * 1024 * 1024:
        return cand, cand, False

    # Nếu video cực dài (> 10 phút) vẫn vượt 49MB -> cắt 60s đầu làm bản xem thử Telegram
    res_trim = subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(video_path),
            "-t", "60", "-vf", "scale='min(720,iw)':-2",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
            "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart",
            str(cand),
        ],
        capture_output=True,
        timeout=180,
    )
    if res_trim.returncode == 0 and cand.exists() and cand.stat().st_size <= 49 * 1024 * 1024:
        return cand, cand, True
    return video_path, None, False


def _send_single_review_item(
    v: dict[str, Any],
    settings: DouyinSettings,
    *,
    mode: str,
    index: int,
    total: int,
) -> Optional[int]:
    tok, cid = _require_tg(settings)
    code = str(v.get("short_code") or v.get("aweme_id"))
    kb = _review_keyboard(code)

    # Chế độ Video: phát trực tiếp MP4 trong Telegram kèm 2 nút bấm
    if mode == "video" and v.get("local_dir"):
        mp4 = Path(str(v["local_dir"])) / "source.mp4"
        if mp4.exists() and mp4.stat().st_size > 50_000:
            upload_path, tmp_file, trimmed = _prepare_telegram_mp4(mp4)
            caption = format_video_review_caption(v, index=index, total=total, trimmed_preview=trimmed)
            try:
                if upload_path.stat().st_size <= 49 * 1024 * 1024:
                    with upload_path.open("rb") as fh, httpx.Client(timeout=180.0) as client:
                        resp = client.post(
                            f"{TELEGRAM_API_BASE}/bot{tok}/sendVideo",
                            data={
                                "chat_id": cid,
                                "caption": caption,
                                "parse_mode": "HTML",
                                "supports_streaming": "true",
                                "reply_markup": json.dumps(kb),
                            },
                            files={"video": (upload_path.name, fh, "video/mp4")},
                        )
                        data = resp.json()
                    if data.get("ok"):
                        return int((data.get("result") or {}).get("message_id", 0)) or None
            finally:
                if tmp_file and tmp_file.exists():
                    tmp_file.unlink(missing_ok=True)

    # Chế độ Card (hoặc fallback khi chưa có MP4): ảnh bìa + caption + 2 nút bấm
    caption = format_video_review_caption(v, index=index, total=total)
    cover = str(v.get("cover_url") or "").strip()
    if cover.startswith("http"):
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(
                    f"{TELEGRAM_API_BASE}/bot{tok}/sendPhoto",
                    json={
                        "chat_id": cid,
                        "photo": cover,
                        "caption": caption,
                        "parse_mode": "HTML",
                        "reply_markup": kb,
                    },
                )
                data = resp.json()
            if data.get("ok"):
                return int((data.get("result") or {}).get("message_id", 0)) or None
        except Exception:
            pass

    data = send_message(caption, settings, disable_preview=True, reply_markup=kb)
    return int((data.get("result") or {}).get("message_id", 0)) or None


def send_quick_review_list(
    store: BaseDouyinStore,
    settings: DouyinSettings,
    *,
    videos: list[dict[str, Any]],
    window: str = "morning",
    preview_mode: Optional[str] = None,
) -> dict[str, Any]:
    """Gửi Top video lên Telegram theo chế độ video/card (kèm nút bấm 1 chạm) hoặc text gọn."""
    if not videos:
        return {"sent": 0, "mode": preview_mode or "video", "message_ids": []}

    mode = preview_mode or str((settings.scoring_cfg.get("shortlist") or {}).get("preview_mode", "video"))
    msg_ids: list[int] = []

    if mode == "text":
        resp = send_message(format_quick_review_message(videos, window=window), settings, disable_preview=True)
        mid = int((resp.get("result") or {}).get("message_id", 0))
        if mid:
            msg_ids.append(mid)
        for v in videos:
            patch: dict[str, Any] = {"status": "awaiting_review"}
            if mid:
                patch["telegram_message_id"] = mid
            store.update_video_fields(str(v["aweme_id"]), patch)
        return {"sent": len(videos), "mode": "text", "message_ids": msg_ids}

    # Gửi 1 dòng tiêu đề gọn mở đầu đợt
    label_map = {
        "morning": "ĐỢT SÁNG · 08:00 (24h + Rising)",
        "noon": "ĐỢT TRƯA · 13:00 (1h + Rising)",
        "afternoon": "ĐỢT CHIỀU · 17:00 (1h + 72h)",
        "weekly": "TỔNG KẾT TUẦN (168h)",
    }
    header = (
        f"🔥 <b>DOUYIN HOT LIST · {html.escape(label_map.get(window, window.upper()))}</b>\n"
        f"Gửi <b>{len(videos)}</b> kèo ngon nhất — bấm <b>✅ Duyệt làm</b> dưới clip ưng ý để Muse AI tự chạy Tầng 4 → Tầng 5."
    )
    send_message(header, settings, disable_preview=True)

    for idx, v in enumerate(videos, start=1):
        mid = _send_single_review_item(v, settings, mode=mode, index=idx, total=len(videos))
        patch = {"status": "awaiting_review"}
        if mid:
            patch["telegram_message_id"] = mid
            msg_ids.append(mid)
        store.update_video_fields(str(v["aweme_id"]), patch)

    return {"sent": len(videos), "mode": mode, "message_ids": msg_ids}


def parse_callback_data(data: str) -> tuple[Optional[str], Optional[str]]:
    """Phân tích callback_data từ nút bấm inline ('approve:DY-9K2M4A' / 'reject:DY-9K2M4A')."""
    raw = (data or "").strip()
    if ":" not in raw:
        return None, None
    action, code = raw.split(":", 1)
    action = action.lower().strip()
    code = code.strip()
    if action in ("approve", "reject") and code:
        return action, code
    return None, None


def parse_approval_text(text: str) -> tuple[Optional[str], list[str]]:
    """Phân tích lệnh duyệt gõ tay trên Telegram (/ok DY-AB12CD, /ok all, /skip DY-AB12CD)."""
    raw = (text or "").strip()
    if not raw:
        return None, []
    m = re.match(r"^/(ok|approve|duyet|skip|reject|bo)\b(.*)$", raw, flags=re.IGNORECASE)
    if not m:
        return None, []
    cmd = m.group(1).lower()
    action = "approve" if cmd in {"ok", "approve", "duyet"} else "reject"
    rest = m.group(2).strip()
    if not rest:
        return action, []
    if rest.lower() in {"all", "tatca", "*"}:
        return action, ["ALL"]
    tokens = [tok.strip().strip(",") for tok in re.split(r"[\s,;]+", rest) if tok.strip()]
    return action, tokens


def _load_offset(offset_path: Path) -> int:
    if not offset_path.exists():
        return 0
    try:
        return int(json.loads(offset_path.read_text(encoding="utf-8")).get("offset", 0))
    except Exception:
        return 0


def _save_offset(offset_path: Path, offset: int) -> None:
    offset_path.parent.mkdir(parents=True, exist_ok=True)
    offset_path.write_text(json.dumps({"offset": offset}), encoding="utf-8")


def _ack_callback_and_update_button(
    client: httpx.Client,
    bot_token: str,
    *,
    callback_id: str,
    chat_id: str,
    message_id: Optional[int],
    toast_text: str,
    button_label: str,
) -> None:
    try:
        client.post(
            f"{TELEGRAM_API_BASE}/bot{bot_token}/answerCallbackQuery",
            json={"callback_query_id": callback_id, "text": toast_text},
        )
    except Exception:
        pass
    if message_id:
        try:
            client.post(
                f"{TELEGRAM_API_BASE}/bot{bot_token}/editMessageReplyMarkup",
                json={
                    "chat_id": chat_id,
                    "message_id": message_id,
                    "reply_markup": _resolved_keyboard(button_label),
                },
            )
        except Exception:
            pass


def poll_approval_commands(
    store: BaseDouyinStore,
    settings: DouyinSettings,
    *,
    notify: bool = True,
    long_poll_timeout: int = 0,
) -> dict[str, list[str]]:
    """Đọc CẢ nút bấm inline (callback_query) LẪN lệnh gõ tay (/ok, /skip) từ Telegram và cập nhật Supabase."""
    tok, cid = _require_tg(settings)
    offset_path = settings.state_dir / "telegram_offset.json"
    offset = _load_offset(offset_path)

    http_timeout = max(20.0, float(long_poll_timeout) + 15.0)
    with httpx.Client(timeout=http_timeout) as client:
        resp = client.get(
            f"{TELEGRAM_API_BASE}/bot{tok}/getUpdates",
            params={
                "offset": offset,
                "limit": 50,
                "timeout": max(0, int(long_poll_timeout)),
                "allowed_updates": json.dumps(["message", "channel_post", "callback_query"]),
            },
        )
        data = resp.json()

        if not data.get("ok"):
            raise RuntimeError(f"Telegram getUpdates lỗi: {data.get('description', resp.text)}")

        approved_codes: list[str] = []
        rejected_codes: list[str] = []
        text_command_used = False
        max_update_id = offset - 1

        for upd in data.get("result") or []:
            uid = int(upd.get("update_id", 0))
            if uid > max_update_id:
                max_update_id = uid

            # 1. Xử lý nút bấm 1 chạm (callback_query)
            cb = upd.get("callback_query")
            if isinstance(cb, dict):
                cb_msg = cb.get("message") or {}
                cb_chat_id = str((cb_msg.get("chat") or {}).get("id", ""))
                if cb_chat_id != str(cid):
                    continue
                action, code = parse_callback_data(str(cb.get("data") or ""))
                cb_id = str(cb.get("id") or "")
                mid = cb_msg.get("message_id")
                if not action or not code:
                    if cb_id:
                        try:
                            client.post(
                                f"{TELEGRAM_API_BASE}/bot{tok}/answerCallbackQuery",
                                json={"callback_query_id": cb_id},
                            )
                        except Exception:
                            pass
                    continue
                rec = store.get_video(code) if code.isdigit() else store.get_video_by_short_code(code)
                if not rec:
                    _ack_callback_and_update_button(
                        client, tok,
                        callback_id=cb_id, chat_id=cb_chat_id, message_id=mid,
                        toast_text=f"Không tìm thấy {code}",
                        button_label=f"⚠️ Không thấy {code}",
                    )
                    continue

                short_code = str(rec.get("short_code") or rec["aweme_id"])
                if action == "approve":
                    store.update_video_fields(str(rec["aweme_id"]), {"status": "approved"})
                    if short_code not in approved_codes:
                        approved_codes.append(short_code)
                    _ack_callback_and_update_button(
                        client, tok,
                        callback_id=cb_id, chat_id=cb_chat_id, message_id=mid,
                        toast_text=f"✅ Đã duyệt {short_code} — Muse đang xử lý!",
                        button_label=f"✅ Đã duyệt ({short_code}) · Muse đang làm",
                    )
                else:
                    store.update_video_fields(str(rec["aweme_id"]), {"status": "rejected"})
                    if short_code not in rejected_codes:
                        rejected_codes.append(short_code)
                    _ack_callback_and_update_button(
                        client, tok,
                        callback_id=cb_id, chat_id=cb_chat_id, message_id=mid,
                        toast_text=f"⏭️ Đã bỏ qua {short_code}",
                        button_label=f"⏭️ Đã bỏ qua ({short_code})",
                    )
                continue

            # 2. Xử lý lệnh gõ tay (/ok, /skip)
            msg = upd.get("message") or upd.get("channel_post") or {}
            chat_id = str((msg.get("chat") or {}).get("id", ""))
            if chat_id != str(cid):
                continue
            action, tokens = parse_approval_text(str(msg.get("text") or ""))
            if not action or not tokens:
                continue
            text_command_used = True

            targets: list[dict[str, Any]] = []
            if tokens == ["ALL"]:
                targets = store.list_videos(statuses=["awaiting_review", "shortlisted"], limit=20)
            else:
                for tok_item in tokens:
                    rec = store.get_video(tok_item) if tok_item.isdigit() else None
                    if rec is None:
                        rec = store.get_video_by_short_code(tok_item)
                    if rec:
                        targets.append(rec)

            new_status = "approved" if action == "approve" else "rejected"
            for rec in targets:
                store.update_video_fields(str(rec["aweme_id"]), {"status": new_status})
                code = str(rec.get("short_code") or rec["aweme_id"])
                if action == "approve" and code not in approved_codes:
                    approved_codes.append(code)
                elif action == "reject" and code not in rejected_codes:
                    rejected_codes.append(code)

    if max_update_id >= offset:
        _save_offset(offset_path, max_update_id + 1)

    if notify and text_command_used and (approved_codes or rejected_codes):
        parts = []
        if approved_codes:
            parts.append(
                f"✅ Đã duyệt: <code>{html.escape(', '.join(approved_codes))}</code> — Muse AI tự chạy Tầng 4 & 5."
            )
        if rejected_codes:
            parts.append(f"⏭️ Đã bỏ qua: <code>{html.escape(', '.join(rejected_codes))}</code>")
        send_message("\n".join(parts), settings, disable_preview=True)

    return {"approved": approved_codes, "rejected": rejected_codes}


def send_preview_video(
    video_path: Path,
    video_record: dict[str, Any],
    settings: DouyinSettings,
    *,
    note: str = "",
) -> dict[str, Any]:
    """Tầng 5: Gửi video thành phẩm sau khi Muse AI biên tập dubbing lên Telegram cho chủ kênh preview."""
    tok, cid = _require_tg(settings)
    if not video_path.exists():
        raise FileNotFoundError(f"Không tìm thấy video: {video_path}")

    code = str(video_record.get("short_code") or video_record.get("aweme_id") or "")
    title = _short(video_record.get("hook_vi") or video_record.get("summary_vi") or video_record.get("title"), 90)
    caption = "\n".join(
        filter(
            None,
            [
                f"🎬 <b>Thành phẩm Dubbing · <code>{html.escape(code)}</code></b>",
                html.escape(title) if title else "",
                html.escape(_short(note, 180)) if note else "",
            ],
        )
    )

    upload_path, tmp_compressed, _ = _prepare_telegram_mp4(video_path)
    try:
        with upload_path.open("rb") as fh, httpx.Client(timeout=180.0) as client:
            resp = client.post(
                f"{TELEGRAM_API_BASE}/bot{tok}/sendVideo",
                data={
                    "chat_id": cid,
                    "caption": caption,
                    "parse_mode": "HTML",
                    "supports_streaming": "true",
                },
                files={"video": (upload_path.name, fh, "video/mp4")},
            )
            data = resp.json()
        if not data.get("ok"):
            raise RuntimeError(f"Telegram sendVideo lỗi: {data.get('description', resp.text)}")
        return data
    finally:
        if tmp_compressed and tmp_compressed.exists():
            tmp_compressed.unlink(missing_ok=True)
