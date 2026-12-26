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


def _format_pub_date(raw: Any) -> str:
    """Định dạng ngày đăng gọn (dd/mm/yyyy) theo giờ Việt Nam."""
    if not raw:
        return "?"
    s = str(raw).strip()
    try:
        from datetime import datetime, timedelta, timezone

        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone(timedelta(hours=7)))
        return dt.strftime("%d/%m/%Y")
    except Exception:
        return s[:10] if len(s) >= 10 else s


def _format_duration_short(dur: Any) -> str:
    if dur is None or dur == "":
        return "?"
    sec = max(0, int(round(float(dur))))
    if sec >= 60:
        return f"{sec // 60}:{sec % 60:02d}"
    return f"{sec}s"


def _probe_mp4_dims(video_path: Path) -> tuple[int, int, float]:
    """Đọc chính xác width, height (kể cả rotation) và duration của MP4 bằng ffprobe để Telegram giữ nguyên ratio 9:16."""
    try:
        proc = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-select_streams", "v:0",
                "-show_entries", "stream=width,height:stream_tags=rotate:stream_side_data=rotation:format=duration",
                "-of", "json",
                str(video_path),
            ],
            capture_output=True,
            text=True,
            timeout=20,
        )
        data = json.loads(proc.stdout or "{}")
        st = (data.get("streams") or [{}])[0]
        w = int(st.get("width") or 0)
        h = int(st.get("height") or 0)
        rot = 0
        tags = st.get("tags") or {}
        if tags.get("rotate"):
            rot = abs(int(float(tags["rotate"]))) % 360
        for sd in st.get("side_data_list") or []:
            if isinstance(sd, dict) and sd.get("rotation") is not None:
                rot = abs(int(float(sd["rotation"]))) % 360
        if rot in (90, 270) and w and h:
            w, h = h, w
        dur = float((data.get("format") or {}).get("duration") or 0.0)
        return w, h, dur
    except Exception:
        return 0, 0, 0.0


def format_video_review_caption(v: dict[str, Any], *, index: int = 1, total: int = 1, trimmed_preview: bool = False) -> str:
    """Thông báo Telegram siêu gọn: Kênh · Nội dung (tiếng Việt) · Ngày đăng · Thời lượng · Mã."""
    code = str(v.get("short_code") or v.get("aweme_id"))
    title_vi = _short(v.get("summary_vi") or v.get("title") or "Không có tiêu đề", 140)
    author = _short(v.get("author_name") or "creator", 32)
    pub_date = _format_pub_date(v.get("published_at"))
    dur_label = _format_duration_short(v.get("duration_seconds"))
    url = str(v.get("share_url") or "")

    lines = [
        f"<b>[{index}/{total}] <code>{html.escape(code)}</code></b> · {dur_label} · 📅 {html.escape(pub_date)}",
        f"👤 <b>{html.escape(author)}</b>",
        f"📝 {html.escape(title_vi)}",
    ]
    if trimmed_preview:
        lines.append("<i>ℹ️ Bản xem nhanh 60s (video gốc đầy đủ đã lưu trên VM).</i>")
    if url:
        lines.append(f'<a href="{html.escape(url)}">Xem gốc</a>')
    return "\n".join(lines)


def format_quick_review_message(videos: list[dict[str, Any]], *, window: str = "morning") -> str:
    """Tin nhắn danh sách duyệt siêu gọn (chế độ text): Kênh · Nội dung · Ngày đăng."""
    lines = [
        f"📋 <b>DOUYIN · {len(videos)} video mới</b>",
        "",
    ]
    for idx, v in enumerate(videos, start=1):
        code = str(v.get("short_code") or v.get("aweme_id"))
        title = _short(v.get("summary_vi") or v.get("title") or "Không có tiêu đề", 90)
        author = _short(v.get("author_name") or "creator", 28)
        pub_date = _format_pub_date(v.get("published_at"))
        dur_label = _format_duration_short(v.get("duration_seconds"))
        url = str(v.get("share_url") or "")

        lines.append(f"<b>{idx}. <code>{html.escape(code)}</code></b> · {dur_label} · 📅 {html.escape(pub_date)} · 👤 {html.escape(author)}")
        lines.append(f"   {html.escape(title)}")
        if url:
            lines.append(f'   <a href="{html.escape(url)}">Xem gốc</a>')

    codes_sample = " ".join(str(v.get("short_code")) for v in videos[:2])
    lines.append("")
    lines.append(f"✅ Duyệt: <code>/ok {html.escape(codes_sample)}</code> · <code>/ok all</code> | ⏭️ <code>/skip {html.escape(str(videos[0].get('short_code')))}</code>")
    return "\n".join(lines).strip()


def _prepare_telegram_mp4(
    video_path: Path,
    *,
    force_compress_preview: bool = False,
) -> tuple[Path, Optional[Path], bool, int, int, float]:
    """Nén mạnh bản preview gửi Telegram NHƯNG giữ chuẩn tuyệt đối tỷ lệ gốc (9:16, setsar=1) và không đụng file gốc."""
    orig_w, orig_h, orig_dur = _probe_mp4_dims(video_path)
    is_portrait = (orig_h > orig_w) if (orig_w and orig_h) else True

    if not force_compress_preview and video_path.stat().st_size <= 20 * 1024 * 1024 and orig_w and orig_h:
        return video_path, None, False, orig_w, orig_h, orig_dur

    cand = video_path.with_name(f"{video_path.stem}_tg_preview.mp4")

    def _encode(target_short_side: int, crf: int, audio_br: str, trim_sec: Optional[int] = None) -> bool:
        if orig_w and orig_h:
            if is_portrait:
                tw = min(orig_w, target_short_side)
                tw = max(2, tw - (tw % 2))
                th = max(2, int(round(tw * orig_h / orig_w)))
                th = th - (th % 2)
            else:
                th = min(orig_h, target_short_side)
                th = max(2, th - (th % 2))
                tw = max(2, int(round(th * orig_w / orig_h)))
                tw = tw - (tw % 2)
            vf = f"scale={tw}:{th}:flags=lanczos,setsar=1,format=yuv420p"
        else:
            vf = f"scale='min({target_short_side},iw)':-2,setsar=1,format=yuv420p"

        cmd = ["ffmpeg", "-y", "-i", str(video_path)]
        if trim_sec:
            cmd.extend(["-t", str(trim_sec)])
        cmd.extend(
            [
                "-vf", vf,
                "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf),
                "-c:a", "aac", "-b:a", audio_br,
                "-movflags", "+faststart",
                str(cand),
            ]
        )
        res = subprocess.run(cmd, capture_output=True, timeout=300)
        return res.returncode == 0 and cand.exists() and cand.stat().st_size <= 48 * 1024 * 1024

    # Lượt 1: Nén mạnh 540x960 (giữ nguyên ratio 9:16, ~4-8MB cho clip 3 phút, xem cực nét trên điện thoại!)
    if _encode(540, crf=30, audio_br="64k"):
        w, h, d = _probe_mp4_dims(cand)
        return cand, cand, False, w or orig_w, h or orig_h, d or orig_dur

    # Lượt 2: Nếu video quá dài (>10p) vẫn >48MB -> hạ xuống 360x640 giữ nguyên ratio 9:16
    if _encode(360, crf=32, audio_br="48k"):
        w, h, d = _probe_mp4_dims(cand)
        return cand, cand, False, w or orig_w, h or orig_h, d or orig_dur

    # Lượt 3: Video cực dài -> giữ nguyên ratio 9:16, cắt 60s preview
    if _encode(540, crf=30, audio_br="64k", trim_sec=60):
        w, h, d = _probe_mp4_dims(cand)
        return cand, cand, True, w or orig_w, h or orig_h, d or orig_dur

    return video_path, None, False, orig_w, orig_h, orig_dur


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

    # Chế độ Video: phát trực tiếp MP4 trong Telegram kèm 2 nút bấm (giữ nguyên ratio gốc 9:16!)
    if mode == "video" and v.get("local_dir"):
        mp4 = Path(str(v["local_dir"])) / "source.mp4"
        if mp4.exists() and mp4.stat().st_size > 50_000:
            upload_path, tmp_file, trimmed, up_w, up_h, up_dur = _prepare_telegram_mp4(mp4, force_compress_preview=True)
            caption = format_video_review_caption(v, index=index, total=total, trimmed_preview=trimmed)
            try:
                if upload_path.stat().st_size <= 49 * 1024 * 1024:
                    form_data: dict[str, str] = {
                        "chat_id": cid,
                        "caption": caption,
                        "parse_mode": "HTML",
                        "supports_streaming": "true",
                        "reply_markup": json.dumps(kb),
                    }
                    if up_w > 0 and up_h > 0:
                        form_data["width"] = str(up_w)
                        form_data["height"] = str(up_h)
                    if up_dur > 0:
                        form_data["duration"] = str(max(1, int(round(up_dur))))
                    with upload_path.open("rb") as fh, httpx.Client(timeout=180.0) as client:
                        resp = client.post(
                            f"{TELEGRAM_API_BASE}/bot{tok}/sendVideo",
                            data=form_data,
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

    # Gửi 1 dòng tiêu đề siêu gọn mở đầu đợt
    header = f"📋 <b>DOUYIN · {len(videos)} video mới</b>"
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
    """Tầng 5: Nén mạnh bản preview giữ nguyên chuẩn ratio gốc 9:16 (kèm width/height/duration) rồi gửi Telegram duyệt."""
    tok, cid = _require_tg(settings)
    if not video_path.exists():
        raise FileNotFoundError(f"Không tìm thấy video: {video_path}")

    code = str(video_record.get("short_code") or video_record.get("aweme_id") or "")
    author = _short(video_record.get("author_name") or "", 28)
    pub_date = _format_pub_date(video_record.get("published_at")) if video_record.get("published_at") else ""
    title = _short(video_record.get("hook_vi") or video_record.get("summary_vi") or video_record.get("title"), 100)

    head_parts = [f"🎬 <b><code>{html.escape(code)}</code></b>"]
    if author:
        head_parts.append(f"👤 {html.escape(author)}")
    if pub_date:
        head_parts.append(f"📅 {html.escape(pub_date)}")

    caption = "\n".join(
        filter(
            None,
            [
                " · ".join(head_parts),
                f"📝 {html.escape(title)}" if title else "",
                f"<i>{html.escape(_short(note, 160))}</i>" if note else "",
            ],
        )
    )

    upload_path, tmp_compressed, _, up_w, up_h, up_dur = _prepare_telegram_mp4(
        video_path,
        force_compress_preview=True,
    )
    form_data: dict[str, str] = {
        "chat_id": cid,
        "caption": caption,
        "parse_mode": "HTML",
        "supports_streaming": "true",
    }
    if up_w > 0 and up_h > 0:
        form_data["width"] = str(up_w)
        form_data["height"] = str(up_h)
    if up_dur > 0:
        form_data["duration"] = str(max(1, int(round(up_dur))))

    try:
        with upload_path.open("rb") as fh, httpx.Client(timeout=180.0) as client:
            resp = client.post(
                f"{TELEGRAM_API_BASE}/bot{tok}/sendVideo",
                data=form_data,
                files={"video": (upload_path.name, fh, "video/mp4")},
            )
            data = resp.json()
        if not data.get("ok"):
            raise RuntimeError(f"Telegram sendVideo lỗi: {data.get('description', resp.text)}")
        return data
    finally:
        if tmp_compressed and tmp_compressed.exists():
            tmp_compressed.unlink(missing_ok=True)
